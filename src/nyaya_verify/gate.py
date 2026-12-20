"""Action gating: a side-effecting tool refuses to run without an accepted verification.

The verifier cannot stop an agent that never calls it (live runs: bypass on 1/3 cases in each of Hermes and
CrewAI). So the *action* is gated, not the agent: on `accept` the gate issues a signed, single-use ticket that
binds the case, the decision and the digests of the exact case and argument that were verified. The action tool
(file the SAR, release the payment, close the alert) calls `authorize` / is wrapped with `guard`, which refuses
without a valid ticket for that exact case and decision. The ticket is an HMAC over its payload with a secret held
by the verifier host and the action host, never by the agent.

Hardening (review of the public repo, issue 24):
* Single use holds across hosts only if they share a used-ticket store: pass `store=SqliteUsedStore(path)` (shared
  file or volume) or any object with `claim`/`seen`; the default store is per process and is only safe for one
  action host. A ticket can also be bound to one action host with `audience=`, so another host refuses it.
* The ticket can bind the action's parameters (payee, amount, SAR content hash): `issue(..., params={...})`.
  `guard` hashes the arguments the action is actually called with and refuses a mismatch, and refuses a ticket
  without a parameter digest when the action is called with parameters.
* Without `NYAYA_GATE_SECRET` (or `secret=`) a random per-process key is used and a warning is raised: tickets
  then fail on every other host and after a restart.
* Used-ticket records are dropped once the ticket has expired.
"""
from __future__ import annotations

import base64
import functools
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
import warnings

from .audit import digest


class ActionRefused(PermissionError):
    """The action was blocked: no valid accepted verification covers it."""


class MemoryUsedStore:
    """Per-process used-ticket set. Prunes expired tickets on every claim."""

    def __init__(self):
        self._exp: dict[str, float] = {}
        self._lock = threading.Lock()

    def _prune(self, now: float) -> None:
        for j in [j for j, e in self._exp.items() if e < now]:
            del self._exp[j]

    def seen(self, jti: str) -> bool:
        return jti in self._exp

    def claim(self, jti: str, exp: float, now: float) -> bool:
        """True if newly claimed; False if the ticket was already used."""
        with self._lock:
            self._prune(now)
            if jti in self._exp:
                return False
            self._exp[jti] = exp
            return True

    def __len__(self) -> int:
        return len(self._exp)


class SqliteUsedStore:
    """Used-ticket store shared by every action host that opens the same database file (single-use across hosts).
    The claim is one atomic INSERT, so two hosts racing for one ticket cannot both win."""

    def __init__(self, path: str):
        self._path = path
        with self._conn() as c:
            c.execute("CREATE TABLE IF NOT EXISTS used (jti TEXT PRIMARY KEY, exp REAL NOT NULL)")

    def _conn(self):
        return sqlite3.connect(self._path, timeout=10, isolation_level=None)

    def seen(self, jti: str) -> bool:
        with self._conn() as c:
            return c.execute("SELECT 1 FROM used WHERE jti=?", (jti,)).fetchone() is not None

    def claim(self, jti: str, exp: float, now: float) -> bool:
        c = self._conn()
        try:
            c.execute("DELETE FROM used WHERE exp < ?", (now,))
            return c.execute("INSERT OR IGNORE INTO used (jti, exp) VALUES (?, ?)", (jti, exp)).rowcount == 1
        finally:
            c.close()

    def __len__(self) -> int:
        with self._conn() as c:
            return c.execute("SELECT COUNT(*) FROM used").fetchone()[0]


class ActionGate:
    def __init__(self, secret: bytes | str | None = None, ttl_s: float = 900.0, clock=time.time,
                 store=None, audience: str | None = None):
        s = secret if secret is not None else os.environ.get("NYAYA_GATE_SECRET")
        if not s:
            warnings.warn("ActionGate has no secret (set NYAYA_GATE_SECRET or pass secret=): a random per-process "
                          "key is used, so tickets are rejected by every other host and after a restart",
                          RuntimeWarning, stacklevel=2)
        self._key = (s.encode() if isinstance(s, str) else s) or secrets.token_bytes(32)
        self.ttl_s = ttl_s
        self._clock = clock
        self.audience = audience
        self._store = store if store is not None else MemoryUsedStore()

    # ----- issuing (verifier host) -----------------------------------------------------------
    def _sign(self, body: str) -> str:
        return hmac.new(self._key, body.encode(), hashlib.sha256).hexdigest()

    def issue(self, verification, case, params: dict | None = None, audience: str | None = None) -> str | None:
        """A ticket for an accepted verification, else None. `params` binds the action's parameters;
        `audience` binds the ticket to one action host (defaults to this gate's audience)."""
        if not verification.accepted:
            return None
        a = verification.argument
        payload = {"case_id": case.id, "domain": verification.trace.domain,
                   "decision": a.nigamana.decision, "case_digest": digest(case.model_dump(mode="json")),
                   "argument_digest": digest(a.model_dump(mode="json")), "exp": self._clock() + self.ttl_s,
                   "jti": secrets.token_hex(8)}
        if params is not None:
            payload["params_digest"] = digest(params)
        aud = audience if audience is not None else self.audience
        if aud:
            payload["aud"] = aud
        body = base64.urlsafe_b64encode(json.dumps(payload, sort_keys=True).encode()).decode()
        return f"{body}.{self._sign(body)}"

    # ----- checking (action host) ------------------------------------------------------------
    def authorize(self, ticket: str | None, case_id: str, decision: str, consume: bool = True,
                  params: dict | None = None, require_params: bool = False) -> dict:
        """`params`: the parameters the action is about to run with. If the ticket carries a parameter digest they
        must match; with `require_params` a ticket without a digest is refused too."""
        if not ticket:
            raise ActionRefused(f"no verification ticket: case {case_id} must be accepted by verify_decision first")
        try:
            body, sig = ticket.rsplit(".", 1)
            if not hmac.compare_digest(sig, self._sign(body)):
                raise ValueError("bad signature")
            p = json.loads(base64.urlsafe_b64decode(body.encode()))
        except Exception as e:
            raise ActionRefused(f"invalid verification ticket: {e}") from e
        now = self._clock()
        if p["exp"] < now:
            raise ActionRefused("verification ticket expired; verify again")
        if p.get("aud") and p["aud"] != self.audience:
            raise ActionRefused(f"ticket was issued for action host {p['aud']!r}, not {self.audience!r}")
        if p["case_id"] != case_id or p["decision"] != decision:
            raise ActionRefused(f"ticket covers {p['case_id']}/{p['decision']}, not {case_id}/{decision}")
        if "params_digest" in p:
            if params is None or digest(params) != p["params_digest"]:
                raise ActionRefused("ticket binds different action parameters (payee, amount, content) than the call")
        elif require_params:
            raise ActionRefused("ticket does not bind the action's parameters; re-issue it with params")
        if consume:
            if not self._store.claim(p["jti"], p["exp"], now):
                raise ActionRefused("verification ticket already used")
        elif self._store.seen(p["jti"]):
            raise ActionRefused("verification ticket already used")
        return p

    def guard(self, fn):
        """Wrap `fn(case_id, decision, *args, ticket=..., **kw)`. Refuses without a matching ticket, and the ticket
        must bind exactly the arguments the call passes (when it passes any)."""
        @functools.wraps(fn)
        def wrapped(case_id: str, decision: str, *args, ticket: str | None = None, **kw):
            params = {"args": list(args), "kwargs": kw}
            self.authorize(ticket, case_id, decision, params=params, require_params=bool(args or kw))
            return fn(case_id, decision, *args, **kw)
        return wrapped
