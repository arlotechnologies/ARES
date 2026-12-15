"""The tools ARES can run. Each module registers its tools and its undo handlers."""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from ..registry import Registry

UNDO: dict[str, Callable[[dict, Any], str]] = {}


def undo_handler(kind: str):
    def wrap(fn):
        UNDO[kind] = fn
        return fn
    return wrap


@dataclass
class Ctx:
    cfg: Any
    store: Any
    desk: Any
    engine: Any = None
    cancel: threading.Event = field(default_factory=threading.Event)


def build_registry() -> Registry:
    from . import apps, builder, calendar, files, personal, system, web

    registry = Registry()
    for module in (apps, web, files, system, calendar, builder, personal):
        module.register(registry)
    from .. import team
    team.register(registry)
    return registry
