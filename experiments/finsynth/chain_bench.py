"""Full chain on a held-out finsynth release: data -> RegTech software -> ML -> (scripted) agent -> verifier.

    finsynth --size small --seed 11 --out /tmp/fs11
    python experiments/finsynth/chain_bench.py /tmp/fs11 results/chain-v0.1.md

Models are trained on the checked-in release (seed 7) and evaluated on a different seed. The agents are
deterministic policies, not LLMs: they isolate what the regtech evidence adds from LLM variance. An LLM agent
arm is a separate run (claude -p). Verifier input = bridge-built ledger evidence + (for the regtech agent) the
RT-* evidence it relied on.
"""
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import bridge as B  # noqa: E402
from nyaya_verify.core.pack import DomainPack  # noqa: E402
from nyaya_verify.core.verifier import Verifier, VerifierConfig  # noqa: E402
from nyaya_verify.regtech import data as D  # noqa: E402
from nyaya_verify.regtech.aml import AMLMonitor  # noqa: E402
from nyaya_verify.regtech.ml import MLTier  # noqa: E402
from nyaya_verify.regtech.pipeline import RegTech, enrich_case  # noqa: E402
from nyaya_verify.regtech.screening import Screener  # noqa: E402
from nyaya_verify.regtech.train import train_all  # noqa: E402

HERE = Path(__file__).parent
root = Path(sys.argv[1])
models = Path("/tmp/chain-models")
train_all(None, models, seed=0)                       # checked-in release (seed 7)
cfgp = Path(__file__).parents[2] / "configs" / "regtech.yaml"
entries = D.load_watchlist(root)
rt_rules = RegTech.from_config(cfgp, entries=entries)
rt_ml = RegTech.from_config(cfgp, entries=entries, models_dir=models)
led = B.AmlLedger(root)
ver = {"screening": Verifier(DomainPack.from_yaml(HERE / "screening.yaml"), VerifierConfig()),
       "aml": Verifier(B.aml_pack_for(led), VerifierConfig())}


def prf(pred, gold):
    tp = sum(p and g for p, g in zip(pred, gold))
    fp = sum(p and not g for p, g in zip(pred, gold))
    fn = sum((not p) and g for p, g in zip(pred, gold))
    return {"n": len(gold), "flagged": tp + fp, "precision": tp / (tp + fp) if tp + fp else 0.0,
            "recall": tp / (tp + fn) if tp + fn else 0.0}


def verifier_stats(rows):
    """rows: (agent_correct, verdict). Returns how the verifier relates to decision correctness."""
    wrong = [v for ok, v in rows if not ok]
    right = [v for ok, v in rows if ok]
    return {"n": len(rows), "decision_acc": sum(ok for ok, _ in rows) / len(rows),
            "wrong_decisions": len(wrong), "wrong_flagged": sum(v != "accept" for v in wrong),
            "right_decisions": len(right), "right_flagged": sum(v != "accept" for v in right),
            "verdicts": dict(Counter(v for _, v in rows))}


# ------------------------------------------------------------------------------------ screening
alerts = B.screening_alerts(root)
cust = {c["customer_id"]: c for c in csv.DictReader((root / "screening/customers.csv").open())}
gold, s_rules, s_ml, naive, aware = [], [], [], [], []
agents = {"naive": [], "regtech": []}
for a in alerts.values():
    c = cust[a["customer_id"]]
    name = f"{c['first']} {c['last']}"
    g = a["label"] == "true_match"
    o_r = rt_rules.screen(name, c["dob"], c["country"])
    o_m = rt_ml.screen(name, c["dob"], c["country"])
    gold.append(g)
    s_rules.append(o_r.disposition != "clear")
    s_ml.append(o_m.disposition != "clear")
    claims = {"dob_match": a["dob_match"] == "True", "country_match": a["country_match"] == "True",
              "name_similarity": float(a["name_similarity"])}
    for who, esc, outcome in (("naive", float(a["name_similarity"]) >= 0.88, None),
                              ("regtech", o_m.disposition != "clear", o_m)):
        rec = {"output_id": f"{who}-{a['alert_id']}", "alert_id": a["alert_id"],
               "agent_output": {"claims": claims, "disposition": "escalate" if esc else "discard",
                                "narrative": ""}}
        case = B.screening_case(rec, alerts)
        if outcome is not None:
            case = enrich_case(case, outcome.evidence(a["alert_id"], case.decision_time))
        tr = ver["screening"].verify(case, B.screening_argument(rec, case))
        agents[who].append((esc == g, tr.verdict))
S = {"1 software rules alone": prf(s_rules, gold), "2 rules + ML": prf(s_ml, gold)}
SA = {k: verifier_stats(v) for k, v in agents.items()}

# ------------------------------------------------------------------------------------ AML
rows, labels, ids, alerts_all = D.aml_training(root)
ml = MLTier.load(models / "aml.json")
rowby = dict(zip(ids, rows))
scen_by = defaultdict(set)
for al in alerts_all:
    scen_by[al.account].add(al.scenario)
    for acc in al.details.get("accounts", []):
        scen_by[acc].add(al.scenario)
