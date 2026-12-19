"""Live LLM access for the bank agents, with a hard call budget.

Two backends, both real models (nothing here is a stub):
  * `claude-cli`: the signed-in `claude -p` (no paid API key needed).
  * `openai`: any OpenAI-compatible endpoint, e.g. the local vLLM serving Qwen3-14B on the Spark
    (`http://localhost:8000/v1`).
Every call is counted; once `max_calls` is reached `complete` raises `BudgetExhausted` and the caller
falls back to its labelled non-LLM agent. Cases are batched by the caller (one call per review, not per case).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import urllib.request
from dataclasses import dataclass, field


class BudgetExhausted(RuntimeError):
    pass


class LLMUnavailable(RuntimeError):
    pass


@dataclass
class LLMClient:
    backend: str = "claude-cli"            # claude-cli | openai
    model: str = "claude-sonnet-5-5"
    base_url: str = "http://localhost:8000/v1"
    api_key: str = "EMPTY"
    max_calls: int = 60
    timeout: int = 900
    calls: int = 0
    log: list[dict] = field(default_factory=list)

    def available(self) -> bool:
        return shutil.which("claude") is not None if self.backend == "claude-cli" else True

    def complete(self, system: str, user: str) -> str:
        if self.calls >= self.max_calls:
            raise BudgetExhausted(f"LLM call budget {self.max_calls} used")
        self.calls += 1
        if self.backend == "claude-cli":
            if not shutil.which("claude"):
                raise LLMUnavailable("`claude` CLI not found")
            out = subprocess.run(["claude", "-p", user, "--model", self.model, "--append-system-prompt", system],
                                 capture_output=True, text=True, timeout=self.timeout, check=False)
            if out.returncode != 0:
                raise LLMUnavailable((out.stderr or out.stdout).strip()[:300])
            text = out.stdout
        elif self.backend == "openai":
            body = json.dumps({"model": self.model, "temperature": 0,
                               "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}).encode()
            req = urllib.request.Request(self.base_url.rstrip("/") + "/chat/completions", body,
                                         {"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    text = json.loads(r.read())["choices"][0]["message"]["content"]
            except OSError as e:
                raise LLMUnavailable(str(e)) from e
        else:
            raise ValueError(f"unknown LLM backend {self.backend!r}")
        self.log.append({"backend": self.backend, "model": self.model, "chars_in": len(system) + len(user), "chars_out": len(text)})
        return text
