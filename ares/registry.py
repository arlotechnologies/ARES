"""Tool registry. Nothing runs unless it is registered here."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable


class Risk(str, Enum):
    READ_ONLY = "read_only"
    REVERSIBLE = "reversible"
    DESTRUCTIVE = "destructive"
    FORBIDDEN = "forbidden"


class ToolError(Exception):
    """The tool cannot do what was asked. The message is shown to the user."""


class Clarify(Exception):
    """ARES needs more information from the user before it can act."""


@dataclass
class Result:
    ok: bool
    message: str
    undo: dict | None = None
    data: Any = None


@dataclass
class Tool:
    name: str
    description: str
    risk: Risk
    permission: str | None
    run: Callable[[dict, Any], Result]
    preview: Callable[[dict], str]
    params: dict = field(default_factory=dict)
    required: tuple = ()
    path_params: tuple = ()
    internal: tuple = ()        # parameters ARES fills in itself; never shown to the model
    examples: tuple = ()
    resolve: Callable[[dict, Any], dict] | None = None
    count: Callable[[dict], int] | None = None  # how many items a destructive call touches

    def schema(self) -> dict:
        return {
            "type": "object",
            "properties": self.params,
            "required": list(self.required),
            "additionalProperties": False,
        }


_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool}


def _check(name: str, spec: dict, value: Any) -> Any:
    kind = spec.get("type", "string")
    if kind == "any":                       # a connector parameter ARES does not type-check
        return value
    if kind == "array":
        if not isinstance(value, (list, tuple)):
            raise ToolError(f"'{name}' must be a list")
        return [_check(name, spec.get("items", {"type": "string"}), item) for item in value]
    if kind == "integer" and isinstance(value, str) and value.strip().lstrip("-").isdigit():
        value = int(value)
    if kind == "integer" and isinstance(value, float) and value.is_integer():
        value = int(value)
    expected = _TYPES.get(kind, str)
    if isinstance(value, bool) and kind != "boolean":
        raise ToolError(f"'{name}' has the wrong type")
    if not isinstance(value, expected):
        raise ToolError(f"'{name}' has the wrong type")
    if kind in ("integer", "number"):
        if "minimum" in spec and value < spec["minimum"]:
            raise ToolError(f"'{name}' must be at least {spec['minimum']}")
        if "maximum" in spec and value > spec["maximum"]:
            raise ToolError(f"'{name}' must be at most {spec['maximum']}")
    if "enum" in spec and value not in spec["enum"]:
        raise ToolError(f"'{name}' must be one of {', '.join(map(str, spec['enum']))}")
    if kind == "string":
        if "\x00" in value:
            raise ToolError(f"'{name}' contains an invalid character")
        if len(value) > spec.get("maxLength", 2000):
            raise ToolError(f"'{name}' is too long")
    return value


class Registry:
    def __init__(self):
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> Tool:
        if tool.name in self._tools:
            raise ValueError(f"Tool already registered: {tool.name}")
        if not isinstance(tool.risk, Risk):
            raise ValueError(f"Tool {tool.name} has no risk tier")
        self._tools[tool.name] = tool
        return tool

    def unregister(self, name: str) -> None:
        self._tools.pop(name, None)

    def get(self, name: str) -> Tool:
        try:
            return self._tools[name]
        except KeyError:
            raise ToolError(f"There is no tool called {name}") from None

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    def all(self) -> list[Tool]:
        return list(self._tools.values())

    def validate(self, name: str, args: dict | None) -> dict:
        tool = self.get(name)
        args = dict(args or {})
        clean = {}
        for key, value in args.items():
            if key not in tool.params:
                raise ToolError(f"{name} does not take '{key}'")
            if value is None:
                continue
            clean[key] = _check(key, tool.params[key], value)
        for key in tool.required:
            if key not in clean or clean[key] in ("", []):
                raise ToolError(f"{name} needs '{key}'")
        return clean
