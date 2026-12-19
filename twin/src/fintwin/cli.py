from __future__ import annotations

import argparse
import json
from pathlib import Path


def main(argv=None):
    ap = argparse.ArgumentParser("fintwin", description="Agent-based digital twin of the financial world")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="simulate and write a finsynth-schema release")
    g.add_argument("--size", default="small", choices=["tiny", "small", "medium", "large"])
    g.add_argument("--seed", type=int, default=7)
    g.add_argument("--out", required=True)
    g.add_argument("--allow-failed-gate", action="store_true")
    g.add_argument("--variants", action="store_true", help="add held-out graph variants (split-hop cycles, long-dwell pass-through)")
    g.add_argument("--adaptive", action="store_true", help="criminals learn their evasion style from the regtech AML monitor's alerts (epoch loop)")
    g.add_argument("--monitor", choices=["regtech", "live"], default=None, help="with --adaptive: the monitor criminals adapt to (rules, or the live bank pipeline with agent + Nyaya)")
    g.add_argument("--per-bank", action="store_true", help="with --adaptive: each bank monitors only its own customers' transactions")
    g.add_argument("--laundering-per-1000", type=float, default=None)
    g.add_argument("--decoys-per-laundering", type=float, default=None)
    s = sub.add_parser("serve", help="run the REST API and map frontend")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8800)
    s.add_argument("--home", default=None)
    sub.add_parser("refresh", help="re-pull World Bank and OFAC snapshots (open-data enrichment)")
    a = ap.parse_args(argv)
    if a.cmd == "generate":
        from .release import build, config_for, write_release
        over = {k: v for k, v in (("variants", a.variants or None), ("adaptive", a.adaptive or None), ("monitor", a.monitor), ("per_bank", a.per_bank or None), ("laundering_per_1000", a.laundering_per_1000),
                                  ("decoys_per_laundering", a.decoys_per_laundering)) if v is not None}
        w = build(config_for(a.size, a.seed, **over))
        rep = write_release(w, Path(a.out), require_gate=not a.allow_failed_gate)
        print(json.dumps({"accepted": rep["accepted"], "counts": rep["counts"],
                          "calibration": f'{rep["calibration"]["passed"]}/{rep["calibration"]["total"]}'}, indent=1))
    elif a.cmd == "serve":
        from .api import serve
        srv, _ = serve(a.host, a.port, a.home)
        print(f"fintwin on http://{a.host}:{a.port}/")
        srv.serve_forever()
    else:
        from .sources import refresh
        print(refresh())


if __name__ == "__main__":
    main()
