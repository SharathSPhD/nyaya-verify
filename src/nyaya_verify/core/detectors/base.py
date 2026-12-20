"""Detector strategy + registry (REQ-D11): open for extension, closed for modification."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Protocol

from ..context import VerificationContext
from ..findings import Finding


class Detector(Protocol):
    name: str

    def detect(self, ctx: VerificationContext) -> Iterable[Finding]: ...


_REGISTRY: dict[str, Callable[[], Detector]] = {}


def register(cls):
    _REGISTRY[cls.name] = cls
    return cls


def get_detector(name: str) -> Detector:
    if name not in _REGISTRY:
        raise KeyError(f"unknown detector {name!r}; known: {sorted(_REGISTRY)}")
    return _REGISTRY[name]()


def registered() -> list[str]:
    return sorted(_REGISTRY)
