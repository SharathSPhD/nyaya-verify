"""Threshold sensitivity of the AML rules on SAML-D (local file, aggregate output only).

Each numeric threshold is moved by -25% and +25% on a train-period slice (first N rows) and account-level
precision/recall of "any rule fired" is reported, so a result that depends on one tuned value is visible.
  python scripts/regtech_sensitivity.py /path/SAML-D.csv --limit 1500000
"""
import argparse
import json
import sys
from dataclasses import fields, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
from nyaya_verify.regtech import AMLMonitor  # noqa: E402
from nyaya_verify.regtech import external as X  # noqa: E402
from nyaya_verify.regtech.aml import AMLConfig  # noqa: E402

KEYS = ("structuring_agg_min_count", "fan_min_counterparties", "fan_long_min_counterparties", "pass_through_ratio",
        "chain_amount_tolerance", "change_z", "change_ratio", "velocity_max_count")


def score(txns, ltype, cfg):
    mon = AMLMonitor(cfg)
    tx = mon._prep(txns)
    flagged = set()
    for a in mon.analyze(tx):
        flagged.add(a.account)
        flagged.update(a.details.get("accounts", []))
    risky = {x for t in tx if t.id in ltype for x in (t.src, t.dst)}
    accts = {x for t in tx for x in (t.src, t.dst)}
    tp = len(flagged & risky)
    return {"flagged": len(flagged), "precision": round(tp / len(flagged), 4) if flagged else 0.0,
            "recall": round(tp / len(risky), 4), "accounts": len(accts)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("path"); ap.add_argument("--limit", type=int, default=1_500_000)
    a = ap.parse_args()
    txns, _, ltype = X.load_samld(a.path, a.limit, 0)
    base = AMLConfig()
    out = {"base": score(txns, ltype, base)}
    for k in KEYS:
        v = getattr(base, k)
        for f in (0.75, 1.25):
            nv = v * f
            nv = max(1, round(nv)) if isinstance(v, int) else nv
            out[f"{k} x{f}"] = {"value": nv, **score(txns, ltype, replace(base, **{k: nv}))}
    Path(__file__).parents[1].joinpath("results/regtech/samld-sensitivity.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
