"""Per-layer and system metrics from a finished Arena. Ground truth (scheme labels) is used only here, after the run."""
from __future__ import annotations

from collections import Counter, defaultdict
from statistics import mean, median


def _rate(a: float, b: float) -> float | None:
    return round(a / b, 4) if b else None


def system(a) -> dict:
    ex, rej = a.executed, a.rejected
    l_ex = [r for r in ex if r["label"] == 1]
    l_rej = [r for r in rej if r["label"] == 1]
    v_ex, v_rej = sum(r["amount"] for r in l_ex), sum(r["amount"] for r in l_rej)
    b_ex, b_rej = [r for r in ex if r["label"] == 0], [r for r in rej if r["label"] == 0]
    first_sar: dict[str, int] = {}
    for d, acct, _ in a.sar_log:
        first_sar.setdefault(acct, d)
    sch = {}
    for s in a.w.led.schemes:
        if s["kind"] != "laundering":
            continue
        sid = s["scheme_id"]
        legs = a.scheme_legs.get(sid, [])
        accts = set(s["accounts"]) | {x for r in legs for x in (r["src_account"], r["dst_account"])}
        d0 = min((r["_day"] for r in legs), default=None)
        hit = [first_sar[x] for x in accts if x in first_sar and d0 is not None and first_sar[x] >= d0]   # a SAR before the scheme existed is not a detection
        sch[sid] = (d0, min(hit) if hit else None, legs)
    detected = [v for v in sch.values() if v[1] is not None]
    lag = [v[1] - v[0] for v in detected if v[0] is not None]
    pre = sum(r["amount"] for v in detected for r in v[2] if r["_day"] <= v[1] and r in l_ex) if detected else 0.0
    exits = a.exit_log
    return {
        "laundering": {"attempted_value": round(v_ex + v_rej), "executed_value": round(v_ex), "interdicted_value": round(v_rej),
                       "interdiction_rate": _rate(v_rej, v_ex + v_rej), "txns_executed": len(l_ex), "txns_interdicted": len(l_rej)},
        "schemes": {"n": len(sch), "detected": len(detected), "detection_rate": _rate(len(detected), len(sch)),
                    "median_lag_days": median(lag) if lag else None, "mean_lag_days": round(mean(lag), 2) if lag else None,
                    "value_executed_before_first_sar": round(pre)},
        "customer_harm": {"lawful_txns_rejected": len(b_rej), "lawful_txns_total": len(b_ex) + len(b_rej),
                          "lawful_value_rejected": round(sum(r["amount"] for r in b_rej)),
                          "accounts_exited": len(exits), "exited_laundering_accounts": sum(1 for e in exits if e["truth"]),
                          "exited_decoy_accounts": sum(1 for e in exits if e["decoy"] and not e["truth"]),
                          "exited_lawful_accounts": sum(1 for e in exits if not e["truth"] and not e["decoy"])},
        "sars": {"filed": len(a.sar_log), "on_laundering_accounts": sum(1 for _, x, _ in a.sar_log if x in a.truth),
                 "precision": _rate(sum(1 for _, x, _ in a.sar_log if x in a.truth), len(a.sar_log))},
        "adversary": {"orgs_rerouted": sum(o.rerouted for o in a.orgs.values()),
                      "bank_safety_q": {o.org.oid: {b: round(q, 2) for b, q in sorted(o.q.items())} for o in a.orgs.values() if o.q}},
    }


