"""Typed findings: the hetvabhasa taxonomy as data."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

HETVABHASA = (
    "ashraya_asiddha", "svarupa_asiddha", "vyapyatva_asiddha", "kalatita", "badhita",
    "viruddha", "savyabhichara", "satpratipaksha", "anupalabdhi", "paksabhasa",
)
MEMBERS = ("pratijna", "hetu", "udaharana", "upanaya", "nigamana", "absence")


@dataclass(frozen=True)
class Finding:
    hetvabhasa: str
    subtype: str
    member: str
    message: str
    refs: tuple[str, ...] = field(default_factory=tuple)
    severity: Literal["fault", "warning", "uncheckable"] = "fault"

    def to_dict(self) -> dict:
        return asdict(self)
