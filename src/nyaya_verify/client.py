"""Typed HTTP client for the REST /v1 API (stdlib only). Use from any agent process:

    c = NyayaClient("http://verifier:8787", api_key=os.environ["NYAYA_API_KEY"])
    v = c.verify("aml", case, agent_output, adapter="openai-tools")
    if v.repairable: agent.retry(v.feedback)
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


class NyayaHTTPError(Exception):
    def __init__(self, status: int, body: str):
        super().__init__(f"HTTP {status}: {body[:300]}")
        self.status, self.body = status, body


@dataclass
class RemoteVerification:
    data: dict[str, Any] = field(default_factory=dict)

    @property
    def verdict(self) -> str:
        return self.data["verdict"]

    @property
    def accepted(self) -> bool:
        return self.verdict == "accept"

    @property
    def repairable(self) -> bool:
        return self.verdict == "repair"

    @property
    def needs_human(self) -> bool:
        return self.verdict in ("escalate", "reject")

    @property
    def feedback(self) -> str:
        return self.data.get("feedback", "")

    @property
    def findings(self) -> list[dict]:
        return self.data.get("findings", [])


class NyayaClient:
    def __init__(self, base_url: str, api_key: str | None = None, timeout: float = 30.0,
                 token: str | Callable[[], str] | None = None, feed_timeout: float = 2.0):
        """`token`: a role token (server with NYAYA_API_AUTH), or a function giving a fresh one. `feed_timeout` bounds
        how long a shadow feed call may hold your flow. `not_taken` counts the feed calls that were not delivered."""
        self.base, self.key, self.timeout = base_url.rstrip("/"), api_key, timeout
        self.token, self.feed_timeout, self.not_taken = token, feed_timeout, 0

    def _req(self, method: str, path: str, body: Any = None, raw: bool = False, timeout: float | None = None):
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["X-API-Key"] = self.key
        if self.token:
            headers["Authorization"] = f"Bearer {self.token() if callable(self.token) else self.token}"
        data = json.dumps(body, default=str).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
                text = r.read().decode()
        except urllib.error.HTTPError as e:
            raise NyayaHTTPError(e.code, e.read().decode()) from None
        return text if raw else json.loads(text)

    def domains(self) -> list[str]:
        return self._req("GET", "/v1/domains")["domains"]

    def openapi(self) -> dict:
        return self._req("GET", "/v1/openapi.json")

    def plugins(self) -> dict:
        return self._req("GET", "/v1/plugins")

    def schema(self, name: str) -> dict:
        return self._req("GET", f"/v1/schema/{name}")

    def verify(self, domain: str, case: Any, output: Any, adapter: str | None = None
               ) -> RemoteVerification:
        body = {"case": case, "output": output}
        if adapter:
            body["adapter"] = adapter
        return RemoteVerification(self._req("POST", f"/v1/verify/{domain}", body))

    def shadow_observe(self, case: Any, output: Any = None, adapter: str | None = None,
                       decision: str | None = None, score: float | None = None) -> bool:
        """Feed a shadow pilot (serve --shadow). Never raises, so your flow cannot break on it; False means not taken."""
        body = {"case": case, "output": output, "adapter": adapter, "decision": decision, "score": score}
        return self._feed("/v1/shadow/observe", {k: v for k, v in body.items() if v is not None})

    def shadow_finished(self, case: Any) -> bool:
        """Your agent's run on this case has ended: the pilot records it as held if no decision was recorded."""
        return self._feed("/v1/shadow/finished", {"case": case})

    def shadow_decided(self, case_id: str, decision: str, domain: str | None = None) -> bool:
        body = {"id": case_id, "decision": decision, **({"domain": domain} if domain else {})}
        return self._feed("/v1/shadow/decided", body)

    def _feed(self, path: str, body: dict) -> bool:
        try:
            self._req("POST", path, body, timeout=self.feed_timeout)
        except Exception:  # noqa: BLE001  shadow mode
            self.not_taken += 1
            return False
        return True

    def verify_batch(self, domain: str, items: list[dict], adapter: str | None = None) -> list[dict]:
        return self._req("POST", f"/v1/verify/{domain}/batch",
                         {"items": items, **({"adapter": adapter} if adapter else {})})["results"]

    # <private>
    def claims_check(self, contract: dict, ledger: dict, case_id: str | None = None, window=None,
                     subject_ref: str | None = None) -> dict:
        """EXPERIMENTAL: typed claims against your system of record. Empty findings are not a clearance."""
        body = {"contract": contract, "ledger": ledger}
        if case_id:
            body["case_id"] = case_id
        if window:
            body["window"] = window
        if subject_ref:
            body["subject_ref"] = subject_ref
        return self._req("POST", "/v1/claims/check", body)
    # </private>

    def audit_chain(self) -> dict:
        return self._req("GET", "/v1/audit/verify")

    def audit_record(self, case_id: str, fmt: str = "json"):
        return self._req("GET", f"/v1/audit/{case_id}?format={fmt}", raw=fmt == "md")
