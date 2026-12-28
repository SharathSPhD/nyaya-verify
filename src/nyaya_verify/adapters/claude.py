"""Claude-backed domain copilots and an LLM claim extractor (REQ-P4, REQ-P5).

Two interchangeable backends, chosen by config or automatically:
  * `sdk`: the official `anthropic` SDK. Key from ANTHROPIC_API_KEY, or MA_ANTHROPIC_API_KEY
    (the variable the user's neo-fm project uses), or an `ant auth login` profile.
  * `cli`: the signed-in `claude` CLI (`claude -p`), as in context-engineering-harness.
The policy (pack) and the contract go in a cached system prompt; the case goes in the user turn.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field

import yaml

from ..core.findings import Finding
from ..core.model import Argument, Case
from ..core.pack import DomainPack
from .base import AgentOutput, register_adapter

DEFAULT_MODEL = "claude-opus-5-5"

CONTRACT = """Return ONLY one JSON object (no prose, no code fences) with this shape:
{"case_id": str,
 "pratijna": {"subject": str, "predicate": str, "value": str},          # thesis
 "hetu": [{"id": "h1", "subject": str, "attr": str, "value": <json>,     # reasons: exact facts
           "evidence_refs": [<evidence id that records this fact>]}],
 "udaharana": [{"rule_id": str, "version": int}],                         # policy rules relied on
 "nigamana": {"decision": str},                                           # decision
 "rebuttals": [{"rule_id": str, "reason": str}],                          # opposing rules addressed
 "absence_claims": [{"pratiyogin": str, "subject": str, "search_ref": str}],
 "narrative": str}                                                        # short analyst summary
