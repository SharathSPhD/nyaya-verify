"""Direction A: certify per-class recall at the scenario-template level.

usage: python experiments/certify.py --split dev|test [--k 5] [--templates templates/valid]
Items are generated per template (k faults per class, matched controls, decoys). A template
'passes' a class only if every one of its k faults of that class is caught with the right class.
The 98% objective is judged on the Wilson lower bound over templates, not over items.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from nyaya_verify.core.findings import HETVABHASA
from nyaya_verify.core.verifier import Verifier, VerifierConfig
from nyaya_verify.evaluation.baselines import BASELINES
from nyaya_verify.evaluation.runner import run_items
from nyaya_verify.evaluation.stats import wilson
from nyaya_verify.synth.dataset import GenerationReport, generate_domain
from nyaya_verify.synth.templates import DECISION_TIME, TemplateSpec, template_world, to_pack

ROOT = Path(__file__).parents[1]


def load(dirpath: Path, split: str = "all") -> list[TemplateSpec]:
    specs = []
    for p in sorted(dirpath.glob("*.json")):
        d = json.loads(p.read_text())
        d = {k: v for k, v in d.items() if not k.startswith("_")}
        specs.append(TemplateSpec.model_validate(d))
    return specs


def build(spec: TemplateSpec, k: int, n_decoys: int, seed: int):
    pack = to_pack(spec)
    rep = GenerationReport()
    items = generate_domain(spec.name, pack, None, DECISION_TIME, {}, k, n_decoys, 0.5, seed,
                            report=rep, world_fn=template_world(spec, pack), max_tries=300)
    return pack, items, rep


def evaluate(specs, k, n_decoys, seed, cfg: VerifierConfig | None = None):
    rows, na = [], {}
    for s in specs:
        pack, items, rep = build(s, k, n_decoys, seed)
        if rep.not_applicable:
            na[s.name] = rep.not_applicable[s.name]
        rows += run_items(items, {s.name: Verifier(pack, cfg)})
    return rows, na


def summarise(rows, na, conf=0.95):
    faults = [r for r in rows if r.item.kind == "fault"]
    clean = [r for r in rows if r.item.kind != "fault"]
    out = {"templates": len({r.item.domain for r in rows}), "faults": len(faults), "clean": len(clean),
           "not_applicable": na, "per_class": {}, "false_alarm_items": [r.item.id for r in clean if r.flagged]}
    out["false_alarm"] = [sum(r.flagged for r in clean), len(clean)]
    for cls in HETVABHASA:
        by_t = defaultdict(list)
        for r in faults:
            if r.item.hetvabhasa == cls:
                by_t[r.item.domain].append(r)
        if not by_t:
            continue
        ok = sum(all(x.hit for x in rs) for rs in by_t.values())
        any_ = sum(all(x.flagged for x in rs) for rs in by_t.values())
        items_hit = sum(x.hit for rs in by_t.values() for x in rs)
        n_items = sum(len(rs) for rs in by_t.values())
        lo, hi = wilson(ok, len(by_t), conf)
        out["per_class"][cls] = {
            "templates": len(by_t), "templates_all_hit": ok, "template_lo": round(lo, 4),
            "template_hi": round(hi, 4), "items": n_items, "item_recall": round(items_hit / n_items, 4),
            "templates_all_flagged": any_,
            "failing_templates": sorted(t for t, rs in by_t.items() if not all(x.hit for x in rs))[:12],
            "failing_operators": dict(Counter(x.item.operator for rs in by_t.values() for x in rs if not x.hit))}
    out["baselines"] = {}
    for b in BASELINES:
        out["baselines"][b] = {
            "fault_detection": round(sum(r.baselines[b] for r in faults) / len(faults), 4),
            "false_alarm": round(sum(r.baselines[b] for r in clean) / len(clean), 4)}
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev")
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--decoys", type=int, default=6)
    ap.add_argument("--seed", type=int, default=101)
    ap.add_argument("--templates", default=str(ROOT / "templates" / "valid"))
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    specs = load(Path(a.templates), a.split)
    rows, na = evaluate(specs, a.k, a.decoys, a.seed)
    res = summarise(rows, na)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(res, indent=1))
    print(f"templates={res['templates']} faults={res['faults']} false_alarm={res['false_alarm']}")
    for c, s in res["per_class"].items():
        print(f"{c:18s} templates {s['templates_all_hit']}/{s['templates']} lo={s['template_lo']} item_recall={s['item_recall']} fail_ops={s['failing_operators']}")
    print("baselines", res["baselines"])
    print("not_applicable", {k: v for k, v in list(na.items())[:5]}, len(na))
