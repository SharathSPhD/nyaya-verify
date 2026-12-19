"""Build a static, self-contained demo of the frontend (data snapshot embedded, no server needed).

    python scripts/build_demo.py --size small --seed 7 --out demo.html
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from fintwin import views
from fintwin.release import build, config_for, write_release

ROOT = Path(__file__).resolve().parents[1]
SHIM = """
const DATA=__DATA__;
async function api(p,opt={}){const u=new URL(p,"http://x"),q=u.searchParams,path=u.pathname;
 if(path==="/v1/runs")return {run_id:DATA.world.run_id};
 if(path==="/v1/world")return DATA.world;
 if(path==="/v1/jurisdictions")return DATA.jur;
 if(path==="/v1/flows")return q.get("illicit")==="1"?DATA.ill:DATA.flows;
 if(path==="/v1/timeline")return DATA.tl;
 if(path==="/v1/schemes"){let r=DATA.schemes;const t=q.get("typology"),k=q.get("kind");if(t)r=r.filter(s=>s.typology===t);if(k)r=r.filter(s=>s.kind===k);return r}
 if(path.startsWith("/v1/schemes/"))return DATA.graphs[path.split("/").pop()];
 if(path==="/v1/vet")return DATA.vet;
 if(path==="/v1/governance")return {text:DATA.gov};
 throw new Error("not in demo: "+path)}
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="small")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default="demo.html")
    a = ap.parse_args()
    w = build(config_for(a.size, a.seed))
    rep = write_release(w, ROOT / ".demo-release", require_gate=False)
    summ = views.summary(w)
    data = {"world": {"run_id": f"demo-{a.size}-{a.seed}", **summ}, "jur": views.jurisdictions(w), "flows": views.flows(w, False, 150),
            "ill": views.flows(w, True, 120), "tl": views.timeline(w), "schemes": views.schemes(w, limit=400),
            "graphs": {s["scheme_id"]: views.scheme_graph(w, s["scheme_id"]) for s in w.led.schemes},
            "vet": {k: rep.get(k) for k in ("accepted", "integrity", "oracle_agreement", "synthetic_identifier_scan", "calibration",
                                            "rule_baseline_utility", "rule_baseline_by_evasion", "counts", "open_data", "ecosystem")},
            "gov": (ROOT / "docs" / "GOVERNANCE.md").read_text()}
    html = (ROOT / "src" / "fintwin" / "frontend" / "index.html").read_text()
    start = html.index("async function api(")
    end = html.index("const fmt=")
    html = html[:start] + SHIM.replace("__DATA__", json.dumps(data, default=str, separators=(",", ":"))) + html[end:]
    html = html.replace('<button class="primary" id="gen">Generate world</button>',
                        '<button class="primary" id="gen" disabled title="Static snapshot. Run `fintwin serve` for live generation.">Static demo snapshot</button>')
    html = html.replace('<input id="key" type="password" placeholder="API key (if set)" aria-label="API key" style="width:130px">', "")
    html = html.replace("<title>fintwin · financial-world digital twin</title>",
                        '<title>fintwin · financial-world digital twin</title>\n<meta name="claude:search" content="Interactive world map of a simulated financial system: jurisdictions as bubbles, cross-border money flows as arcs, and laundering, fraud and sanctions-evasion schemes that can be played back day by day. Tabs show data-quality vetting and the governance map. Synthetic data from an agent-based model; a financial-crime digital twin dashboard.">')
    Path(a.out).write_text(html)
    print(a.out, len(html) // 1024, "KB")


if __name__ == "__main__":
    main()
