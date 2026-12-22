"""Typed HTTP client for the REST /v1 API (stdlib only). Use from any agent process:

    c = NyayaClient("http://verifier:8787", api_key=os.environ["NYAYA_API_KEY"])
    v = c.verify("aml", case, agent_output, adapter="openai-tools")
    if v.repairable: agent.retry(v.feedback)
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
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
    def __init__(self, base_url: str, api_key: str | None = None, timeout: float = 30.0):
        self.base, self.key, self.timeout = base_url.rstrip("/"), api_key, timeout

    def _req(self, method: str, path: str, body: Any = None, raw: bool = False):
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["X-API-Key"] = self.key
        data = json.dumps(body, default=str).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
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
