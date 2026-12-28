"""Platform facade (REQ-P3, REQ-P6, REQ-P7): registry + feature store + verifier + repair loop."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from ..adapters.base import AgentOutput, DomainAgent, caller_adapter_name, get_adapter
from ..core.model import Case
from ..core.pack import DomainPack
from ..core.verifier import Trace, Verifier, VerifierConfig
from ..features.store import FeatureStore


class DomainConfig(BaseModel):
    pack: str
    world: str | None = None
    world_params: dict[str, Any] = Field(default_factory=dict)
    default_adapter: str = "native"
    verifier: dict[str, Any] = Field(default_factory=dict)


class PlatformConfig(BaseModel):
    feature_store: str
    verifier: dict[str, Any] = Field(default_factory=dict)
    max_repair_rounds: int = 2
    domains: dict[str, DomainConfig]
    agents: dict[str, dict[str, Any]] = Field(default_factory=dict)


@dataclass
class Attempt:
    verdict: str
    trace: Trace
    output: AgentOutput


@dataclass
class RunResult:
    attempts: list[Attempt] = field(default_factory=list)
    steering: list[str] | None = None       # sentences of the record that try to steer the agent that read it

    @property
    def final(self) -> Trace:
        return self.attempts[-1].trace

    @property
    def human_escalation(self) -> bool:
        return self.final.verdict in ("escalate", "reject", "repair")


class Platform:
    def __init__(self, config: PlatformConfig, base: Path):
        self.config, self.base = config, base
        self.features = FeatureStore.from_yaml(base / config.feature_store)
        self._packs: dict[str, DomainPack] = {}
        self._verifiers: dict[str, Verifier] = {}
        for name, d in config.domains.items():
            pack = DomainPack.from_yaml(base / d.pack)
            unknown = self.features.unknown_features(pack)
            if unknown:
                raise ValueError(f"pack {name} uses features not in the catalogue: {unknown}")
            self._packs[name] = pack
            vcfg = VerifierConfig.model_validate({**config.verifier, **d.verifier})
            self._verifiers[name] = Verifier(pack, vcfg)

    @classmethod
    def from_config(cls, path: str | Path) -> Platform:
        path = Path(path)
        cfg = PlatformConfig.model_validate(yaml.safe_load(path.read_text()))
        return cls(cfg, path.parent)

    def domains(self) -> list[str]:
        return sorted(self._packs)

    def pack(self, domain: str) -> DomainPack:
        return self._packs[domain]

    def verifier(self, domain: str) -> Verifier:
        return self._verifiers[domain]

    def feature_reuse(self) -> dict:
        rep = self.features.reuse_report()
        used = {d: sorted({c.attr for r in p.rules for c in r.when.all})
                for d, p in self._packs.items()}
        rep["used_by_pack"] = used
        return rep

    def _adapter(self, domain: str, adapter: str | None):
        name = adapter or self.config.domains[domain].default_adapter
        if name == "claude-extractor":
            return get_adapter(name, pack=self.pack(domain))
        return get_adapter(name)

    def verify(self, domain: str, case: Case, output: AgentOutput, adapter: str | None = None
               ) -> Trace:
        arg = self._adapter(domain, adapter).to_argument(output, case)
        return self._verifiers[domain].verify(case, arg)

    def run(self, domain: str, agent: DomainAgent, case: Case, adapter: str | None = None
            ) -> RunResult:
        """Agent decides; platform verifies; repairable faults go back with typed feedback."""
        res = RunResult()
        out = agent.decide(case)
        for round_ in range(self.config.max_repair_rounds + 1):
            tr = self.verify(domain, case, out, adapter)
            res.attempts.append(Attempt(tr.verdict, tr, out))
            if tr.verdict != "repair" or round_ == self.config.max_repair_rounds:
                break
            out = agent.revise(case, out, tr.findings)
        steering = getattr(agent, "steering", None)        # an agent that is a model reading the record's free text
        if steering and res.attempts[-1].verdict == "accept":
            named = steering(case)
            if named != []:                                 # named something, or could not be screened
                res.attempts[-1].verdict = res.final.verdict = "escalate"
                res.steering = named
        return res

    def build_agent(self, name: str) -> tuple[str, DomainAgent, str]:
        spec = dict(self.config.agents[name])
        domain, kind = spec.pop("domain"), spec.pop("class")
        adapter = spec.pop("adapter", None) or self.config.domains[domain].default_adapter
        if kind == "simulated":
            from ..adapters.simulated import SimulatedAgent
            return domain, SimulatedAgent(self.pack(domain), name=name, **spec), adapter
        if kind == "claude_copilot":
            from ..adapters.claude import ClaudeCopilot
            return domain, ClaudeCopilot(self.pack(domain), name=name, **spec), adapter
        from ..adapters.base import _load_dotted
        return domain, _load_dotted(kind)(self.pack(domain), **spec), adapter


MAX_BODY = 2_000_000


def make_server(platform: Platform, host: str = "127.0.0.1", port: int = 8787,
                insecure_no_auth: bool | None = None) -> ThreadingHTTPServer:
    """POST /verify/{domain} with {"case":…, "output":{kind,payload}, "adapter":…} -> trace JSON."""
    from ..server import check_bind
    check_bind(host, None, insecure_no_auth)        # this server has no authentication at all

    class H(BaseHTTPRequestHandler):
        timeout = 10                                    # a body that stops arriving is cut off

        def log_message(self, *a):  # quiet
            pass

        def _send(self, code: int, body: dict):
            data = json.dumps(body, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/domains":
                return self._send(200, {"domains": platform.domains(),
                                        "features": platform.feature_reuse()})
            self._send(404, {"error": "not found"})

        def do_POST(self):
            parts = self.path.strip("/").split("/")
            if len(parts) != 2 or parts[0] != "verify" or parts[1] not in platform.domains():
                return self._send(404, {"error": "use POST /verify/{domain}"})
            lengths = self.headers.get_all("Content-Length") or []
            if self.headers.get("Transfer-Encoding") or not lengths:
                return self._send(411, {"error": "send a Content-Length; chunked bodies are not accepted"})
            if len(set(lengths)) != 1 or not re.fullmatch(r"[0-9]{1,12}", lengths[0]):
                return self._send(400, {"error": "invalid Content-Length"})
            if int(lengths[0]) > MAX_BODY:
                return self._send(413, {"error": f"body too large (limit {MAX_BODY} bytes)"})
            try:
                body = json.loads(self.rfile.read(int(lengths[0])))
                case = Case.model_validate(body["case"])
                out = AgentOutput.model_validate(body["output"])
                tr = platform.verify(parts[1], case, out, caller_adapter_name(body.get("adapter")))
                self._send(200, tr.to_dict())
            except Exception as e:  # noqa: BLE001 - report to client
                self._send(400, {"error": f"{type(e).__name__}: {e}"})

    return ThreadingHTTPServer((host, port), H)