def layers(a) -> dict:
    D = a.decisions
    out: dict = {}
    pos_all = {x for x in a.truth}
    # tier 1: rules
    rule = [d for d in D if d.rule_score >= 0.5]
    out["rules"] = {"cases_with_rule_alert": len(rule), "true": sum(d.truth for d in rule), "decoy": sum(d.decoy and not d.truth for d in rule),
                    "precision": _rate(sum(d.truth for d in rule), len(rule)),
                    "recall_accounts": _rate(len({d.account for d in rule if d.truth}), len(pos_all))}
    # tier 2: ML
    if any(d.ml_score is not None for d in D):
        only = [d for d in D if d.rule_score < 0.5 and (d.ml_score or 0) >= a.rt.review_at]
        both = [d for d in D if d.rule_score >= 0.5 and (d.ml_score or 0) >= a.rt.review_at]
        out["ml"] = {"cases_ml_only": len(only), "ml_only_true": sum(d.truth for d in only), "ml_only_precision": _rate(sum(d.truth for d in only), len(only)),
                     "rule_and_ml": len(both), "rule_and_ml_true": sum(d.truth for d in both)}
    # tier 3: AI agent
    ag = [d for d in D if d.agent]
    if ag:
        dec = Counter(d.decision for d in ag)
        sar = [d for d in ag if d.decision == "file_sar"]
        closed = [d for d in ag if d.decision == "close_alert"]
        q = [d for d in ag if d.action == "queue" or d.desk]
        out["desk"] = {"queued": len(q), "sar": sum(1 for d in q if d.desk == "sar"), "closed": sum(1 for d in q if d.desk == "close"),
                       "unworked_case_reviews": a.backlog_unworked, "sar_precision": _rate(sum(d.truth for d in q if d.desk == "sar"), sum(1 for d in q if d.desk == "sar"))}
        out["agent"] = {"kinds": dict(Counter(d.agent for d in ag)), "cases": len(ag), "decisions": dict(dec),
                        "sar_precision": _rate(sum(d.truth for d in sar), len(sar)),
                        "closed_but_laundering": sum(d.truth for d in closed), "closed_total": len(closed),
                        "escalated_laundering": sum(d.truth for d in ag if d.decision == "escalate_mlro"),
                        "escalated_total": dec.get("escalate_mlro", 0)}
    # tier 4: Nyaya
    ny = [d for d in ag if d.verdict not in (None, "unchecked", "n/a")]
    if ny:
        inj = [d for d in ny if d.injected]
        clean = [d for d in ny if not d.injected]
        out["nyaya"] = {"verdicts_final": dict(Counter(d.verdict for d in ny)), "repaired": sum(1 for d in ny if d.rounds > 0 and d.verdict == "accept"),
                        "injected_faults": len(inj), "injected_flagged": sum(1 for d in inj if d.verdict != "accept" or d.rounds > 0),
                        "clean_cases": len(clean), "clean_blocked_or_queued": sum(1 for d in clean if d.verdict != "accept"),
                        "fault_classes": dict(Counter(f for d in ny for f in d.faults)),
                        "acted_on_unverified_sars": 0}
    elif ag:
        inj = [d for d in ag if d.injected]
        out["nyaya"] = {"off": True, "injected_faults": len(inj), "injected_acted_on": sum(1 for d in inj if d.action == "sar")}
    # screening
    if a.screen_log:
        by = defaultdict(Counter)
        for s in a.screen_log:
            by[s["label"]][s["disposition"]] += 1
        tm = by.get("true_match", Counter())
        out["screening"] = {"by_label": {k: dict(v) for k, v in by.items()},
                            "true_match_recall_alert": _rate(tm["alert"], sum(tm.values())),
                            "true_match_recall_alert_or_review": _rate(tm["alert"] + tm["review"], sum(tm.values()))}
    if a.fraud_log:
        fr = [x for x in a.fraud_log if x["label"] == 1]
        ok = [x for x in a.fraud_log if x["label"] == 0]
        blocked = lambda x: x["disp"] in ("block", "blocked_card")
        out["fraud"] = {"fraud_events": len(fr), "fraud_value": round(sum(x["amount"] for x in fr)),
                        "value_stopped": round(sum(x["amount"] for x in fr if blocked(x))),
                        "recall_block": _rate(sum(1 for x in fr if blocked(x)), len(fr)),
                        "recall_block_or_review": _rate(sum(1 for x in fr if blocked(x) or x["disp"] == "review"), len(fr)),
                        "legit_blocked": sum(1 for x in ok if blocked(x)), "legit_total": len(ok)}
    return out


def report(a) -> dict:
    return {"config": {k: (list(v) if isinstance(v, tuple) else v) for k, v in a.cfg.__dict__.items()},
            "world": {"persons": len(a.w.persons), "accounts": len(a.w.led.accounts), "banks": len(a.w.banks), "days": a.w.cfg.days,
                      "txns": len(a.w.led.txns), "orgs": len(a.w.orgs)},
            "system": system(a), "layers": layers(a), "llm_calls": a.agent_calls, "agent_errors": list(getattr(a.agent, "errors", []))[:5]}
