"""Importing this package registers all built-in detectors."""
from . import absence, asiddha, logical, paksa, regtech, tarka, temporal, upadhi  # noqa: F401
from .base import get_detector, register, registered

__all__ = ["get_detector", "register", "registered"]
