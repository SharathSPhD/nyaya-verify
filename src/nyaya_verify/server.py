"""Production-shaped REST service (stdlib only, so the image stays tiny).

  GET  /healthz  /readyz  /metrics (Prometheus)          GET /v1/domains  /v1/schema[/{name}]
  POST /v1/verify/{domain}        {"case":…, "output":{kind,payload,meta}|<raw>, "adapter":…}
  POST /v1/verify/{domain}/batch  {"items":[{case, output, adapter?}, …]}
  GET  /v1/audit/verify           chain integrity of the audit log (and its head hash)
  GET  /v1/audit/{case_id}?format=md|json   decision record for one case

Auth: either NYAYA_API_AUTH (roles from signed tokens: read, submit, administer; docs/SERVER_ACCESS.md) sent as
`Authorization: Bearer <token>`, or one shared NYAYA_API_KEY (`Authorization: Bearer <key>` / `X-API-Key`), which may
read and submit. A non-loopback address needs role tokens AND a TLS proxy in front, or an explicit override.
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
import signal
import socket
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from pydantic import ValidationError

from .adapters.base import caller_adapter_name
from .api_auth import ApiAuthenticator, Caller
from .approvers import AuthenticationFailed
from .audit import AuditCorrupt, render_markdown
from .gate import ApprovalPolicy, written_text_needs_person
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


def serve(srv: ThreadingHTTPServer, workers: int = 1) -> None:
    """Serve until SIGTERM or Ctrl-C, letting requests in progress finish (bounded by the socket timeout).

    One Python process runs one request's verification at a time (the GIL). `workers > 1` forks that many processes
    on the same listening socket (POSIX only); a worker that dies is replaced. The audit log is locked across
    processes. Metrics are per process, so build the app with `allow_activation=False`: a pack activated in one
    worker would not reach the others."""
    srv.daemon_threads = False                  # server_close() then waits for request threads

    def stop(*_):
        threading.Thread(target=srv.shutdown, daemon=True).start()

    if workers <= 1:
        signal.signal(signal.SIGTERM, stop)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            srv.server_close()
        return
    if not hasattr(os, "fork"):
        raise SystemExit("--workers needs a POSIX system")
    srv.socket.setblocking(False)               # all workers wake for one connection; the losers must not block
    pids: set[int] = set()
    stopping = False

    def spawn():
        pid = os.fork()
        if pid == 0:
            signal.signal(signal.SIGTERM, stop)
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            try:
                srv.serve_forever()
                srv.server_close()
            finally:
                os._exit(0)
        pids.add(pid)

    def stop_all(*_):
        nonlocal stopping
        stopping = True
        for pid in pids:
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass

    signal.signal(signal.SIGTERM, stop_all)
    signal.signal(signal.SIGINT, stop_all)
    for _ in range(workers):
        spawn()
    while pids:
        pid, status = os.wait()
        pids.discard(pid)
        if not stopping:
            log.error("worker %d exited with status %d; replacing it", pid, status)
            time.sleep(0.5)                     # do not spin if workers die at once
            spawn()
    srv.server_close()


class InsecureBind(ValueError):
    """Refusal to serve an unauthenticated API to the network."""


def is_loopback(host: str) -> bool:
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_public(host: str, roles: bool, behind_tls: bool | None = None, insecure: bool | None = None) -> None:
    """The REST API on a non-loopback address needs role-based access and TLS in front of it. `behind_tls`
    (`--behind-tls-proxy`, NYAYA_BEHIND_TLS_PROXY=1) is the operator's statement that a proxy terminates TLS and that
    this port is not reachable around it; the server cannot check that. `insecure` (`--insecure-public`,
    NYAYA_INSECURE_PUBLIC=1) is the override."""
    if behind_tls is None:
        behind_tls = os.environ.get("NYAYA_BEHIND_TLS_PROXY") == "1"
    if insecure is None:
        insecure = os.environ.get("NYAYA_INSECURE_PUBLIC") == "1"
    if is_loopback(host) or insecure or (roles and behind_tls):
        return
    missing = [what for ok, what in ((roles, "role-based access (NYAYA_API_AUTH)"),
                                     (behind_tls, "a TLS proxy (NYAYA_BEHIND_TLS_PROXY=1)")) if not ok]
    raise InsecureBind(f"refusing to listen on {host!r} without {' and '.join(missing)}: see docs/SERVER_ACCESS.md, bind "
                       "127.0.0.1, or pass --insecure-public (NYAYA_INSECURE_PUBLIC=1) to accept the risk")


def check_bind(host: str, api_key: str | None, insecure_no_auth: bool | None = None) -> None:
    """Without an API key only a loopback address may be served, unless the operator says otherwise
    (`--insecure-no-auth` or NYAYA_INSECURE_NO_AUTH=1). Hostnames other than localhost count as network."""
    if insecure_no_auth is None:
        insecure_no_auth = os.environ.get("NYAYA_INSECURE_NO_AUTH") == "1"
    if not (api_key or is_loopback(host) or insecure_no_auth):
        raise InsecureBind(f"refusing to listen on {host!r} without authentication: set NYAYA_API_KEY, bind 127.0.0.1, "
                           "or pass --insecure-no-auth (NYAYA_INSECURE_NO_AUTH=1) if something else protects the port")


def make_app(nyaya: Nyaya, host: str = "127.0.0.1", port: int = 8787, api_key: str | None = None,
             max_body: int = 2_000_000, admin_keys: dict[str, str] | None = None,
             approved_packs: dict | None = None, pack_constraints: dict | None = None,
             max_inflight: int | None = None, socket_timeout: float | None = None,
             allow_activation: bool = True, insecure_no_auth: bool | None = None,
             api_auth: ApiAuthenticator | None = None, behind_tls_proxy: bool | None = None,
             insecure_public: bool | None = None, shadow=None) -> ThreadingHTTPServer:
    api_key = api_key if api_key is not None else os.environ.get("NYAYA_API_KEY")
    api_auth = api_auth or ApiAuthenticator.load()
    if api_auth and api_key:
        raise ValueError("set NYAYA_API_AUTH or NYAYA_API_KEY, not both: a shared key would get round the roles")
    if insecure_no_auth or os.environ.get("NYAYA_INSECURE_NO_AUTH") == "1":
        insecure_public = True                     # the older name of the override
    check_public(host, api_auth is not None, behind_tls_proxy, insecure_public)
    if not is_loopback(host) and (insecure_public or os.environ.get("NYAYA_INSECURE_PUBLIC") == "1"):
        log.warning("INSECURE: listening on %r with the role and TLS requirements waived (NYAYA_INSECURE_PUBLIC or "
                    "NYAYA_INSECURE_NO_AUTH)", host)
    admins = admin_keys_from_env() if admin_keys is None else dict(admin_keys)
    if api_key and any(hmac.compare_digest(k.encode(), api_key.encode()) for k in admins.values()):
        raise ValueError("an admin key must differ from the API key that verification clients hold")
    if any(not k for k in admins.values()):
        raise ValueError("admin keys must not be empty")
    approved = dict(approved_packs or {})
    approvals, region = ApprovalPolicy.load(), os.environ.get("NYAYA_REGION")
    checkpoint_key = None
    if os.environ.get("NYAYA_CHECKPOINT_KEY_FILE"):
        with open(os.environ["NYAYA_CHECKPOINT_KEY_FILE"], encoding="utf-8") as f:
            checkpoint_key = f.read()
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
        disable_nagle_algorithm = True      # headers and body are two writes; Nagle + delayed ACK stalls 40 ms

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

        def _caller(self) -> Caller | None:
            """The subject and roles of the bearer token, when role tokens are configured and it is good."""
            auth = self.headers.get("Authorization") or ""
            if not api_auth or not auth.startswith("Bearer "):
                return None
            try:
                return api_auth.caller(auth[7:])
            except AuthenticationFailed as e:
                log.info("%s", e)
                return None
            except Exception:                   # a token the checks did not foresee is refused, not a dropped request
                log.warning("token check failed", exc_info=True)
                return None

        def _denied(self, role: str) -> tuple[int, str] | None:
            """None if the caller may do this; else the status and message. A shared key may read and submit."""
            if api_auth:
                who = self._caller()
                if who is None:
                    return 401, "unauthorized"
                return None if role in who.roles else (403, f"this needs the {role} role")
            if not api_key:
                return None
            tok = self.headers.get("X-API-Key") or (self.headers.get("Authorization") or "")[7:]
            return None if hmac.compare_digest(tok.encode(), api_key.encode()) else (401, "unauthorized")

        def _admin(self) -> str | None:
            """Name of the administrator: by X-Admin-Key, or a bearer token with the administer role."""
            tok = (self.headers.get("X-Admin-Key") or "").encode()
            who = None
            for name, key in admins.items():
                if hmac.compare_digest(tok, key.encode()):
                    who = name
            if who is None and (caller := self._caller()) and "administer" in caller.roles:
                who = caller.subject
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

        def _guard(self, role: str):
            rid = self._rid()
            if denied := self._denied(role):
                nyaya.metrics.error("auth")
                self._refuse(denied[0], denied[1], rid)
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
            rid = self._guard("read")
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
                if parts[2:] == ["checkpoint"]:        # collectors elsewhere pull and keep these
                    if not checkpoint_key:
                        return self._send(404, {"error": "set NYAYA_CHECKPOINT_KEY_FILE to serve signed checkpoints",
                                                "request_id": rid}, rid=rid)
                    from .checkpoint import make_checkpoint
                    return self._send(200, make_checkpoint(nyaya.audit_log, checkpoint_key), "text/plain", rid)
                if len(parts) == 3:
                    recs = nyaya.audit_log.find(parts[2])
                    if not recs:
                        return self._send(404, {"error": "no record", "request_id": rid}, rid=rid)
                    if parse_qs(u.query).get("format", ["json"])[0] == "explain":     # staff only; no customer route
                        from .explain import staff, unreadable
                        if why := unreadable(nyaya.audit_log):
                            return self._send(409, {"error": why, "request_id": rid}, rid=rid)
                        try:
                            return self._send(200, staff(recs), "text/markdown", rid)
                        except KeyError as e:
                            return self._send(404, {"error": str(e.args[0]), "request_id": rid}, rid=rid)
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
                if denied := self._denied("submit"):
                    nyaya.metrics.error("auth")
                    return self._refuse(denied[0], denied[1], rid)
                handler = self._route(parts)
            if handler is None:
                return self._refuse(404, "use POST /v1/verify/{domain}", rid)
            fed = shadow is not None and handler in (self._observe, self._finished)      # a case turned away is still a case
            body = self._read_body(rid)
            if body is None:
                if fed:
                    shadow.refused("refused_body")
                return
            if not inflight.acquire(blocking=False):
                nyaya.metrics.error("busy")
                if fed:
                    shadow.refused("busy")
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
            if fed and code != 202:
                shadow.refused(f"refused_{code}")
            out.setdefault("request_id", rid)
            self._send(code, out, rid=rid)

        def _route(self, parts):
            if shadow is not None and parts[:2] == ["v1", "shadow"] and parts[2:] in (["observe"], ["decided"], ["finished"]):
                return {"observe": self._observe, "decided": self._decided, "finished": self._finished}[parts[2]]
            if parts[:2] == ["v1", "verify"] and len(parts) >= 3 and parts[2] in nyaya.domains():
                if len(parts) == 3:
                    return lambda body: self._verify(parts[2], body)
                if parts[3:] == ["batch"]:
                    return lambda body: self._batch(parts[2], body)
            return None

        # Shadow pilot feed (docs/SHADOW_PILOT.md): 202 and nothing about the verdict, so no flow can branch on it.
        def _observe(self, body):
            adapter = body.get("adapter")
            shadow.observe(body["case"], body.get("output"),
                           None if adapter is None else caller_adapter_name(adapter), body.get("decision"), body.get("score"))
            return 202, {}

        def _finished(self, body):
            shadow.finished(body["case"])
            return 202, {}

        def _decided(self, body):
            shadow.decided(body["id"], body["decision"], body.get("domain"))
            return 202, {}

        def _verify(self, dom, body):
            v = nyaya.verify(dom, body["case"], body["output"], caller_adapter_name(body.get("adapter")))
            d = v.to_dict()
            d["feedback"] = v.feedback() if v.repairable else ""
            if v.written_unread:
                d["human_approval_required"] = True
            elif v.accepted:      # "accept" is the verifier's verdict, not permission: some decisions still need a person
                d["human_approval_required"] = (approvals.requires(dom, v.argument.nigamana.decision, region)
                                                or written_text_needs_person(dom, v.argument.nigamana.decision, body["case"]))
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
                    v = nyaya.verify(dom, it["case"], it["output"],
                                     caller_adapter_name(it.get("adapter") or body.get("adapter")))
                    d = v.to_dict()
                    if v.written_unread:
                        d["human_approval_required"] = True
                    elif v.accepted:
                        d["human_approval_required"] = (
                            approvals.requires(dom, v.argument.nigamana.decision, region)
                            or written_text_needs_person(dom, v.argument.nigamana.decision, it["case"]))
                    res.append(d)
                except (AuditCorrupt, OSError):
                    raise
                except Exception as e:  # noqa: BLE001 - per-item isolation
                    nyaya.metrics.error("item")
                    res.append({"error": describe(e) if isinstance(e, (ValueError, TypeError, KeyError)) else "internal error"})
            return 200, {"results": res}


    return _Server((host, port), H)
