"""REST API of the twin (stdlib only). The platform consumes it as a dataset connector; the frontend is served at /."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__, drill, views
from .release import ReleaseRejected, build, config_for, write_release

FRONTEND = Path(__file__).parent / "frontend" / "index.html"
GOV = next((p for p in (Path(__file__).resolve().parents[2] / "docs" / "GOVERNANCE.md", Path(__file__).parent / "GOVERNANCE.md") if p.exists()),
           Path("GOVERNANCE.md"))


class Runs:
    def __init__(self, home: Path):
        self.home, self.lock = home, threading.Lock()
        self.runs: dict[str, dict] = {}
        self.order: list[str] = []

    def create(self, size="small", seed=7, **over) -> dict:
        rid = f"run-{size}-{seed}" + ("-" + "-".join(f"{k}{v}" for k, v in sorted(over.items())) if over else "")
        with self.lock:
            if rid in self.runs:
                return self.runs[rid]
        w = build(config_for(size, seed, **over))
        out = self.home / rid / "release"
        t0 = time.time()
        try:
            report = write_release(w, out, require_gate=False)
        except ReleaseRejected as e:  # pragma: no cover
            report = {"accepted": False, "error": str(e)}
        (self.home / rid).mkdir(parents=True, exist_ok=True)
        (self.home / rid / "run.json").write_text(json.dumps({"size": size, "seed": seed, "over": over}))
        rec = {"run_id": rid, "world": w, "report": report, "dir": out, "built_s": round(time.time() - t0, 2), "created": time.time()}
        with self.lock:
            self.runs[rid] = rec
            self.order.append(rid)
            while len(self.order) > 4:                     # keep memory bounded
                self.runs.pop(self.order.pop(0), None)
        return rec

    def restore(self, background: bool = True) -> list[str]:
        """Rebuild runs found under home from their run.json (worlds are deterministic in size, seed and overrides), newest first limited to 4."""
        found = sorted(((p.stat().st_mtime, p) for p in self.home.glob("run-*/run.json")), key=lambda x: x[0])[-4:]
        specs = [json.loads(p.read_text()) for _, p in found]

        def go():
            for sp in specs:
                self.create(sp["size"], sp["seed"], **sp.get("over", {}))
        if background:
            threading.Thread(target=go, daemon=True).start()
        else:
            go()
        return [p.parent.name for _, p in found]

    def get(self, rid: str | None) -> dict | None:
        with self.lock:
            if rid is None:
                rid = self.order[-1] if self.order else None
            return self.runs.get(rid) if rid else None


def _clean(o):
    """Replace NaN/inf (not valid JSON, the browser's JSON.parse rejects them) with null."""
    if isinstance(o, float):
        return o if o == o and o not in (float("inf"), float("-inf")) else None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def make_handler(runs: Runs, api_key: str | None):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet
            pass

        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(_clean(body), default=str, allow_nan=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "X-API-Key, Content-Type")
            self.end_headers()
            self.wfile.write(data)

        def do_OPTIONS(self):
            self._send(204, b"")

        def _authed(self) -> bool:
            return not api_key or self.headers.get("X-API-Key") == api_key

        def _run(self, q):
            rid = q.get("run", [None])[0]
            r = runs.get(rid)
            if r is None and rid is None:
                r = runs.create("small", 7)
            return r

        def do_GET(self):
            u = urlparse(self.path)
            q, p = parse_qs(u.query), u.path.rstrip("/") or "/"
            if p == "/":
                return self._send(200, FRONTEND.read_bytes(), "text/html; charset=utf-8")
            if p == "/healthz":
                return self._send(200, {"status": "ok", "version": __version__, "auth_required": bool(api_key)})
            if not p.startswith("/v1"):
                return self._send(404, {"error": "not found"})
            if not self._authed():
                return self._send(401, {"error": "bad or missing X-API-Key"})
            try:
                return self._route(p, q)
            except Exception as e:  # pragma: no cover
                return self._send(500, {"error": f"{type(e).__name__}: {e}"})

        def _route(self, p, q):
            if p == "/v1/runs":
                return self._send(200, [{"run_id": r, "built_s": runs.runs[r]["built_s"], "accepted": runs.runs[r]["report"].get("accepted")} for r in runs.order])
            r = self._run(q)
            if r is None:
                return self._send(404, {"error": "no such run"})
            w = r["world"]
            if p == "/v1/world":
                return self._send(200, {"run_id": r["run_id"], **views.summary(w)})
            if p == "/v1/jurisdictions":
                return self._send(200, views.jurisdictions(w))
            if p == "/v1/flows":
                return self._send(200, views.flows(w, q.get("illicit", ["0"])[0] == "1", int(q.get("top", ["400"])[0])))
            if p == "/v1/timeline":
                return self._send(200, views.timeline(w))
            if p == "/v1/schemes":
                return self._send(200, views.schemes(w, q.get("typology", [None])[0], q.get("kind", [None])[0], int(q.get("limit", ["200"])[0])))
            m = re.fullmatch(r"/v1/schemes/(S\d+)", p)
            if m:
                g = views.scheme_graph(w, m.group(1))
                return self._send(200 if g else 404, g or {"error": "unknown scheme"})
            m = re.fullmatch(r"/v1/(countries|banks|accounts|transactions|messages)(?:/([^/]+))?(?:/(messages))?", p)
            if m:
                kind, key, sub = m.groups()
                if kind == "accounts" and not key:
                    return self._send(200, drill.accounts(w, q.get("country", [None])[0], q.get("bank", [None])[0], q.get("segment", [None])[0], int(q.get("limit", ["50"])[0])))
                if not key:
                    return self._send(404, {"error": "id required"})
                if kind == "transactions" and sub == "messages":
                    return self._send(200, drill.messages_of(w, key))
                out = {"countries": drill.country, "banks": drill.bank, "accounts": drill.account, "transactions": drill.transaction, "messages": drill.message}[kind](w, key)
                return self._send(200 if out else 404, out or {"error": f"unknown {kind[:-1]}"})
            if p == "/v1/vet":
                return self._send(200, {k: r["report"].get(k) for k in ("accepted", "integrity", "oracle_agreement", "synthetic_identifier_scan",
                                                                         "calibration", "rule_baseline_utility", "rule_baseline_by_evasion", "counts", "open_data", "ecosystem")})
            if p == "/v1/governance":
                return self._send(200, {"document": "docs/GOVERNANCE.md", "text": GOV.read_text() if GOV.exists() else ""})
            if p == "/v1/release/manifest":
                return self._send(200, json.loads((r["dir"] / "MANIFEST.json").read_text()))
            m = re.fullmatch(r"/v1/release/files/(.+)", p)
            if m:
                f = (r["dir"] / m.group(1)).resolve()
                if r["dir"].resolve() not in f.parents or not f.is_file():
                    return self._send(404, {"error": "no such file"})
                return self._send(200, f.read_bytes(), "application/octet-stream")
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            u = urlparse(self.path)
            if u.path.rstrip("/") != "/v1/runs":
                return self._send(404, {"error": "not found"})
            if not self._authed():
                return self._send(401, {"error": "bad or missing X-API-Key"})
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            size = body.get("size", "small")
            if size not in ("tiny", "small", "medium"):          # large runs belong on the batch host, not the request thread
                return self._send(400, {"error": "size must be tiny|small|medium via API; use the CLI for large"})
            over = {k: body[k] for k in ("n_persons", "days", "laundering_per_1000", "fraud_scenarios") if k in body}
            r = runs.create(size, int(body.get("seed", 7)), **over)
            return self._send(201, {"run_id": r["run_id"], "accepted": r["report"].get("accepted"), "built_s": r["built_s"]})

    return H


def serve(host="127.0.0.1", port=8800, home: str | None = None, api_key: str | None = None):
    runs = Runs(Path(home or os.environ.get("FINTWIN_HOME", "fintwin-runs")))
    runs.restore()                                       # worlds survive restarts by deterministic rebuild
    srv = ThreadingHTTPServer((host, port), make_handler(runs, api_key or os.environ.get("FINTWIN_API_KEY")))
    return srv, runs
