"""Feature store (REQ-P1, REQ-P2): one shared catalogue, materialised as typed evidence."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from ..core.model import Entity, Evidence, Pramana
from ..core.pack import DomainPack
from ..core import context_facts
from .transforms import get_transform


class FeatureDefinition(BaseModel):
    name: str
    version: int = 1
    entity_kind: str
    dtype: str
    pramana: Pramana
    transform: str
    params: dict[str, Any] = Field(default_factory=dict)
    pairwise: bool = False
    description: str = ""
    domains: list[str] = Field(default_factory=list)
    owner: str = "platform"


class FeatureStore(BaseModel):
    features: list[FeatureDefinition]
    near_limit_band: float = Field(0.1, gt=0, lt=1)     # "just under" a reporting limit; see configs/features.yaml

    @classmethod
    def from_yaml(cls, path: str | Path) -> FeatureStore:
        return cls.model_validate(yaml.safe_load(Path(path).read_text()))

    def get(self, name: str) -> FeatureDefinition:
        for f in self.features:
            if f.name == name:
                return f
        raise KeyError(f"feature {name!r} not in catalogue")

    def names(self) -> set[str]:
        return {f.name for f in self.features}

    def compute(self, name: str, subject: Entity, counterpart: Entity | None, t: datetime):
        f = self.get(name)
        fn = get_transform(f.transform)
        params = {"band": self.near_limit_band, **f.params} if f.transform == "near_threshold_count" else f.params
        if f.transform == "context_fact":
            params = {**params, "subject": subject.id}
        return fn(subject.attributes, counterpart.attributes if counterpart else None, params, t)

    def materialise(self, names: list[str], subject: Entity, t: datetime,
                    counterpart: Entity | None = None, observed_at: datetime | None = None
                    ) -> list[Evidence]:
        """One evidence item per feature, provenance `fs:<name>@<version>`."""
        out = []
        for n in names:
            f = self.get(n)
            if f.pairwise and counterpart is None:
                raise ValueError(f"feature {n} needs a counterpart")
            val = self.compute(n, subject, counterpart if f.pairwise else None, t)
            if val is None:
                continue
            suffix = f":{counterpart.id}" if f.pairwise and counterpart else ""
            scope, seen = {}, observed_at or t
            if f.transform == "context_fact":       # where it came from, and no fresher than its oldest record
                sources, oldest = context_facts.origin(f.params["fact"], subject.attributes, t)
                scope = {"record_sources": sources} if sources else {}
                seen = min(seen, oldest) if oldest else seen
            out.append(Evidence(id=f"fs:{n}:{subject.id}{suffix}", subject=subject.id,
                                pramana=f.pramana, source=f"fs:{n}@{f.version}",
                                facts={n: val}, observed_at=seen, scope=scope))
        return out

    def unknown_features(self, pack: DomainPack) -> list[str]:
        used = {c.attr for r in pack.rules for c in r.when.all}
        used |= set(pack.absence_requirements)
        return sorted(used - self.names())

    def reuse_report(self) -> dict:
        by_domain: dict[str, list[str]] = defaultdict(list)
        for f in self.features:
            for d in f.domains:
                by_domain[d].append(f.name)
        shared = sorted(f.name for f in self.features if len(f.domains) > 1)
        return {"by_domain": dict(by_domain), "shared": shared,
                "share_rate": round(len(shared) / max(len(self.features), 1), 3)}
