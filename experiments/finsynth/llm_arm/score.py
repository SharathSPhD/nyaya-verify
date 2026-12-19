"""Score the two LLM arms (outputs from `claude -p`, batched) through the bridge + verifier.

    python score.py TWIN_DIR llm_items.json plain.json regtech.json out.md
"""
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import bridge as B  # noqa: E402
from nyaya_verify.core.verifier import Verifier, VerifierConfig  # noqa: E402

root, items, outs, md = Path(sys.argv[1]), json.load(open(sys.argv[2])), sys.argv[3:5], sys.argv[5]
gold = items["gold"]
led = B.AmlLedger(root)
ver = Verifier(B.aml_pack_for(led), VerifierConfig())
rows, L = {}, ["# LLM agent arm on the ABM twin (24 schemes: 12 laundering + 12 decoys)", "",
               "Agent: Claude via batched `claude -p`; plain arm sees the case facts, regtech arm also sees "
               "RT-* evidence. Verifier: Nyaya with per-typology rules, ledger facts as evidence.", "",
               "| arm | decision acc | typology acc (laundering) | wrong decisions | wrong flagged | "
               "right decisions | right but flagged | verdicts |", "|---|---|---|---|---|---|---|---|"]
for name, path in zip(("plain", "regtech"), outs):
    res, tok, tn, det = [], 0, 0, []
    for o in json.load(open(path)):
        sid = o["id"]
        s = led.schemes[sid]
        f = led.facts(sid)
        sar = o["disposition"] == "file_sar"
        g = s["kind"] == "laundering"
        claims = {k: o[k] for k in ("typology", "txn_count", "total_amount", "window_start", "window_end")}
        claims.update(beneficiary_account=f["beneficiary_account"], subject_account=f["subject_account"])
        rec = {"output_id": f"{name}-{sid}", "scheme_id": sid,
               "agent_output": {"claims": claims, "disposition": o["disposition"], "narrative": ""},
               "case_record": {"decision_time": datetime(2026, 7, 1).isoformat(), "kyc_as_of": "2026-01-01",
                               "bundle_complete": True, "txn_ids_in_bundle": s["txn_ids"],
                               "searches": [{"performed": True, "type": "adverse_media"}]}}
        case = B.aml_case(rec, led)
        tr = ver.verify(case, B.aml_argument(rec, case))
        res.append((sar == g, tr.verdict))
        if g:
            tn += 1
            tok += o["typology"] == f["typology"]
        det.append((sid, gold[sid], o["typology"], o["disposition"], tr.verdict))
    wrong = [v for ok, v in res if not ok]
    right = [v for ok, v in res if ok]
    L.append(f"| {name} | {len(right)}/{len(res)} | {tok}/{tn} | {len(wrong)} | "
             f"{sum(v != 'accept' for v in wrong)} | {len(right)} | {sum(v != 'accept' for v in right)} | "
             f"{dict(Counter(v for _, v in res))} |")
    rows[name] = det
L += ["", "Per-scheme (gold typology, agent typology, disposition, verdict):", ""]
for name, det in rows.items():
    L += [f"**{name}**", "", "| scheme | gold | agent typ | disp | verdict |", "|---|---|---|---|---|"]
    L += [f"| {a} | {b} | {c} | {d} | {e} |" for a, b, c, d, e in det]
    L.append("")
Path(md).write_text("\n".join(L))
print("\n".join(L[:12]))
