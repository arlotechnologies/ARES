"""A small agent team for questions that need thought: a planner splits the question, workers answer the
parts in parallel, a critic checks them, and a judge writes one final recommendation.

The team is sized to the machine: a model on this laptop answers one request at a time, so the team stays
small (2 workers); an online provider can take more at once (up to 6). Every agent is one model call.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

ANSWER = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}
PARTS = {"type": "object", "properties": {"parts": {"type": "array", "items": {"type": "string"}}}, "required": ["parts"]}


def size(cfg) -> int:
    from .providers import CLOUD
    return 6 if cfg["llm"].get("provider", "ollama") in CLOUD else 2


def run(brain, question: str) -> str:
    workers = size(brain.cfg)
    plan = brain.ask_json("You are the planner of a small expert team. Split the question into at most "
                          f"{workers} independent parts worth researching separately. Reply with JSON.", question, PARTS)
    parts = [p for p in (plan.get("parts") or []) if isinstance(p, str) and p.strip()][:workers] or [question]

    def work(part: str) -> str:
        return brain.ask_json("You are an expert on the team. Answer this part briefly and concretely. Reply with JSON.",
                              f"Question: {question}\nYour part: {part}", ANSWER).get("answer", "")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        notes = list(pool.map(work, parts))
    findings = "\n".join(f"- {p}: {n}" for p, n in zip(parts, notes))
    review = brain.ask_json("You are the critic. Point out mistakes, gaps or risks in these findings. Reply with JSON.",
                            f"Question: {question}\nFindings:\n{findings}", ANSWER).get("answer", "")
    final = brain.ask_json("You are the judge. Combine the findings and the critique into one clear recommendation of "
                           "three to five sentences, suitable to be spoken aloud. Reply with JSON.",
                           f"Question: {question}\nFindings:\n{findings}\nCritique: {review}", ANSWER)
    return str(final.get("answer") or "The team could not agree on an answer.")[:1500]


def register(registry) -> None:
    from .registry import Result, Risk, Tool

    def ask(args, ctx):
        brain = ctx.engine.brain if ctx.engine else None
        if brain is None or not brain.available():
            return Result(False, "The agent team needs an intelligence engine. Set one up in Intelligence.")
        return Result(True, run(brain, args["question"]))

    registry.register(Tool(
        name="ask_team", description="Have a small team of AI agents discuss a hard question and agree on one recommendation",
        risk=Risk.READ_ONLY, permission=None, run=ask, preview=lambda a: f"Ask the agent team: {a.get('question', '')[:80]}?",
        params={"question": {"type": "string", "maxLength": 1000}}, required=("question",),
        examples=("ask the team which laptop I should buy for video editing",)))
