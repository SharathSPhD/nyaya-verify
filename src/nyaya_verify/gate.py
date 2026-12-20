"""Action gating: a side-effecting tool refuses to run without an accepted verification.

The verifier cannot stop an agent that never calls it (live runs: bypass on 1/3 cases in each of Hermes and
CrewAI). So the *action* is gated, not the agent: on `accept` the gate issues a signed, single-use ticket that
binds the case, the decision and the digests of the exact case and argument that were verified. The action tool
(file the SAR, release the payment, close the alert) calls `authorize` / is wrapped with `guard`, which refuses
without a valid ticket for that exact case and decision. The ticket is an HMAC over its payload with a secret held
by the verifier host and the action host, never by the agent.
"""
from __future__ import annotations

import base64
import functools
import hashlib
import hmac
import json
import os
import secrets
import time

from .audit import digest


class ActionRefused(PermissionError):
    """The action was blocked: no valid accepted verification covers it."""


class ActionGate:
    def __init__(self, secret: bytes | str | None = None, ttl_s: float = 900.0, clock=time.time):
        s = secret if secret is not None else os.environ.get("NYAYA_GATE_SECRET")
        self._key = (s.encode() if isinstance(s, str) else s) or secrets.token_bytes(32)
        self.ttl_s = ttl_s
        self._clock = clock
        self._used: set[str] = set()

    # ----- issuing (verifier host) -----------------------------------------------------------
    def _sign(self, body: str) -> str:
        return hmac.new(self._key, body.encode(), hashlib.sha256).hexdigest()

    def issue(self, verification, case) -> str | None:
        """A ticket for an accepted verification, else None."""
        if not verification.accepted:
            return None
        a = verification.argument
        payload = {"case_id": case.id, "domain": verification.trace.domain,
                   "decision": a.nigamana.decision, "case_digest": digest(case.model_dump(mode="json")),
                   "argument_digest": digest(a.model_dump(mode="json")), "exp": self._clock() + self.ttl_s,
                   "jti": secrets.token_hex(8)}
        body = base64.urlsafe_b64encode(json.dumps(payload, sort_keys=True).encode()).decode()
        return f"{body}.{self._sign(body)}"

    # ----- checking (action host) ------------------------------------------------------------
    def authorize(self, ticket: str | None, case_id: str, decision: str, consume: bool = True) -> dict:
        if not ticket:
            raise ActionRefused(f"no verification ticket: case {case_id} must be accepted by verify_decision first")
        try:
            body, sig = ticket.rsplit(".", 1)
            if not hmac.compare_digest(sig, self._sign(body)):
                raise ValueError("bad signature")
            p = json.loads(base64.urlsafe_b64decode(body.encode()))
        except Exception as e:
            raise ActionRefused(f"invalid verification ticket: {e}") from e
        if p["exp"] < self._clock():
            raise ActionRefused("verification ticket expired; verify again")
        if p["jti"] in self._used:
            raise ActionRefused("verification ticket already used")
        if p["case_id"] != case_id or p["decision"] != decision:
            raise ActionRefused(f"ticket covers {p['case_id']}/{p['decision']}, not {case_id}/{decision}")
        if consume:
            self._used.add(p["jti"])
        return p

    def guard(self, fn):
        """Wrap `fn(case_id, decision, *args, ticket=..., **kw)`; refuses without a matching ticket."""
        @functools.wraps(fn)
        def wrapped(case_id: str, decision: str, *args, ticket: str | None = None, **kw):
            self.authorize(ticket, case_id, decision)
            return fn(case_id, decision, *args, **kw)
        return wrapped
