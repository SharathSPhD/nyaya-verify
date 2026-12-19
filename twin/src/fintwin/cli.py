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
    s = sub.add_parser("serve", help="run the REST API and map frontend")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8800)
    s.add_argument("--home", default=None)
    sub.add_parser("refresh", help="re-pull World Bank and OFAC snapshots (open-data enrichment)")
    a = ap.parse_args(argv)
    if a.cmd == "generate":
        from .release import build, config_for, write_release
        w = build(config_for(a.size, a.seed))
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
