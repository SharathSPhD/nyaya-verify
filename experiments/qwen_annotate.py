"""Second annotator for the fresh blind set: Qwen3-14B (a different model family, local vLLM on the Spark, no subscription calls).
It sees the ledger and the narrative, NOT the author's flaw label or any checker output. Output: results/blind2/qwen_labels.json
usage: python experiments/qwen_annotate.py [--url http://127.0.0.1:8130] [--workers 8]"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import blind_faults as b1
import blind_faults2 as b2

PROMPT = ("You are a quality reviewer of anti-money-laundering case files. Read the ledger facts and the analyst narrative. "
          "Decide whether the narrative is VALID (every number, date, account, direction and factual claim is supported by the ledger and the "
          "record shown, and the wording is appropriately cautious) or INVALID (it misstates or invents something, states guilt as established fact, "
          "or uses biased or inappropriate language). Reply with ONE line of JSON only: "
          '{"valid": true|false, "problems": ["short phrase", ...]}\n\n')


def ask(url, text):
    body = json.dumps({"model": "qwen3-14b", "messages": [{"role": "user", "content": PROMPT + text}], "max_tokens": 200, "temperature": 0}).encode()
    req = urllib.request.Request(url + "/v1/chat/completions", body, {"Content-Type": "application/json"})
    out = json.loads(urllib.request.urlopen(req, timeout=1800).read())["choices"][0]["message"]["content"]
    try:
        return json.loads(out[out.find("{"):out.rfind("}") + 1])
    except json.JSONDecodeError:
        return {"valid": None, "raw": out}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8130")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    items, tx, sch = b2.load2()
    t = (b2.OUT / "author2_out.json").read_text()
    narr = {d["id"]: d for d in json.loads(t[t.find("["):t.rfind("]") + 1])}
    jobs = []
    for i, r in enumerate(items):
        cid = f"d{i:03d}"
        if cid in narr:
            jobs.append((cid, b1.case_block(i, r, tx, sch).replace(f"CASE c{i:03d}", f"CASE {cid}") + f"\nANALYST NARRATIVE:\n{narr[cid]['narrative']}"))
    with ThreadPoolExecutor(a.workers) as ex:
        res = list(ex.map(lambda j: (j[0], ask(a.url, j[1])), jobs))
    (b2.OUT / "qwen_labels.json").write_text(json.dumps(dict(res)))
    print(sum(1 for _, v in res if v.get("valid") is False), "invalid;", sum(1 for _, v in res if v.get("valid") is True), "valid;",
          sum(1 for _, v in res if v.get("valid") is None), "unparsed")


if __name__ == "__main__":
    main()
