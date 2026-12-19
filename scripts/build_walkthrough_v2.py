"""Real traces for explainer/technical.html v2: SDK + proof arm + audit chain, MCP loop, unextractable claim,
fail-closed inputs, finsynth cases. Output: JSON to argv[1]."""
import json, sys, tempfile, subprocess, os
from pathlib import Path
sys.path.insert(0, "experiments/finsynth")
from nyaya_verify.sdk import Nyaya
from nyaya_verify.audit import AuditLog
from nyaya_verify.core.verifier import VerifierConfig
out = {}
EX = Path("examples/aml")
case = json.loads((EX/"case.json").read_text()); bad = json.loads((EX/"argument_bad.json").read_text()); good = json.loads((EX/"argument_good.json").read_text())
import inspect
print(inspect.signature(AuditLog.__init__))
tmp = Path(tempfile.mkdtemp())
try:
    al = AuditLog(tmp/"audit.jsonl", key=b"demo")
except TypeError:
    al = AuditLog(tmp/"audit.jsonl")
ny = Nyaya(config=VerifierConfig(proof_arms=["rule-trace"]), audit=al)
def summ(v):
    return {"verdict": v.verdict, "findings": [f.to_dict() for f in v.trace.findings], "proofs": v.proofs,
            "feedback": v.feedback() if v.verdict == "repair" else None, "audit": {k: (str(x)[:20] if isinstance(x, str) and len(str(x))>20 else x) for k, x in (v.audit or {}).items() if k in ("seq","prev_hash","hash","verdict","case_id","pack_digest","config_hash","proof_digests")}}
out["case"] = {"id": case["id"], "evidence": [(e["id"], e["pramana"], e["facts"]) for e in case["evidence"]], "searches": case.get("searches", [])}
vb = ny.verify_argument("aml", __import__("nyaya_verify.core.model", fromlist=["Case"]).Case.model_validate(case), __import__("nyaya_verify.core.model", fromlist=["Argument"]).Argument.model_validate(bad))
vg = ny.verify_argument("aml", __import__("nyaya_verify.core.model", fromlist=["Case"]).Case.model_validate(case), __import__("nyaya_verify.core.model", fromlist=["Argument"]).Argument.model_validate(good))
out["loop"] = {"bad": summ(vb), "good": summ(vg), "bad_arg": {"hetu": [(h["attr"], h["value"]) for h in bad["hetu"]], "udaharana": bad["udaharana"], "decision": bad["nigamana"]["decision"]}, "good_arg": {"hetu": [(h["attr"], h["value"]) for h in good["hetu"]], "udaharana": good["udaharana"], "decision": good["nigamana"]["decision"]}}
try:
    out["loop"]["chain_ok"] = al.verify_chain() if hasattr(al, "verify_chain") else None
except Exception as e:
    out["loop"]["chain_ok"] = f"err {e}"
# unextractable
vu = Nyaya().verify("aml", case, "The customer looks fine to me, I would close it.", adapter="narrative")
out["unextractable"] = {"verdict": vu.verdict, "findings": [f.to_dict() for f in vu.trace.findings]}
# hostile inputs
h = {}
try:
    Nyaya().verify_argument("aml", __import__("nyaya_verify.core.model", fromlist=["Case"]).Case.model_validate(case), __import__("nyaya_verify.core.model", fromlist=["Argument"]).Argument.model_validate({**good, "case_id": "OTHER"}))
except Exception as e: h["cross_case_argument"] = f"{type(e).__name__}: {e}"
out["hostile"] = h
json.dump(out, open(sys.argv[1], "w"), indent=1, default=str)
print(json.dumps(out["loop"]["bad"], default=str)[:1500]); print(json.dumps(out["loop"]["good"], default=str)[:1200]); print(out["unextractable"], h)