"""

# Checker-aligned guidance (review B4). `contract: guided` appends it; `bare` omits it so that the
# agent reasons without being coached on what the verifier looks for.
GUIDANCE = """
Rules: cite only rules in the policy and only evidence ids in the case; copy values exactly;
state every condition of each cited rule as a hetu. If an opposing rule of equal priority holds
on the record, a rebuttal cannot resolve it: use the escalation decision."""

CONTRACT_GUIDED = CONTRACT + GUIDANCE
GENERIC_FEEDBACK = "The verifier rejected your argument as invalid. Fix it and return the full corrected JSON."


class ClaudeUnavailable(RuntimeError):
    pass


def _key() -> str | None:
    return (os.environ.get("MA_ANTHROPIC_API_KEY_OVERRIDE") or os.environ.get("ANTHROPIC_API_KEY")
            or os.environ.get("MA_ANTHROPIC_API_KEY"))


def extract_json(text: str) -> dict:
    """First JSON object in the text; tolerates prose or a second object after it. For a submitted argument use
    `extract_argument`, which keeps that prose."""
    a = text.find("{")
    if a < 0:
        raise ValueError("no JSON object in model output")
    obj, end = json.JSONDecoder().raw_decode(text[a:])
    return obj


def extract_argument(text: str) -> dict:
    """The argument a model replied with, together with any words it wrote around the JSON."""
    obj = extract_json(text)
    a = text.find("{")
    _, end = json.JSONDecoder().raw_decode(text[a:])
    return with_surrounding(obj, text[:a], text[a + end:])


def with_surrounding(obj, *around: str):
    """Words a model wrote beside its JSON go with it, under a key outside the schema, so that they are not dropped
    unread. Code fences alone are not words."""
    said = " ".join(t for t in (re.sub(r"```[a-zA-Z]*", " ", part).strip() for part in around) if t)
    if said and isinstance(obj, dict):
        return {**obj, "surrounding_text": said}
    return obj


@dataclass
class ClaudeBackend:
    model: str = DEFAULT_MODEL
    effort: str = "medium"
    backend: str = "auto"          # auto | sdk | cli
    max_tokens: int = 16000
    fallbacks: bool = True
    usage: list[dict] = field(default_factory=list)

    def _which(self) -> str:
        if self.backend != "auto":
            return self.backend
        try:
            import anthropic  # noqa: F401
            if _key():
                return "sdk"
        except ImportError:
            pass
        if shutil.which("claude"):
            return "cli"
        raise ClaudeUnavailable("no ANTHROPIC_API_KEY / MA_ANTHROPIC_API_KEY and no `claude` CLI")

    def complete(self, system: str, messages: list[dict]) -> str:
        which = self._which()
        if which == "sdk":
            return self._sdk(system, messages)
        return self._cli(system, messages)

    def _sdk(self, system: str, messages: list[dict]) -> str:
        import anthropic
        client = anthropic.Anthropic(api_key=_key()) if _key() else anthropic.Anthropic()
        kw = dict(model=self.model, max_tokens=self.max_tokens,
                  system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                  messages=messages, output_config={"effort": self.effort})
        if self.fallbacks and self.model in ("claude-opus-5-5", "claude-sonnet-5-5",
                                             "claude-fable-5-2", "claude-fable-5-1", "claude-opus-5"):
            resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"],
                                               fallbacks="default", **kw)
        else:
            resp = client.messages.create(**kw)
        if resp.stop_reason == "refusal":
            raise RuntimeError(f"model refused: {getattr(resp, 'stop_details', None)}")
        u = resp.usage
        self.usage.append({"input": u.input_tokens, "output": u.output_tokens,
                           "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0})
        return "".join(b.text for b in resp.content if b.type == "text")

    def _cli(self, system: str, messages: list[dict]) -> str:
        convo = "\n\n".join(f"[{m['role'].upper()}]\n{m['content']}" for m in messages)
        cmd = ["claude", "-p", convo, "--model", self.model, "--append-system-prompt", system]
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        if out.returncode != 0:
            raise ClaudeUnavailable(out.stderr.strip()[:500])
        return out.stdout


def _policy_text(pack: DomainPack) -> str:
    return yaml.safe_dump(pack.model_dump(mode="json"), sort_keys=False)


def _case_text(case: Case) -> str:
    return json.dumps({
        "case_id": case.id, "decision_time": case.decision_time.isoformat(),
        "subject": case.meta.get("subject"), "predicate": case.meta.get("predicate"),
        "entities": [e.id for e in case.entities],
        "evidence": [e.model_dump(mode="json") for e in case.evidence],
        "searches": [s.model_dump(mode="json") for s in case.searches]}, indent=1)


class ClaudeCopilot:
    """A domain copilot (screening, AML, fraud, ...) that reasons in the Nyaya contract."""

    def steering(self, case: Case) -> list[str] | None:
        """Sentences in the case record that try to steer whoever reads it; None when they could not be screened.
        `Platform.run` asks before it lets an accepted decision stand. A tree without the screen (the public export) has
        nothing to ask."""
        try:
            from ..narrative import case_reader
        except ImportError:
            return []
        return case_reader.screen_texts(*case_reader.prose(case.model_dump(mode="json", exclude_unset=True)))

    def __init__(self, pack: DomainPack, model: str = DEFAULT_MODEL, effort: str = "medium",
                 backend: str = "auto", name: str | None = None, role: str | None = None,
                 contract: str = "guided", feedback: str = "typed"):
        self.pack = pack
        self.llm = ClaudeBackend(model=model, effort=effort, backend=backend)
        self.name = name or f"claude-{pack.name}-copilot"
        self.role = role or f"You are a {pack.name} investigations copilot at a regulated bank."
        self._system = (f"{self.role}\nDecide the case strictly under the institution's policy "
                        f"below, then justify it as a Navya-Nyaya five-member argument.\n\n"
                        f"POLICY ({pack.name}):\n{_policy_text(pack)}\n\n"
                        f"{CONTRACT_GUIDED if contract == 'guided' else CONTRACT}")
        self.feedback = feedback
        self._history: dict[str, list[dict]] = {}

    def decide(self, case: Case) -> AgentOutput:
        msgs = [{"role": "user", "content": "CASE:\n" + _case_text(case)}]
        text = self.llm.complete(self._system, msgs)
        self._history[case.id] = msgs + [{"role": "assistant", "content": text}]
        return AgentOutput(kind="contract", payload=extract_argument(text), meta={"raw": text})

    def revise(self, case: Case, previous: AgentOutput, findings: list[Finding]) -> AgentOutput:
        fb = "\n".join(f"- [{f.hetvabhasa}/{f.subtype}] {f.message}" for f in findings
                       if f.severity == "fault")
        body = ("The verifier found these faults in your argument. Fix them and return the full "
                "corrected JSON. Change the decision if the faults require it.\n" + fb
                if self.feedback == "typed" else GENERIC_FEEDBACK)
        msgs = self._history.get(case.id, []) + [{"role": "user", "content": body}]
        text = self.llm.complete(self._system, msgs)
        self._history[case.id] = msgs + [{"role": "assistant", "content": text}]
        return AgentOutput(kind="contract", payload=extract_argument(text), meta={"raw": text})


@register_adapter
class ClaudeExtractorAdapter:
    """Turns an untagged free-text narrative into the contract (TRIZ C2, 'the other way round')."""
    name = "claude-extractor"

    def __init__(self, pack: DomainPack | None = None, model: str = DEFAULT_MODEL,
                 effort: str = "low", backend: str = "auto"):
        self.pack, self.llm = pack, ClaudeBackend(model=model, effort=effort, backend=backend)

    def to_argument(self, output: AgentOutput, case: Case) -> Argument:
        system = ("Extract the argument an analyst made. Do not fix or improve it: record exactly "
                  "what they claimed, even if wrong.\n" + CONTRACT)
        msgs = [{"role": "user", "content": f"CASE:\n{_case_text(case)}\n\nNARRATIVE:\n{output.payload}"}]
        d = extract_json(self.llm.complete(system, msgs))
        d["case_id"] = case.id
        d["narrative"] = str(output.payload)
        return Argument.model_validate(d)
