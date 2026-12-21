"""Production-shaped REST service (stdlib only, so the image stays tiny).

  GET  /healthz  /readyz  /metrics (Prometheus)          GET /v1/domains  /v1/schema[/{name}]
  POST /v1/verify/{domain}        {"case":…, "output":{kind,payload,meta}|<raw>, "adapter":…}
  POST /v1/verify/{domain}/batch  {"items":[{case, output, adapter?}, …]}
  GET  /v1/audit/verify           chain integrity of the audit log (and its head hash)
  GET  /v1/audit/{case_id}?format=md|json   decision record for one case

Auth: set NYAYA_API_KEY (or api_key=) and send `Authorization: Bearer <key>` / `X-API-Key`.
Limits: body capped (default 2 MB) with a strict Content-Length; at most `max_inflight` requests are
processed at once (503 above that); a slow body is cut off after `socket_timeout` seconds. Errors are JSON
{error, request_id}. TLS and rate limiting belong in a reverse proxy in front of this process.
"""
from __future__ import annotations

import hmac
import ipaddress
import json
import logging
import os
import re
import socket
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from pydantic import ValidationError

from .adapters.base import caller_adapter_name
from .audit import AuditCorrupt, render_markdown
from .schema import schemas
from .sdk import Nyaya

log = logging.getLogger("nyaya.server")
_DRAIN_CAP = 8_000_000
_DOMAIN = re.compile(r"[A-Za-z0-9_\-]{1,64}")


