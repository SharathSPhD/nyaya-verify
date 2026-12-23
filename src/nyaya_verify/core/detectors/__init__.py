"""Importing this package registers all built-in detectors."""
from . import (  # noqa: F401
    absence,
    asiddha,
    claims,
    logical,
    paksa,
    provenance,
    regtech,
    tarka,
    temporal,
    upadhi,
)
from .base import get_detector, register, registered

__all__ = ["get_detector", "register", "registered"]
