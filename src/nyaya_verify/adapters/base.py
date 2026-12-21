"""Agent and adapter ports (REQ-P4, REQ-P5). Any domain agent plugs in through an adapter."""
from __future__ import annotations

import importlib
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from ..core.findings import Finding
from ..core.model import Argument, Case


class AgentOutput(BaseModel):
    """Whatever an agent natively produces: a contract JSON, a narrative, a tool log."""
    kind: str
    payload: Any
    meta: dict[str, Any] = Field(default_factory=dict)


@runtime_checkable
class DomainAgent(Protocol):
    name: str

    def decide(self, case: Case) -> AgentOutput: ...

    def revise(self, case: Case, previous: AgentOutput, findings: list[Finding]) -> AgentOutput: ...


@runtime_checkable
class AgentAdapter(Protocol):
    name: str

    def to_argument(self, output: AgentOutput, case: Case) -> Argument: ...


_ADAPTERS: dict[str, type] = {}


def register_adapter(cls):
    _ADAPTERS[cls.name] = cls
    return cls


def _load_dotted(path: str):
    mod, _, attr = path.partition(":")
    return getattr(importlib.import_module(mod), attr)


def caller_adapter_name(name):
    """Check an adapter name that arrived from a caller (HTTP, MCP): a `module:attr` path would import and call
    anything on the server, so only registered names pass. Operators (SDK, CLI, config) may still use paths."""
    if name is not None and (not isinstance(name, str) or ":" in name):
        raise ValueError("adapter must be the name of a registered adapter, not a module path")
    return name


def get_adapter(name: str, **params) -> AgentAdapter:
    """By registered name, or by dotted path 'package.module:Class' for third-party adapters."""
    from . import frameworks, narrative, native  # noqa: F401  (register built-ins)
    try:
        from . import claude  # noqa: F401
    except Exception:  # optional dependency
        pass
    cls = _ADAPTERS.get(name) or (_load_dotted(name) if ":" in name else None)
    if cls is None:
        raise KeyError(f"unknown adapter {name!r}; known: {sorted(_ADAPTERS)}")
    return cls(**params)
