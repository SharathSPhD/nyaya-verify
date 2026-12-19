"""Run the real verifier on generated AML items and dump compact worked-example data (used by explainer/technical.html)."""
import json, sys, yaml
from pathlib import Path
from nyaya_verify.core.model import Argument, Case
from nyaya_verify.core.pack import DomainPack
from nyaya_verify.core.verifier import Verifier, VerifierConfig

ds, out = sys.argv[1], sys.argv[2]
pack = DomainPack.model_validate(yaml.safe_load(open("configs/packs/aml.yaml")))
v = Verifier(pack, VerifierConfig())
rows = [json.loads(l) for l in open(ds)]
byid = {r["id"]: r for r in rows}
byp = {}
for r in rows:
    if r["kind"] == "control":
        byp[r["pair_id"]] = r
res = {}
def flat(a):
    return {"pratijna": a["pratijna"], "hetu": [(h["attr"], h["value"], h["evidence_refs"]) for h in a["hetu"]],
            "udaharana": [(u["rule_id"], u["version"]) for u in a["udaharana"]], "decision": a["nigamana"]["decision"],
            "rebuttals": a.get("rebuttals", []), "absence_claims": a.get("absence_claims", [])}
for r in rows:
    if r["kind"] != "fault": continue
    h = r["hetvabhasa"]
    if h in res: continue
    case = Case.model_validate(r["case"]); arg = Argument.model_validate(r["argument"])
    t = v.verify(case, arg)
    ctrl = byp.get(r["pair_id"]) or byp.get(r["id"])
    ct = None
    if ctrl:
        ct = v.verify(Case.model_validate(ctrl["case"]), Argument.model_validate(ctrl["argument"]))
    res[h] = {"id": r["id"], "operator": r["operator"], "difficulty": r["difficulty"], "scenario": r.get("scenario"),
              "argument": flat(r["argument"]), "control_argument": flat(ctrl["argument"]) if ctrl else None,
              "control_verdict": ct.verdict if ct else None,
              "findings": [f.to_dict() for f in t.findings], "verdict": t.verdict,
              "detectors_run": t.detectors_run, "config_hash": t.config_hash,
              "evidence": [(e["id"], e["pramana"], e["source"], e["facts"], str(e.get("valid_to"))) for e in r["case"]["evidence"]],
              "searches": r["case"].get("searches", []), "decision_time": r["case"]["decision_time"]}
json.dump(res, open(out, "w"), indent=1, default=str)
for h, d in res.items(): print(h, d["operator"], d["verdict"], [f["subtype"] for f in d["findings"]], "ctrl", d["control_verdict"])
