"""Feed a fintwin (ABM digital twin) release through the RegTech tiers, split by laundering evasion level.

  fintwin generate --size medium --seed 7 --out /tmp/twm7
  python scripts/regtech_twin.py /tmp/twm7 [--train DIR_FINSYNTH_RELEASE] [--url http://localhost:8800 --run RUN]
Reports: scenario-rule recall per evasion level, typology top-1 and disposition, and (with --train) transfer of a model
trained on another release. Aggregates only; writes results/regtech/twin-<name>.json.
"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
from nyaya_verify.regtech import AMLMonitor, MLTier  # noqa: E402
from nyaya_verify.regtech import data as D  # noqa: E402
from nyaya_verify.regtech.typology import BENIGN_ALL, LAUNDERING_ALL, assess_case  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("release", nargs="?")
    ap.add_argument("--url"); ap.add_argument("--run"); ap.add_argument("--train")
    a = ap.parse_args()
    if a.url:
        from nyaya_verify.connectors.fintwin import fetch_release
        root = fetch_release(a.url, a.run)
    else:
        root = Path(a.release)
    pairs, med = D.load_schemes(root)
    mon = AMLMonitor()
    model = None
    if a.train:
        rows, y, _, _ = D.aml_case_training(Path(a.train))
        model = MLTier.train(rows, y, kind="gbt")
    per = defaultdict(Counter)
    for s, tx in pairs:
        al = mon.analyze(tx)
        c = assess_case(tx, al, ref_median=med, ml=model)
        ev = s.get("evasion", "none")
        k = ("laundering" if s["kind"] == "laundering" else "benign", ev)
        per[k]["n"] += 1
        per[k]["any_scenario"] += bool(al)
        per[k]["top1"] += c.top == s["typology"]
        per[k]["top_in_class"] += (c.top in LAUNDERING_ALL) == (s["kind"] == "laundering")
        per[k]["alert"] += c.disposition == "alert"
        per[k]["clear"] += c.disposition == "clear"
        if model:
            per[k]["ml_laundering"] += (c.ml_score or 0) >= 0.5
    bytyp = defaultdict(Counter)
    for s, tx in pairs:
        c = assess_case(tx, mon.analyze(tx), ref_median=med)
        bytyp[s["typology"]]["n"] += 1
        bytyp[s["typology"]]["top1"] += c.top == s["typology"]
        bytyp[s["typology"]]["alert"] += c.disposition == "alert"
    rep = {"release": str(root), "schemes": len(pairs),
           "by_kind_and_evasion": {f"{k[0]}/{k[1]}": dict(v) for k, v in sorted(per.items())},
           "by_typology": {k: dict(v) for k, v in sorted(bytyp.items())}, "ml_trained_on": a.train}
    out = Path(__file__).parents[1] / "results" / "regtech" / f"twin-{Path(str(root)).name}.json"
    out.write_text(json.dumps(rep, indent=1)); print(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()
