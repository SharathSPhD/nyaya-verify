"""Head to head: AnTT proof-checking arm vs Nyaya verifier vs rule-trace, on the same generated items.

usage: python experiments/formal_arm.py --templates templates/dev [--limit 10] [--k 5] [--decoys 6] [--out results/formal/dev.json]
Needs ANTT_BIN and ANTT_LIB (see configs/formal.yaml). No model calls.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from certify import build, load  # noqa: E402
from nyaya_verify.core.findings import HETVABHASA  # noqa: E402
from nyaya_verify.core.verifier import Verifier  # noqa: E402
from nyaya_verify.evaluation.baselines import rule_trace  # noqa: E402
from nyaya_verify.evaluation.stats import mcnemar_exact, wilson  # noqa: E402
from nyaya_verify.formal import AnttArm, load_config  # noqa: E402

ROOT = Path(__file__).parents[1]


def run(templates: Path, limit: int, k: int, decoys: int, seed: int):
    specs = load(templates)[:limit]
    arm = AnttArm(load_config())
    rows = []
    for s in specs:
        pack, items, _ = build(s, k, decoys, seed)
        v = Verifier(pack)
        t0 = time.time()
        verdicts = arm.check_many([(it.id, it.case, it.argument, pack) for it in items])
        dt = time.time() - t0
        for it in items:
            tr = v.verify(it.case, it.argument)
            fv = verdicts[it.id]
            rows.append({"template": s.name, "id": it.id, "kind": it.kind, "cls": it.hetvabhasa,
                         "op": it.operator, "nyaya": sorted(tr.fault_classes), "formal": sorted(fv.failed),
                         "formal_error": fv.error, "rule_trace": bool(rule_trace(it.case, it.argument, pack)),
                         "formal_s": dt / max(1, len(items))})
    return rows, arm


def summarise(rows):
    faults = [r for r in rows if r["kind"] == "fault"]
    clean = [r for r in rows if r["kind"] != "fault"]
    out = {"items": len(rows), "faults": len(faults), "clean": len(clean),
           "formal_errors": sum(bool(r["formal_error"]) for r in rows), "per_class": {}}
    for cls in HETVABHASA:
        fs = [r for r in faults if r["cls"] == cls]
        if not fs:
            continue
        out["per_class"][cls] = {
            "n": len(fs),
            "nyaya": sum(bool(r["nyaya"]) for r in fs) / len(fs),
            "rule_trace": sum(r["rule_trace"] for r in fs) / len(fs),
            "formal_flag": sum(bool(r["formal"]) for r in fs) / len(fs),
            "formal_right_class": sum(cls in r["formal"] for r in fs) / len(fs),
            "formal_missed_ops": sorted({r["op"] for r in fs if not r["formal"]})}
    out["false_alarm"] = {
        "nyaya": sum(bool(r["nyaya"]) for r in clean), "rule_trace": sum(r["rule_trace"] for r in clean),
        "formal": sum(bool(r["formal"]) for r in clean), "n": len(clean),
        "formal_fa_audits": _count(r["formal"] for r in clean)}
    b = sum(bool(r["formal"]) and not r["nyaya"] for r in faults)
    c = sum(bool(r["nyaya"]) and not r["formal"] for r in faults)
    out["formal_vs_nyaya_faults"] = {"formal_only": b, "nyaya_only": c, "p": mcnemar_exact(b, c)}
    out["formal_seconds_per_item"] = sum(r["formal_s"] for r in rows) / max(1, len(rows))
    return out


def _count(it):
    d = defaultdict(int)
    for fs in it:
        for f in fs:
            d[f] += 1
    return dict(d)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--templates", default=str(ROOT / "templates" / "dev"))
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--decoys", type=int, default=6)
    ap.add_argument("--seed", type=int, default=101)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    rows, arm = run(Path(a.templates), a.limit, a.k, a.decoys, a.seed)
    res = summarise(rows)
    res["antt_seconds_total"] = arm.stats.seconds
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps({"summary": res, "rows": rows}, indent=1))
    print(json.dumps(res, indent=1))
