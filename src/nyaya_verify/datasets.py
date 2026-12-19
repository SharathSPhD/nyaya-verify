"""Data pillar: connectors that supply cases (and optional gold labels) to the platform.

A dataset connector is any object with `name` and `cases()` yielding `LabeledCase`. Install one via the
`nyaya_verify.datasets` entry-point group (e.g. the open synthetic fincrime dataset package, a bank's
case-management export, a public benchmark) and use it identically for evaluation, demos and replay:

    nyaya = Nyaya(plugins=True)
    for lc in nyaya.dataset("synthetic-fincrime").cases(domain="aml", limit=100): ...
"""
from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from .core.model import Case


@dataclass
class LabeledCase:
    case: Case
    gold: dict[str, Any] | None = None       # e.g. {"decision": "file_sar", "faults": ["badha"]}
    meta: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class DatasetConnector(Protocol):
    name: str

    def cases(self, domain: str | None = None, limit: int | None = None) -> Iterable[LabeledCase]: ...


class JsonlDataset:
    """Built-in connector: one JSON object per line, {"case": {...}, "gold": {...}?}. Also a template
    for writing a connector (database, case-management API, parquet) in ~10 lines."""

    def __init__(self, path: str | Path, name: str = "jsonl"):
        self.path, self.name = Path(path), name

    def cases(self, domain: str | None = None, limit: int | None = None) -> Iterator[LabeledCase]:
        n = 0
        for line in self.path.read_text().splitlines():
            if not line.strip():
                continue
            d = json.loads(line)
            case = Case.model_validate(d["case"])
            if domain and case.domain != domain:
                continue
            yield LabeledCase(case, d.get("gold"), d.get("meta", {}))
            n += 1
            if limit and n >= limit:
                return
