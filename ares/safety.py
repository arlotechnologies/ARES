"""Safety layer. Every action passes through decide() before it runs."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from .config import Config
from .registry import Risk, Tool
from .textutil import fold, is_no, is_yes, normalize

# Requests ARES hands back to the user and never sends to the language model.
NEVER_BY_COMMAND = re.compile(fold(
    r"\bpass\s?word\b(?!\s+managers?\b)|\bpasscode\b|\botp\b|\b(?:atm|upi|card|bank) pin\b|pin number|\bcvv\b|credit card|debit card|card number|\bupi\b|"
    r"\bpay\b|payment|bank transfer|send money|net ?banking|firewall|antivirus|defender|"
    r"bitlocker|uac\b|group policy|registry|पासवर्ड|भुगतान|పాస్‌వర్డ్|పాస్వర్డ్|చెల్లింపు"),
    re.I,
)
NEVER_MESSAGE = ("I don't handle passwords, payments or security settings by command. "
                 "Please do that yourself.")

LOW_CONFIDENCE = 0.5


@dataclass
class Decision:
    action: str            # "run" | "confirm" | "refuse"
    prompt: str = ""
    strict: bool = False   # destructive: only an explicit yes counts
    challenge: str | None = None
    reason: str = ""


def inside(path: Path, roots: list[Path]) -> bool:
    try:
        resolved = Path(path).resolve()
    except OSError:
        return False
    target = os.path.normcase(str(resolved))
    for root in roots:
        base = os.path.normcase(str(root))
        if target == base or target.startswith(base.rstrip("\\/") + os.sep):
            return True
    return False


class Safety:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.destructive_done = 0

    def check_paths(self, tool: Tool, args: dict) -> str | None:
        """Return a refusal message if any path argument is outside the allowed folders."""
        if not tool.path_params:
            return None
        roots = self.cfg.roots()
        if not roots:
            return "No folders are allowed yet. Choose folders on the permission screen first."
        for name in tool.path_params:
            value = args.get(name)
            if value is None:
                continue
            for raw in (value if isinstance(value, list) else [value]):
                if not inside(Path(raw), roots):
                    return f"{raw} is outside your allowed folders, so I won't touch it."
        return None

    def decide(self, tool: Tool, args: dict, confidence: float = 1.0) -> Decision:
        if tool.risk is Risk.FORBIDDEN:
            return Decision("refuse", reason=NEVER_MESSAGE)
        if not self.cfg.allowed(tool.permission):
            label = (tool.permission or "").replace("_", " ")
            return Decision("refuse", reason=f"The {label} permission is off. "
                                             f"Turn it on from the permission screen to use this.")
        problem = self.check_paths(tool, args)
        if problem:
            return Decision("refuse", reason=problem)

        preview = tool.preview(args)
        if tool.risk is Risk.READ_ONLY:
            if confidence >= LOW_CONFIDENCE:
                return Decision("run")
            return Decision("confirm", prompt=f"I'm not sure I heard you right. {preview}")
        if tool.risk is Risk.REVERSIBLE:
            return Decision("confirm", prompt=preview)

        # destructive
        limit = int(self.cfg["destructive_limit"])
        if self.destructive_done >= limit:
            return Decision("refuse", reason=f"I've already done {limit} destructive actions this session. "
                                             f"Restart ARES to do more.")
        count = tool.count(args) if tool.count else 1
        if count > 1 or confidence < LOW_CONFIDENCE:
            challenge = f"delete {count}" if tool.name == "delete_files" else "confirm"
            return Decision("confirm", strict=True, challenge=challenge,
                            prompt=f"{preview} Say \"{challenge}\" to go ahead, or \"no\" to cancel.")
        return Decision("confirm", strict=True, prompt=f"{preview} Say \"yes\" to go ahead.")

    def authorize_now(self, tool: Tool, args: dict) -> Decision:
        """Recheck current permission and resolved paths immediately before a tool runs."""
        if tool.risk is Risk.FORBIDDEN:
            return Decision("refuse", reason=NEVER_MESSAGE)
        if not self.cfg.allowed(tool.permission):
            label = (tool.permission or "").replace("_", " ")
            return Decision("refuse", reason=f"The {label} permission is off. Turn it on from the permission screen to use this.")
        problem = self.check_paths(tool, args)
        return Decision("refuse", reason=problem) if problem else Decision("run")

    @staticmethod
    def reply(text: str, decision: Decision) -> str | None:
        """Interpret the user's answer to a confirm prompt: 'yes', 'no' or None (unclear)."""
        if is_no(text):
            return "no"
        if decision.challenge:
            said = re.sub(r"\s+", " ", normalize(text).lower())
            return "yes" if said == decision.challenge else None
        if is_yes(text, strict=decision.strict):
            return "yes"
        return None
