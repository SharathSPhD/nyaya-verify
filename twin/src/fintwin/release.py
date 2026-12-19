"""Build a twin world and write a finsynth-schema release (ABM_CONTRACT.md), gated by finsynth's own quality and oracle."""
from __future__ import annotations

import csv
import hashlib
import json
import random
import types
from collections import Counter
from pathlib import Path

from . import __version__
from .calibrate import run_checks
from .model import THRESHOLD
from . import ecosystem, reporting
from .fraud import build_fraud
from .screening import build_screening, build_watchlist
from .typologies import DECOYS, FINSYNTH_TYPOLOGIES, run_crime
from .world import Config, World, build_world, run_baseline

SOURCE = "abm-twin"
SIZES = {"tiny": dict(n_persons=600, days=120, n_watch=120, fraud_scenarios=40),
         "small": dict(n_persons=2500, days=150, n_watch=300, fraud_scenarios=100),
         "medium": dict(n_persons=12000, days=180, n_watch=1000, fraud_scenarios=400),
         "large": dict(n_persons=60000, days=180, n_watch=2000, fraud_scenarios=1500)}


class ReleaseRejected(Exception):
    pass


def build(cfg: Config, monitor=None) -> World:
    w = build_world(cfg)
    run_baseline(w)
    w.watch = build_watchlist(w, random.Random(f"{cfg.seed}:watch"))
    run_crime(w, monitor)
    w.led.txns.sort(key=lambda t: t["ts"])
    w.screening = build_screening(w)
    w.fraud = build_fraud(w)
    ecosystem.build_ecosystem(w)
    w.eco_reporting = reporting.run(w)
    for t in w.led.txns:                                   # geography columns for analytics (not labels)
        t["src_country"] = w.acct_country[t["src_account"]]
        t["dst_country"] = w.acct_country[t["dst_account"]]
    return w


def config_for(size: str, seed: int = 7, **over) -> Config:
    return Config(seed=seed, **{**SIZES[size], **over})


