"""Benchmark assembly (REQ-S3..S6): faults with matched controls, plus decoys. Deterministic."""
from __future__ import annotations

import hashlib
import json
import random
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from ..core.findings import HETVABHASA
from ..core.model import Argument, Case
from ..core.pack import DomainPack
from ..features.store import FeatureStore
from .decoys import DECOYS
from .faults import OPERATORS
from .gold import build_gold, require_decider, undecided
from .worlds import get_world


@dataclass
class Item:
    id: str
    domain: str
    kind: str            # fault | control | decoy
    case: Case
    argument: Argument
    hetvabhasa: str | None = None
    operator: str | None = None
    difficulty: str | None = None
    pair_id: str | None = None
    scenario: str | None = None

    def to_json(self) -> dict:
        return {"id": self.id, "domain": self.domain, "kind": self.kind,
                "hetvabhasa": self.hetvabhasa, "operator": self.operator,
                "difficulty": self.difficulty, "pair_id": self.pair_id, "scenario": self.scenario,
                "case": self.case.model_dump(mode="json"),
                "argument": self.argument.model_dump(mode="json")}

    @classmethod
    def from_json(cls, d: dict) -> Item:
        return cls(id=d["id"], domain=d["domain"], kind=d["kind"],
                   case=Case.model_validate(d["case"]),
                   argument=Argument.model_validate(d["argument"]),
                   hetvabhasa=d["hetvabhasa"], operator=d["operator"],
                   difficulty=d["difficulty"], pair_id=d["pair_id"], scenario=d.get("scenario"))


@dataclass
class GenerationReport:
    counts: Counter = field(default_factory=Counter)
    not_applicable: dict[str, list[str]] = field(default_factory=dict)
    worlds_rejected: int = 0


def _worlds(domain, pack, fs, t, wcfg, rng, report, world_fn=None) -> Iterator[tuple[Case, Argument]]:
    require_decider(pack)
    i = misses = 0
    world_fn = world_fn or get_world(domain)
    while True:
        i += 1
        case = world_fn(rng, f"{domain}-w{i}", fs, t, wcfg)
        gold = build_gold(case, pack)
        if gold is None:
            report.worlds_rejected += 1
            misses = undecided(pack, misses)
            continue
        misses = 0
        yield case, gold


def generate_domain(domain: str, pack: DomainPack, fs: FeatureStore, t: datetime, wcfg: dict,
                    n_per_class: int, n_decoys: int, p_subtle: float, seed: int,
                    classes: tuple[str, ...] = HETVABHASA, max_tries: int = 60,
                    report: GenerationReport | None = None, world_fn=None) -> list[Item]:
    rng = random.Random(f"{seed}:{domain}")
    report = report or GenerationReport()
    worlds = _worlds(domain, pack, fs, t, wcfg, rng, report, world_fn)
    items: list[Item] = []
    by_class: dict[str, list[tuple[str, str, object]]] = {}
    for name, (cls, diff, fn) in OPERATORS.items():
        by_class.setdefault(cls, []).append((name, diff, fn))
    for cls in classes:
        made, misses = 0, 0
        while made < n_per_class:
            case, gold = next(worlds)
            want = "subtle" if rng.random() < p_subtle else "obvious"
            ops = sorted(by_class[cls], key=lambda o: (o[1] != want, rng.random()))
            out = None
            for name, diff, fn in ops:
                out = fn(case, gold, pack, rng)
                if out is not None:
                    break
            if out is None:
                misses += 1
                if misses >= max_tries and made == 0:
                    report.not_applicable.setdefault(domain, []).append(cls)
                    break
                continue
            c2, a2, lab = out
            pid = f"{domain}-{cls}-{made:05d}"
            items.append(Item(f"{pid}-F", domain, "fault", c2, a2, lab.hetvabhasa, lab.operator,
                              lab.difficulty, pid, case.meta.get("scenario")))
            items.append(Item(f"{pid}-C", domain, "control", case, gold, None, None, None, pid,
                              case.meta.get("scenario")))
            report.counts[(domain, cls)] += 1
            made += 1
    names = sorted(DECOYS)
    made = 0
    while made < n_decoys:
        case, gold = next(worlds)
        name = names[made % len(names)]
        out = DECOYS[name](case, gold, pack, rng)
        if out is None:
            out = DECOYS["irrelevant_evidence"](case, gold, pack, rng)
            name = "irrelevant_evidence"
        c2, a2 = out
        items.append(Item(f"{domain}-decoy-{made:05d}", domain, "decoy", c2, a2, None, name,
                          None, None, case.meta.get("scenario")))
        report.counts[(domain, "decoy")] += 1
        made += 1
    return items


def write_jsonl(items: list[Item], path: Path, manifest: dict) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(i.to_json(), sort_keys=True, default=str) for i in items]
    blob = "\n".join(lines) + "\n"
    path.write_text(blob)
    digest = hashlib.sha256(blob.encode()).hexdigest()
    manifest = {**manifest, "sha256": digest, "n_items": len(items)}
    path.with_suffix(".manifest.json").write_text(json.dumps(manifest, indent=2, default=str))
    return digest


def read_jsonl(path: Path) -> list[Item]:
    return [Item.from_json(json.loads(line)) for line in path.read_text().splitlines() if line]
