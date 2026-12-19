"""Writes a release: CSV/JSONL files, manifest with sha256, quality report. Deterministic given (size, seed)."""
from __future__ import annotations

import csv
import hashlib
import json
import random
from pathlib import Path

from . import SCHEMA_VERSION, __version__, aml, faults, fraud, oracle, quality, screening

SIZES = {"tiny": dict(n_watch=60, n_cust=600, n_cards=200, per=15), "small": dict(n_watch=300, n_cust=4000, n_cards=1500, per=40),
         "medium": dict(n_watch=2000, n_cust=40000, n_cards=15000, per=200), "large": dict(n_watch=10000, n_cust=400000, n_cards=150000, per=1000)}


def _csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)


def _jsonl(path: Path, rows) -> None:
    with path.open("w") as f:
        for r in rows: f.write(json.dumps(r, sort_keys=True) + "\n")


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


def generate(out: Path, size: str = "small", seed: int = 7, variants: bool = False, extended: bool = False) -> dict:
    cfg = SIZES[size]; out.mkdir(parents=True, exist_ok=True)
    for d in ("aml", "screening", "fraud", "agent_outputs"): (out / d).mkdir(exist_ok=True)
    led = aml.build(random.Random(f"{seed}:aml"), size, variants=variants, extended=extended)
    _csv(out / "aml/customers.csv", led.customers); _csv(out / "aml/accounts.csv", led.accounts); _csv(out / "aml/transactions.csv", led.txns)
    _jsonl(out / "aml/schemes.jsonl", led.schemes)
    ao = faults.produce(random.Random(f"{seed}:aml-faults"), led, cfg["per"])
    _jsonl(out / "agent_outputs/aml_outputs.jsonl", ao)
    sc = screening.build(random.Random(f"{seed}:scr"), cfg["n_watch"], cfg["n_cust"])
    _csv(out / "screening/watchlist.csv", sc["watchlist"]); _csv(out / "screening/customers.csv", sc["customers"]); _csv(out / "screening/alerts.csv", sc["alerts"])
    so = screening.outputs(random.Random(f"{seed}:scr-faults"), sc, cfg["per"])
    _jsonl(out / "agent_outputs/screening_outputs.jsonl", so)
    fr = fraud.build(random.Random(f"{seed}:fraud"), cfg["n_cards"], per_scn=max(10, cfg["per"] // 2))
    _csv(out / "fraud/cards.csv", fr["cards"]); _csv(out / "fraud/transactions.csv", fr["txns"])
    _jsonl(out / "fraud/scenarios.jsonl", fr["scenarios"])
    ix = {t["txn_id"]: t for t in led.txns}; sch = {s["scheme_id"]: s for s in led.schemes}; al = {a["alert_id"]: a for a in sc["alerts"]}
    mism = sum(1 for r in ao if (r["fault_class"] is None and oracle.verify(r, ix, sch)) or (r["fault_class"] and r["fault_class"] not in oracle.verify(r, ix, sch)))
    mism += sum(1 for r in so if (r["fault_class"] is None and screening.oracle(r, al)) or (r["fault_class"] and r["fault_class"] not in screening.oracle(r, al)))
    report = {"schema_version": SCHEMA_VERSION, "generator_version": __version__, "size": size, "seed": seed, **({"variants": True} if variants else {}), **({"extended_variants": True} if extended else {}),
              "counts": {"aml_txns": len(led.txns), "aml_schemes": len(led.schemes), "screening_alerts": len(sc["alerts"]), "fraud_txns": len(fr["txns"]),
                         "agent_outputs": len(ao) + len(so),
                         "faults_by_class": {k: v for k, v in sorted(__import__("collections").Counter(r["fault_class"] for r in ao + so if r["fault_class"]).items())}},
              "integrity": quality.integrity(led), "synthetic_identifier_scan": quality.synthetic_id_scan(led),
              "amounts": quality.amount_summary(led), "rule_baseline_utility": quality.rule_baseline(led),
              "oracle_agreement": {"outputs_checked": len(ao) + len(so), "oracle_disagrees_with_label": mism}}
    (out / "quality_report.json").write_text(json.dumps(report, indent=2, sort_keys=True))
    write_manifest(out)
    return report


def write_manifest(out: Path) -> None:
    files = sorted(p for p in out.rglob("*") if p.is_file() and p.name != "MANIFEST.json")
    (out / "MANIFEST.json").write_text(json.dumps({"files": {str(p.relative_to(out)): {"sha256": _sha(p), "bytes": p.stat().st_size} for p in files}}, indent=2, sort_keys=True))
