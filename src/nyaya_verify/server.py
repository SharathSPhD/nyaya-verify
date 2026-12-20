"""Production-shaped REST service (stdlib only, so the image stays tiny).

  GET  /healthz  /readyz  /metrics (Prometheus)          GET /v1/domains  /v1/schema[/{name}]
  POST /v1/verify/{domain}        {"case":…, "output":{kind,payload,meta}|<raw>, "adapter":…}
  POST /v1/verify/{domain}/batch  {"items":[{case, output, adapter?}, …]}
  POST /v1/regtech/{screen|aml|fraud}  software+ML tier outputs as evidence (see regtech/api.py)
  GET  /v1/models  /v1/models/{id@version}[/card]   versioned ML model registry (cards; see bench/registry.py)
  GET  /v1/audit/verify           chain integrity of the audit log
  GET  /v1/audit/{case_id}?format=md|json   decision record for one case
Auth: set NYAYA_API_KEY (or api_key=) and send `Authorization: Bearer <key>` / `X-API-Key`.
Limits: request body capped (default 2 MB). Errors are JSON {error, request_id}. The legacy
/verify/{domain} and /domains routes of `platform.service.make_server` still work there.
"""
from __future__ import annotations

import hmac
import json
import os
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .audit import render_markdown
from .schema import schemas
from .sdk import Nyaya


