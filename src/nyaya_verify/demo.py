"""`nyaya demo`: a verified decision in each domain, and its audit trail, from a clean install with no files."""
from __future__ import annotations

import json
import os
import random
import secrets
from datetime import datetime
from pathlib import Path

from .audit import AuditLog
from .builtin import builtin_features, load_builtin
from .gate import ApprovalPolicy
from .sdk import Nyaya
from .synth.gold import build_gold
from .synth.worlds import get_world

WHEN = datetime(2026, 6, 1, 12)
SCENARIOS = {"screening": ["id_match", "name_dob_match", "dob_nonmatch", "weak_name"],
             "aml": ["structuring", "pass_through", "profile_ok"], "fraud": ["ato", "known_genuine"]}


def synthetic_case(domain: str, seed: int = 3):
    """A generated case and an argument that is correct for it (synthetic data, no real customer)."""
    pack, rng = load_builtin(domain), random.Random(seed)
    for _ in range(200):
        case = get_world(domain)(rng, f"demo-{domain}", builtin_features(), WHEN, {"scenarios": dict.fromkeys(SCENARIOS[domain], 1)})
        gold = build_gold(case, pack)
        if gold:
            return case, gold
    raise RuntimeError(f"no decidable synthetic {domain} case")


def wrong(argument, pack):
    """The same evidence with the opposite conclusion: what a confidently wrong agent produces."""
    bad = argument.model_copy(deep=True)
    p = bad.pratijna
    p.value = pack.opposite(p.predicate, p.value)
    bad.nigamana.decision = pack.decision_for(p.predicate, p.value)
    return bad


def run_demo(out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    log = out / "audit.jsonl"
    if log.exists():
        print(f"{log} exists; choose an empty --out directory")
        return 2
    key = os.environ.get("NYAYA_AUDIT_KEY") or secrets.token_hex(16)
    nyaya, policy = Nyaya(audit=AuditLog(log, key)), ApprovalPolicy()
    print("Synthetic cases, built-in rule packs, no model calls.\n")
    ok = True
    for domain in ("screening", "aml", "fraud"):
        case, gold = synthetic_case(domain)
        bad = wrong(gold, load_builtin(domain))
        gold = gold.model_copy(update={"narrative": ""})     # no free text: nothing would be left unread
        bad = bad.model_copy(update={"narrative": ""})
        (out / f"{domain}.request.json").write_text(json.dumps(
            {"case": case.model_dump(mode="json"), "adapter": "json",
             "output": {"kind": "json", "payload": gold.model_dump(mode="json")}}, indent=2))
        print(domain)
        for label, arg in (("correct argument ", gold), ("opposite decision", bad)):
            v = nyaya.verify(domain, case, arg)
            decision = arg.nigamana.decision
            line = f"  {label}: {decision:<17} -> {v.verdict}"
            if v.accepted and policy.requires(domain, decision, os.environ.get("NYAYA_REGION")):
                line += "  (ready for human approval)"
            print(line)
            if not v.accepted:
                print(f"      faults found: {', '.join(v.trace.fault_classes)}")
            ok &= v.accepted == (arg is gold)
    chain = nyaya.audit_log.verify_chain()
    print(f"\nAudit log: {log} ({chain.records} records, chain {'intact' if chain.ok else 'BROKEN'})")
    print(f"""
Next:
  NYAYA_AUDIT_KEY={key} nyaya audit show {log} --case demo-aml
  nyaya serve --audit-log {out / 'served.jsonl'}
  curl -d @{out / 'aml.request.json'} http://127.0.0.1:8787/v1/verify/aml""")
    return 0 if ok and chain.ok else 1