class BadRequest(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def describe(e: Exception) -> str:
    """Client-facing text for a bad request. Never echoes submitted values (they may be customer data)."""
    if isinstance(e, ValidationError):
        items = [f"{'.'.join(str(x) for x in d['loc']) or '(root)'}: {d['msg']}" for d in e.errors()[:5]]
        more = f" (+{e.error_count() - 5} more)" if e.error_count() > 5 else ""
        return f"invalid {e.title}: " + "; ".join(items) + more
    if isinstance(e, KeyError):
        k = str(e.args[0]) if e.args else "?"
        return k[:300] if " " in k else f"missing field {k!r}"
    return str(e)[:500]


def admin_keys_from_env() -> dict[str, str]:
    keys = {}
    if os.environ.get("NYAYA_ADMIN_KEY"):
        keys["admin"] = os.environ["NYAYA_ADMIN_KEY"]
    for item in filter(None, os.environ.get("NYAYA_ADMIN_KEYS", "").split(",")):
        name, sep, key = item.strip().partition(":")
        if not (sep and name and key):
            raise ValueError("NYAYA_ADMIN_KEYS must look like 'name:key,name2:key2'")
        keys[name] = key
    return keys


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128        # the default of 5 drops connections under a small burst

    def handle_error(self, request, client_address):
        log.debug("connection error from %s", client_address, exc_info=True)


class InsecureBind(ValueError):
    """Refusal to serve an unauthenticated API to the network."""


def check_bind(host: str, api_key: str | None, insecure_no_auth: bool | None = None) -> None:
    """Without an API key only a loopback address may be served, unless the operator says otherwise
    (`--insecure-no-auth` or NYAYA_INSECURE_NO_AUTH=1). Hostnames other than localhost count as network."""
    if insecure_no_auth is None:
        insecure_no_auth = os.environ.get("NYAYA_INSECURE_NO_AUTH") == "1"
    try:
        loopback = host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = False
    if not (api_key or loopback or insecure_no_auth):
        raise InsecureBind(f"refusing to listen on {host!r} without authentication: set NYAYA_API_KEY, bind 127.0.0.1, "
                           "or pass --insecure-no-auth (NYAYA_INSECURE_NO_AUTH=1) if something else protects the port")


def make_app(nyaya: Nyaya, host: str = "127.0.0.1", port: int = 8787, api_key: str | None = None,
             max_body: int = 2_000_000, admin_keys: dict[str, str] | None = None,
             approved_packs: dict | None = None, pack_constraints: dict | None = None,
             max_inflight: int | None = None, socket_timeout: float | None = None,
             allow_activation: bool = True, insecure_no_auth: bool | None = None) -> ThreadingHTTPServer:
    api_key = api_key if api_key is not None else os.environ.get("NYAYA_API_KEY")
    check_bind(host, api_key, insecure_no_auth)
    admins = admin_keys_from_env() if admin_keys is None else dict(admin_keys)
    if api_key and any(hmac.compare_digest(k.encode(), api_key.encode()) for k in admins.values()):
        raise ValueError("an admin key must differ from the API key that verification clients hold")
    if any(not k for k in admins.values()):
        raise ValueError("admin keys must not be empty")
    approved = dict(approved_packs or {})
    inflight = threading.BoundedSemaphore(max_inflight or int(os.environ.get("NYAYA_MAX_INFLIGHT", "64")))
    wait = socket_timeout or float(os.environ.get("NYAYA_SOCKET_TIMEOUT", "30"))
    audit_fault = None
    if nyaya.audit_log is not None:
        r = nyaya.audit_log.verify_chain()
        if not r.ok:
            audit_fault = f"audit chain broken at record {r.broken_at}: {r.error}"
            log.error("%s; /readyz will report not ready", audit_fault)

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = wait

        def log_message(self, *a):
            pass

        def _send(self, code: int, body, ctype="application/json", rid=None, headers=None):
            data = (body if isinstance(body, str) else json.dumps(body, default=str)).encode()
            try:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                if rid:
                    self.send_header("X-Request-Id", rid)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                if self.close_connection:
                    self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(data)
            except (ConnectionError, TimeoutError):
                self.close_connection = True

        def _refuse(self, code: int, message: str, rid: str, headers=None):
            """Answer before the body was consumed: close, so leftover bytes are never read as a request."""
            self.close_connection = True
            self._send(code, {"error": message, "request_id": rid}, rid=rid, headers=headers)
            try:                                  # drain a little so the client sees the answer, not a reset
                self.wfile.flush()
                self.connection.shutdown(socket.SHUT_WR)
                self.connection.settimeout(1.0)
                left, end = _DRAIN_CAP, time.monotonic() + 2.0
                while left > 0 and time.monotonic() < end:
                    chunk = self.rfile.read1(65536)
                    if not chunk:
                        break
                    left -= len(chunk)
            except OSError:
                pass

        def _rid(self) -> str:
            given = self.headers.get("X-Request-Id", "")
            return given if re.fullmatch(r"[A-Za-z0-9._\-]{1,64}", given) else uuid.uuid4().hex[:12]

        def _authed(self) -> bool:
            if not api_key:
                return True
            tok = self.headers.get("X-API-Key") or (self.headers.get("Authorization") or "")[7:]
            return hmac.compare_digest(tok.encode(), api_key.encode())

        def _admin(self) -> str | None:
            """Name of the administrator whose key was sent in X-Admin-Key, else None."""
            tok = (self.headers.get("X-Admin-Key") or "").encode()
            who = None
            for name, key in admins.items():
                if hmac.compare_digest(tok, key.encode()):
                    who = name
            return who

        def _read_body(self, rid: str) -> dict | None:
            """The JSON object in the body, or None after having answered with the reason."""
            if self.headers.get("Transfer-Encoding"):
                return self._refuse(411, "send a Content-Length; chunked bodies are not accepted", rid)
            lengths = self.headers.get_all("Content-Length") or []
            if not lengths:
                return self._refuse(411, "Content-Length required", rid)
            if len(set(lengths)) != 1 or not re.fullmatch(r"[0-9]{1,12}", lengths[0]):
                return self._refuse(400, "invalid Content-Length", rid)
            n = int(lengths[0])
            if n > max_body:
                nyaya.metrics.error("too_large")
                return self._refuse(413, f"body too large (limit {max_body} bytes)", rid)
            buf, end = bytearray(), time.monotonic() + wait
            try:
                while len(buf) < n:
                    chunk = self.rfile.read1(min(65536, n - len(buf)))
                    if not chunk:
                        return self._refuse(400, "body shorter than Content-Length", rid)
                    buf += chunk
                    if time.monotonic() > end:
                        return self._refuse(408, "timed out reading the body", rid)
            except TimeoutError:
                return self._refuse(408, "timed out reading the body", rid)
            try:
                doc = json.loads(bytes(buf))
            except RecursionError:
                doc, why = None, "JSON nested too deeply"
            except ValueError as e:
                doc, why = None, f"body is not valid JSON ({str(e)[:200]})"
            else:
                why = "body must be a JSON object"
            if not isinstance(doc, dict):
                nyaya.metrics.error("bad_request")
                self._send(400, {"error": why, "request_id": rid}, rid=rid)
                return None
            return doc

        def _guard(self):
            rid = self._rid()
            if not self._authed():
                nyaya.metrics.error("auth")
                self._refuse(401, "unauthorized", rid)
                return None
            return rid

        def do_GET(self):
            if self.headers.get("Content-Length", "0") != "0" or self.headers.get("Transfer-Encoding"):
                self.close_connection = True      # a GET with a body: do not reuse the connection
            try:
                self._get()
            except AuditCorrupt as e:
                rid = self._rid()
                self._send(500, {"error": str(e), "request_id": rid}, rid=rid)
            except Exception:  # noqa: BLE001 - last resort, details go to the log only
                rid = self._rid()
                log.exception("GET failed, request %s", rid)
                self._send(500, {"error": "internal error", "request_id": rid}, rid=rid)

        def _get(self):
            u = urlparse(self.path)
            if u.path == "/healthz":
                return self._send(200, {"status": "ok"})
            if u.path == "/v1/openapi.json":
                from .openapi import openapi_spec
                return self._send(200, openapi_spec(nyaya))
            if u.path == "/readyz":
                ready = bool(nyaya.domains()) and audit_fault is None
                return self._send(200 if ready else 503, {"domains": nyaya.domains(), **({"error": audit_fault} if audit_fault else {})})
            rid = self._guard()
            if rid is None:
                return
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
                                            "broken_at": r.broken_at, "head": r.head}, rid=rid)
                if len(parts) == 3:
                    recs = [r for r in nyaya.audit_log.read() if r.get("case_id") == parts[2]]
                    if not recs:
                        return self._send(404, {"error": "no record", "request_id": rid}, rid=rid)
                    if parse_qs(u.query).get("format", ["json"])[0] == "md":
                        return self._send(200, "\n---\n".join(render_markdown(r) for r in recs),
                                          "text/markdown", rid)
                    return self._send(200, recs, rid=rid)
            self._send(404, {"error": "not found", "request_id": rid}, rid=rid)

        def do_POST(self):
            rid = self._rid()
            parts = urlparse(self.path).path.strip("/").split("/")
            handler, admin = None, None
            if admin is None:
                if not self._authed():
                    nyaya.metrics.error("auth")
                    return self._refuse(401, "unauthorized", rid)
                handler = self._route(parts)
            if handler is None:
                return self._refuse(404, "use POST /v1/verify/{domain}", rid)
            body = self._read_body(rid)
            if body is None:
                return
            if not inflight.acquire(blocking=False):
                nyaya.metrics.error("busy")
                return self._send(503, {"error": "server busy, retry", "request_id": rid}, rid=rid,
                                  headers={"Retry-After": "1"})
            try:
                code, out = handler(body)
            except BadRequest as e:
                nyaya.metrics.error("bad_request")
                code, out = e.status, {"error": str(e)}
            except (AuditCorrupt, OSError):
                nyaya.metrics.error("audit")
                log.exception("audit log unavailable, request %s", rid)
                code, out = 500, {"error": "audit log unavailable; nothing was recorded, do not act on this request"}
            except (ValueError, TypeError, KeyError, RecursionError) as e:
                nyaya.metrics.error("bad_request")
                code, out = 400, {"error": describe(e)}
            except Exception:  # noqa: BLE001 - details go to the log only
                nyaya.metrics.error("internal")
                log.exception("request %s failed", rid)
                code, out = 500, {"error": "internal error"}
            finally:
                inflight.release()
            out.setdefault("request_id", rid)
            self._send(code, out, rid=rid)

        def _route(self, parts):
            if parts[:2] == ["v1", "verify"] and len(parts) >= 3 and parts[2] in nyaya.domains():
                if len(parts) == 3:
                    return lambda body: self._verify(parts[2], body)
                if parts[3:] == ["batch"]:
                    return lambda body: self._batch(parts[2], body)
            return None

        def _verify(self, dom, body):
            v = nyaya.verify(dom, body["case"], body["output"], caller_adapter_name(body.get("adapter")))
            d = v.to_dict()
            d["feedback"] = v.feedback() if v.repairable else ""
            return 200, d

        def _batch(self, dom, body):
            items = body["items"]
            if not isinstance(items, list):
                raise BadRequest("items must be a list")
            res = []
            for it in items:
                try:
                    if not isinstance(it, dict):
                        raise BadRequest("each item must be an object")
                    res.append(nyaya.verify(dom, it["case"], it["output"],
                                            caller_adapter_name(it.get("adapter") or body.get("adapter"))).to_dict())
                except (AuditCorrupt, OSError):
                    raise
                except Exception as e:  # noqa: BLE001 - per-item isolation
                    nyaya.metrics.error("item")
                    res.append({"error": describe(e) if isinstance(e, (ValueError, TypeError, KeyError)) else "internal error"})
            return 200, {"results": res}


    return _Server((host, port), H)