def _csv(path: Path, rows: list[dict], source: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("")
        return
    if source:
        rows = [{**r, "source": SOURCE} for r in rows]
    with path.open("w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        wr.writeheader()
        wr.writerows(rows)


def _jsonl(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as f:
        for r in rows:
            f.write(json.dumps({**r, "source": SOURCE}, sort_keys=True) + "\n")


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    h.update(p.read_bytes())
    return h.hexdigest()


def write_release(w: World, out: Path, per_class: int = 20, require_gate: bool = True) -> dict:
    try:
        from finsynth import faults, oracle, quality, screening as fscreen
    except ImportError as e:  # pragma: no cover
        raise ReleaseRejected("finsynth must be installed (pip install -e dataset) for the quality gate and oracle") from e
    seed, led = w.cfg.seed, w.led
    out.mkdir(parents=True, exist_ok=True)
    _csv(out / "aml/customers.csv", led.customers)
    _csv(out / "aml/accounts.csv", led.accounts)
    _csv(out / "aml/transactions.csv", led.txns)
    _jsonl(out / "aml/schemes.jsonl", [{k: v for k, v in s.items()} for s in led.schemes])
    sc, fr = w.screening, w.fraud
    _csv(out / "screening/watchlist.csv", sc["watchlist"], source=False)
    _csv(out / "screening/customers.csv", sc["customers"])
    _csv(out / "screening/alerts.csv", sc["alerts"])
    _csv(out / "fraud/cards.csv", fr["cards"])
    _csv(out / "fraud/transactions.csv", fr["txns"])
    _jsonl(out / "fraud/scenarios.jsonl", fr["scenarios"])
    _csv(out / "geo/jurisdictions.csv", [j.public() for j in sorted(w.js.values(), key=lambda j: j.iso2)], source=False)
    if w.ownership:
        _csv(out / "graph/ownership.csv", w.ownership, source=False)
    for rel, rows in (("banks/banks.csv", w.eco_banks), ("banks/correspondent_relationships.csv", w.eco_corr), ("kyc/customers_kyc.csv", w.eco_kyc),
                      ("kyc/addresses.csv", w.eco_addr), ("corporate/legal_entities.csv", w.eco_entities), ("corporate/ownership_edges.csv", w.eco_edges),
                      ("corporate/ubo.csv", w.eco_ubo), ("payments/rails.csv", w.eco_rails), ("payments/cards.csv", w.eco_cards), ("payments/mandates.csv", w.eco_mandates), ("payments/dd_returns.csv", w.eco_returns), ("payments/chargebacks.csv", w.eco_chargebacks), ("payments/declined_attempts.csv", w.eco_declines), ("trade/invoices.csv", w.eco_invoices), ("trade/documents.csv", w.eco_trade_docs)):
        _csv(out / rel, rows)
    rp = w.eco_reporting
    _csv(out / "reporting/tm_alerts.csv", rp["alerts"])
    _csv(out / "reporting/sar.csv", rp["sars"])
    _csv(out / "reporting/ctr.csv", rp["ctrs"])
    _csv(out / "reporting/scam_reports.csv", rp["scam_reports"])
    _jsonl(out / "messaging/messages.jsonl", w.eco_messages)
    _jsonl(out / "messaging/statements.jsonl", w.eco_statements)
    _jsonl(out / "trade/letters_of_credit.jsonl", w.eco_lcs)
    # agent outputs for typologies finsynth's generator supports; twin-only typologies are cases without seeded faults
    known = set(FINSYNTH_TYPOLOGIES) | set(DECOYS)
    view = types.SimpleNamespace(txns=led.txns, accounts=led.accounts, customers=led.customers,
                                 schemes=[s for s in led.schemes if s["typology"] in known])
    ao = faults.produce(random.Random(f"{seed}:aml-faults"), view, per_class)
    so = fscreen.outputs(random.Random(f"{seed}:scr-faults"), sc, per_class)
    _jsonl(out / "agent_outputs/aml_outputs.jsonl", ao)
    _jsonl(out / "agent_outputs/screening_outputs.jsonl", so)
    ix = {t["txn_id"]: t for t in led.txns}
    sch = {s["scheme_id"]: s for s in led.schemes}
    al = {a["alert_id"]: a for a in sc["alerts"]}
    mism = sum(1 for r in ao if (r["fault_class"] is None and oracle.verify(r, ix, sch)) or (r["fault_class"] and r["fault_class"] not in oracle.verify(r, ix, sch)))
    mism += sum(1 for r in so if (r["fault_class"] is None and fscreen.oracle(r, al)) or (r["fault_class"] and r["fault_class"] not in fscreen.oracle(r, al)))
    integ = quality.integrity(led)
    violations = (sum(v for k, v in integ.items() if k != "unique_txn_ids" and isinstance(v, int)) + (0 if integ["unique_txn_ids"] else 1)
                  + sum(quality.synthetic_id_scan(led)["violations"].values()))
    by_ev = {}
    for lv in ("low", "medium", "high"):
        sub = types.SimpleNamespace(txns=led.txns, schemes=[s for s in led.schemes if s["kind"] != "laundering" or s.get("evasion") == lv])
        by_ev[lv] = {k: v.get("recall") for k, v in quality.rule_baseline(sub).items() if isinstance(v, dict)
                     and v.get("recall") is not None}
    cal = run_checks(w)
    eco = ecosystem.checks(w)
    rsum = reporting.summary(w, w.eco_reporting)
    bad_ctr = sum(1 for c in w.eco_reporting["ctrs"] if c["total_amount"] <= THRESHOLD)
    eco["violations"].update({k: v for k, v in (("late_sars", rsum["late_sars"]), ("ctr_below_threshold", bad_ctr)) if v})
    eco["total_violations"] = sum(eco["violations"].values())
    eco["reporting"] = rsum
    tails_ok = all(c["pass"] for c in cal["checks"] if c.get("kind") == "external_reference")      # issue 93: tails must sit inside the public-reference envelope
    accepted = violations == 0 and mism == 0 and eco["total_violations"] == 0 and tails_ok
    report = {"generator": f"fintwin {__version__}", "source": SOURCE, "seed": seed, "config": w.cfg.__dict__ | {},
              "accepted": accepted,
              "counts": {"persons": len(w.persons), "businesses": len(w.businesses), "banks": len(w.banks),
                         "jurisdictions": len(w.js), "aml_txns": len(led.txns), "aml_schemes": len(led.schemes),
                         "laundering_by_typology": dict(sorted(Counter(s["typology"] for s in led.schemes if s["kind"] == "laundering").items())),
                         "decoys_by_type": dict(sorted(Counter(s["typology"] for s in led.schemes if s["kind"] != "laundering").items())),
                         "screening_alerts": len(sc["alerts"]), "fraud_txns": len(fr["txns"]),
                         "fraud_scenarios": dict(sorted(Counter(s["kind"] for s in fr["scenarios"]).items())),
                         "agent_outputs": len(ao) + len(so)},
              "integrity": integ, "synthetic_identifier_scan": quality.synthetic_id_scan(led),
              "amounts": quality.amount_summary(led), "rule_baseline_utility": quality.rule_baseline(led), "rule_baseline_by_evasion": by_ev,
              "oracle_agreement": {"outputs_checked": len(ao) + len(so), "oracle_disagrees_with_label": mism},
              "calibration": cal, "ecosystem": eco, "open_data": w.provenance}
    ad = getattr(w, "adaptation", None)
    if ad:
        L = ad["log"]
        report["adaptation"] = {"epochs": ad["epochs"], "epoch_days": ad["epoch_days"], "monitor": f"{w.cfg.monitor}" + (" per bank" if w.cfg.per_bank else " pooled"),
                                "detection_by_epoch": [round(sum(x["caught"] for x in L if x["epoch"] == e) / max(1, sum(1 for x in L if x["epoch"] == e)), 3) for e in range(ad["epochs"])],
                                "schemes_by_epoch": [sum(1 for x in L if x["epoch"] == e) for e in range(ad["epochs"])],
                                "style_mix_by_epoch": [dict(Counter(x["style"] for x in L if x["epoch"] == e)) for e in range(ad["epochs"])]}
        _csv(out / "crime/adaptation_log.csv", L)
    (out / "quality_report.json").write_text(json.dumps(report, indent=2, sort_keys=True, default=str))
    files = sorted(p for p in out.rglob("*") if p.is_file() and p.name != "MANIFEST.json")
    (out / "MANIFEST.json").write_text(json.dumps({"files": {str(p.relative_to(out)): {"sha256": _sha(p), "bytes": p.stat().st_size} for p in files},
                                                   "model": f"fintwin {__version__}", "seed": seed, "source": SOURCE}, indent=2, sort_keys=True))
    if require_gate and not accepted:
        raise ReleaseRejected(f"gate failed: integrity violations={violations}, oracle disagreements={mism}, ecosystem violations={eco['total_violations']}, external-reference tails ok={tails_ok}")
    return report