def make_app(nyaya: Nyaya, host: str = "127.0.0.1", port: int = 8787, api_key: str | None = None,
             max_body: int = 2_000_000) -> ThreadingHTTPServer:
    api_key = api_key if api_key is not None else os.environ.get("NYAYA_API_KEY")

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _send(self, code: int, body, ctype="application/json", rid=None):
            data = (body if isinstance(body, str) else json.dumps(body, default=str)).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            if rid:
                self.send_header("X-Request-Id", rid)
            self.end_headers()
            self.wfile.write(data)

        def _authed(self) -> bool:
            if not api_key:
                return True
            tok = self.headers.get("X-API-Key") or (self.headers.get("Authorization") or "")[7:]
            return hmac.compare_digest(tok.encode(), api_key.encode())

        def _guard(self):
            rid = self.headers.get("X-Request-Id") or uuid.uuid4().hex[:12]
            if not self._authed():
                nyaya.metrics.error("auth")
                self._send(401, {"error": "unauthorized", "request_id": rid}, rid=rid)
                return None
            return rid

        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/healthz":
                return self._send(200, {"status": "ok"})
            if u.path == "/v1/openapi.json":
                from .openapi import openapi_spec
                return self._send(200, openapi_spec(nyaya))
            if u.path == "/readyz":
                return self._send(200 if nyaya.domains() else 503, {"domains": nyaya.domains()})
            rid = self._guard()
            if rid is None:
                return
            if u.path in ("/v1/models",) or u.path.startswith("/v1/models/"):
                try:
                    from .bench.registry import card_markdown, load_cards
                except ModuleNotFoundError:   # public core ships without the model registry
                    return self._send(404, {"error": "model registry not installed", "request_id": rid}, rid=rid)
                cards = load_cards()
                if u.path == "/v1/models":
                    return self._send(200, {"models": [{k: c[k] for k in ("id", "version", "layer", "algorithm")} for c in cards.values()]})
                key = u.path[len("/v1/models/"):].removesuffix("/card")
                if key not in cards:
                    return self._send(404, {"error": f"unknown model {key!r}; GET /v1/models lists id@version"})
                if u.path.endswith("/card"):
                    return self._send(200, card_markdown(cards[key]), "text/markdown")
                return self._send(200, cards[key])
            parts = u.path.strip("/").split("/")
            if u.path == "/metrics":
                return self._send(200, nyaya.metrics.render(), "text/plain; version=0.0.4", rid)
            if parts[:2] == ["v1", "plugins"]:
                from .plugins import PLUGIN_API
                rep = nyaya.plugin_report.to_dict() if nyaya.plugin_report else {
                    "plugin_api": PLUGIN_API, "loaded": [], "errors": []}
                return self._send(200, rep, rid=rid)
            if parts[:2] == ["v1", "domains"]:
                return self._send(200, {"domains": nyaya.domains()}, rid=rid)
            if parts[:2] == ["v1", "schema"]:
                s = schemas()
                if len(parts) == 2:
                    return self._send(200, {"names": sorted(s)}, rid=rid)
                if parts[2] in s:
                    return self._send(200, s[parts[2]], rid=rid)
            if parts[:2] == ["v1", "audit"] and nyaya.audit_log is not None:
                if parts[2:] == ["verify"]:
                    r = nyaya.audit_log.verify_chain()
                    return self._send(200, {"ok": r.ok, "records": r.records, "error": r.error,
                                            "broken_at": r.broken_at}, rid=rid)
                if len(parts) == 3:
                    recs = [r for r in nyaya.audit_log.read() if r["case_id"] == parts[2]]
                    if not recs:
                        return self._send(404, {"error": "no record", "request_id": rid}, rid=rid)
                    if parse_qs(u.query).get("format", ["json"])[0] == "md":
                        return self._send(200, "\n---\n".join(render_markdown(r) for r in recs),
                                          "text/markdown", rid)
                    return self._send(200, recs, rid=rid)
            self._send(404, {"error": "not found", "request_id": rid}, rid=rid)

        def do_POST(self):
            rid = self._guard()
            if rid is None:
                return
            parts = urlparse(self.path).path.strip("/").split("/")
            if parts[:2] == ["v1", "regtech"] and len(parts) == 3:
                try:
                    from .regtech.api import OPS, run
                    if parts[2] not in OPS:
                        return self._send(404, {"error": f"use one of {list(OPS)}", "request_id": rid}, rid=rid)
                    n = int(self.headers.get("Content-Length") or 0)
                    if n > max_body:
                        return self._send(413, {"error": "body too large", "request_id": rid}, rid=rid)
                    out = run(parts[2], json.loads(self.rfile.read(n)))
                    out["request_id"] = rid
                    return self._send(200, out, rid=rid)
                except Exception as e:  # noqa: BLE001 - report to client
                    nyaya.metrics.error("bad_request")
                    return self._send(400, {"error": f"{type(e).__name__}: {e}", "request_id": rid}, rid=rid)
            if parts[:2] != ["v1", "verify"] or len(parts) < 3 or parts[2] not in nyaya.domains():
                return self._send(404, {"error": "use POST /v1/verify/{domain}", "request_id": rid},
                                  rid=rid)
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > max_body:
                    nyaya.metrics.error("too_large")
                    return self._send(413, {"error": "body too large", "request_id": rid}, rid=rid)
                body = json.loads(self.rfile.read(n))
                dom = parts[2]
                if parts[3:] == ["batch"]:
                    res = []
                    for it in body["items"]:
                        try:
                            res.append(nyaya.verify(dom, it["case"], it["output"],
                                                    it.get("adapter") or body.get("adapter")).to_dict())
                        except Exception as e:  # noqa: BLE001 - per-item isolation
                            nyaya.metrics.error("item")
                            res.append({"error": f"{type(e).__name__}: {e}"})
                    return self._send(200, {"results": res, "request_id": rid}, rid=rid)
                v = nyaya.verify(dom, body["case"], body["output"], body.get("adapter"))
                d = v.to_dict()
                d["feedback"] = v.feedback() if v.repairable else ""
                d["request_id"] = rid
                self._send(200, d, rid=rid)
            except Exception as e:  # noqa: BLE001 - report to client
                nyaya.metrics.error("bad_request")
                self._send(400, {"error": f"{type(e).__name__}: {e}", "request_id": rid}, rid=rid)

    return ThreadingHTTPServer((host, port), H)
