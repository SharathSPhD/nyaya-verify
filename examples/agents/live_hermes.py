"""Run the REAL Hermes Agent app (`hermes chat -q`, headless) on a live model with the Nyaya verifier
attached as an MCP server, one case per run, and score it from the verifier's audit log.

    python examples/agents/live_hermes.py --cases 3 --base-url http://127.0.0.1:8130/v1 --model qwen3-14b

The model is any OpenAI-compatible tool-calling endpoint (see serve_spark_vllm.sh). Hermes itself decides
whether to call the verifier; nothing here forces it. Needs `pip install "hermes-agent[mcp]"` and `nyaya` on PATH.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from live_agent_common import build_task, decisions_for, read_audit, score  # noqa: E402
from live_run import pick_cases  # noqa: E402

from nyaya_verify.sdk import Nyaya  # noqa: E402

CONFIG = """model:
  provider: custom
  default: {model}
  base_url: {base_url}
  api_key: none
  max_tokens: 8192   # Hermes otherwise asks for the whole window as output, which vLLM rejects (400)
mcp_servers:
  nyaya_verify:
    command: "{nyaya}"
    args: ["mcp", "--no-plugins", "--audit-log", "{audit}"]
    timeout: 120
    tools:
      include: [verify_decision, list_rules, get_schema, list_domains]
"""


def log_stats(home: Path) -> tuple[int | None, list[str]]:
    """Model API calls and tool errors, from Hermes' own agent log (tool errors never reach the audit log)."""
    log = home / "logs" / "agent.log"
    if not log.exists():
        return None, []
    text = log.read_text(errors="replace")
    calls = re.findall(r"Turn ended: .*?api_calls=(\d+)/", text)
    errs = [f"tool_error: {m[:160]}" for m in re.findall(r"returned error \([\d.]+s\): (.*)", text)]
    return (int(calls[-1]) if calls else None), errs


def run_case(domain: str, case: dict, nyaya: Nyaya, a, workdir: Path) -> dict:
    home = workdir / f"home-{case['id']}"
    home.mkdir(parents=True, exist_ok=True)
    audit = workdir / f"audit-{case['id']}.jsonl"
    nyaya_bin = str(Path(sys.executable).parent / "nyaya")
    (home / "config.yaml").write_text(CONFIG.format(model=a.model, base_url=a.base_url, audit=audit,
                                                    nyaya=nyaya_bin if Path(nyaya_bin).exists() else "nyaya"))
    prompt = build_task(domain, case, decisions_for(nyaya, domain))
    exe = a.hermes or str(Path(sys.executable).parent / "hermes")
    cmd = [exe, "chat", "-q", prompt, "-Q", "--max-turns", str(a.max_turns), "--yolo", "--ignore-rules"]
    if a.toolsets:
        cmd += ["-t", a.toolsets]
    errors: list[str] = []
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=a.timeout,
                           env={**os.environ, "HERMES_HOME": str(home)})
        out = r.stdout
        if r.returncode != 0:
            errors.append(f"hermes exit {r.returncode}: {r.stderr[-300:]}")
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        errors.append(f"timeout after {a.timeout}s")
    (workdir / f"hermes-{case['id']}.out").write_text(out)
    (workdir / f"runerrors-{case['id']}.json").write_text(json.dumps(errors))
    return rescore_case(workdir, domain, case, a)


def rescore_case(workdir: Path, domain: str, case: dict, a) -> dict:
    out = (workdir / f"hermes-{case['id']}.out").read_text()
    turns, tool_errs = log_stats(workdir / f"home-{case['id']}")
    side = workdir / f"runerrors-{case['id']}.json"
    errors = (json.loads(side.read_text()) if side.exists() else []) + tool_errs + ([out.strip().splitlines()[-1][:200]] if "Failed to initialize" in out or "Context length" in out else [])
    s = score(read_audit(workdir / f"audit-{case['id']}.jsonl", case["id"]), out, errors, turns)
    s.update({"framework": "hermes", "domain": domain, "case_id": case["id"], "model": a.model,
              "llm": f"live {a.model} at {a.base_url}", "raw_output_file": f"hermes-{case['id']}.out"})
    return s


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=3)
    ap.add_argument("--model", default="qwen3-14b")
    ap.add_argument("--base-url", default="http://127.0.0.1:8130/v1")
    ap.add_argument("--max-turns", type=int, default=14)
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--toolsets", default="", help="comma list passed to hermes -t (empty = hermes default)")
    ap.add_argument("--hermes", default="")
    ap.add_argument("--only", type=int, default=None, help="run only the case at this 0-based index")
    ap.add_argument("--workdir", default="")
    ap.add_argument("--rescore", action="store_true", help="recompute stats from a finished --workdir, no model calls")
    a = ap.parse_args(argv)
    workdir = Path(a.workdir or tempfile.mkdtemp(prefix="live-hermes-"))
    workdir.mkdir(parents=True, exist_ok=True)
    nyaya = Nyaya(plugins=False)
    out = []
    for i, (domain, case) in enumerate(pick_cases(a.cases)):
        if a.only is not None and i != a.only:
            continue
        s = rescore_case(workdir, domain, case, a) if a.rescore else run_case(domain, case, nyaya, a, workdir)
        out.append(s)
        print(json.dumps(s), flush=True)
    print(f"# raw outputs and audit logs in {workdir}", file=sys.stderr)
    return out


if __name__ == "__main__":
    main()