TYP = {"structuring": "structuring", "fan_in": "smurfing_fan_in", "fan_out": "fan_out_layering",
       "layering_chain": "fan_out_layering", "round_trip": "cycle", "pass_through": "rapid_pass_through",
       "profile_mismatch": "trade_over_invoicing"}
TYP_EXTRA = {"shell_layering": "layering_chain", "mule_app_scam": "fan_in",
             "cash_commingling": "profile_mismatch"}   # documented guesses; see gap issues
gold, a_rules, a_ml = [], [], []
by_typ = defaultdict(lambda: [0, 0, 0])      # n, rules flagged, rules+ML flagged
agents = {"naive": [], "regtech": []}
typ_ok = [0, 0]
for sid, s in led.schemes.items():
    g = s["kind"] == "laundering"
    subj = s["facts"]["subject"]
    scen = scen_by.get(subj, set())
    fl_r = bool(scen)
    fl_m = fl_r or (subj in rowby and ml.score(rowby[subj]) >= 0.5)
    bt = by_typ[("L " if g else "decoy ") + s["typology"]]
    bt[0] += 1
    bt[1] += fl_r
    bt[2] += fl_m
    gold.append(g)
    a_rules.append(fl_r)
    a_ml.append(fl_m)
    f = led.facts(sid)
    for who, sar in (("naive", f["total_amount"] >= 50000), ("regtech", fl_m)):
        if who == "regtech":
            cand = [TYP[x] for x in sorted(scen) if x in TYP]
            typ = cand[0] if sar and cand else ("structuring" if sar else "none")
            if g:
                typ_ok[1] += 1
                typ_ok[0] += typ == f["typology"]
        else:
            typ = "structuring" if sar else "none"
        claims = {"typology": typ, "txn_count": f["txn_count"], "total_amount": f["total_amount"],
                  "window_start": f["window_start"], "window_end": f["window_end"],
                  "beneficiary_account": f["beneficiary_account"], "subject_account": subj}
        t = datetime(2026, 3, 31, 23, 0)
        rec = {"output_id": f"{who}-{sid}", "scheme_id": sid,
               "agent_output": {"claims": claims, "disposition": "file_sar" if sar else "close_alert",
                                "narrative": ""},
               "case_record": {"decision_time": t.isoformat(), "kyc_as_of": "2026-01-01",
                               "bundle_complete": True, "txn_ids_in_bundle": s["txn_ids"],
                               "searches": [{"performed": True, "type": "adverse_media"}]}}
        case = B.aml_case(rec, led)
        tr = ver["aml"].verify(case, B.aml_argument(rec, case))
        agents[who].append((sar == g, tr.verdict))
A = {"1 software rules alone": prf(a_rules, gold), "2 rules + ML": prf(a_ml, gold)}
AA = {k: verifier_stats(v) for k, v in agents.items()}

L = ["# Full chain on a held-out finsynth release", "",
     f"Release `{root.name}` (models trained on the checked-in seed-7 release). Agents are scripted policies, "
     "not LLMs.", ""]
for dom, st, ag, extra in (("Screening (alert disposition)", S, SA, ""),
                           ("AML (scheme disposition, subject account)", A, AA,
                            f"Regtech agent typology correct on laundering schemes: {typ_ok[0]}/{typ_ok[1]}.")):
    L += [f"## {dom}", "", "| stage | n | flagged | precision | recall |", "|---|---|---|---|---|"]
    L += [f"| {k} | {v['n']} | {v['flagged']} | {v['precision']:.1%} | {v['recall']:.1%} |" for k, v in st.items()]
    L += ["", "| agent | decision acc | wrong decisions | wrong flagged by verifier | right decisions | "
          "right but flagged | verdicts |", "|---|---|---|---|---|---|---|"]
    for k, v in ag.items():
        L.append(f"| {k} | {v['decision_acc']:.1%} | {v['wrong_decisions']} | {v['wrong_flagged']} | "
                 f"{v['right_decisions']} | {v['right_flagged']} | {v['verdicts']} |")
    L += ["", extra, ""]
    if dom.startswith("AML"):
        L += ["| scheme (L = laundering) | n | rules flag | rules+ML flag |", "|---|---|---|---|"]
        L += [f"| {k} | {n} | {r} ({r / n:.0%}) | {m} ({m / n:.0%}) |" for k, (n, r, m) in sorted(by_typ.items())]
        L += [""]
out = "\n".join(L)
print(out)
if len(sys.argv) > 2:
    Path(sys.argv[2]).write_text(out)
    Path(sys.argv[2]).with_suffix(".json").write_text(json.dumps({"screening": {"stages": S, "agents": SA},
                                                                "aml": {"stages": A, "agents": AA}}, indent=1))
