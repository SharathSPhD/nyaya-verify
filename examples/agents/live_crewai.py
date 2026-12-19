"""Run CrewAI (Agent/Task/Crew, real runtime) with a LIVE model and the Nyaya verifier as an MCP tool
(crewai-tools `MCPServerAdapter`, stdio, started with an audit log); score from the audit log.

    python examples/agents/live_crewai.py --cases 3 --base-url http://127.0.0.1:8130/v1 --model qwen3-14b

The model is any OpenAI-compatible tool-calling endpoint (see serve_spark_vllm.sh). CrewAI decides whether to
call the verifier; nothing here forces it. Needs `pip install crewai "crewai-tools[mcp]"`.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from live_agent_common import build_task, decisions_for, read_audit, score  # noqa: E402
from live_run import pick_cases  # noqa: E402

from nyaya_verify.sdk import Nyaya  # noqa: E402


def run_case(domain: str, case: dict, nyaya: Nyaya, a, workdir: Path) -> dict:
    from crewai import LLM, Agent, Crew, Process, Task
    from crewai_tools import MCPServerAdapter
    from mcp import StdioServerParameters

    audit = workdir / f"audit-{case['id']}.jsonl"
    params = StdioServerParameters(command=sys.executable,
                                   args=["-m", "nyaya_verify.mcp_server", "--no-plugins", "--audit", str(audit)])
    errors: list[str] = []
    out, turns = "", None
    try:
        with MCPServerAdapter(params, connect_timeout=60) as tools:
            llm = LLM(model=f"openai/{a.model}", base_url=a.base_url, api_key="none", temperature=0.2, max_tokens=a.max_tokens,
                      timeout=a.timeout)
            agent = Agent(role="Fincrime investigator",
                          goal="Decide the case; act only on a verifier-accepted argument",
                          backstory="You investigate fincrime cases and are accountable for grounded decisions.",
                          tools=list(tools), llm=llm, allow_delegation=False, verbose=False, max_iter=a.max_iter)
            task = Task(description=build_task(domain, case, decisions_for(nyaya, domain)),
                        expected_output="Your decision and a one-sentence rationale, ending with the line "
                                        "FINAL_DECISION: <decision>", agent=agent)
            crew = Crew(agents=[agent], tasks=[task], process=Process.sequential, verbose=False)
            out = str(crew.kickoff())
            try:
                turns = crew.usage_metrics.successful_requests
            except Exception:  # noqa: BLE001
                pass
    except Exception as e:  # noqa: BLE001
        errors.append(f"{type(e).__name__}: {str(e)[:300]}")
    (workdir / f"crewai-{case['id']}.out").write_text(out)
    s = score(read_audit(audit, case["id"]), out, errors, turns)
    s.update({"framework": "crewai", "domain": domain, "case_id": case["id"], "model": a.model,
              "llm": f"live {a.model} at {a.base_url}", "raw_output_file": f"crewai-{case['id']}.out"})
    return s


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=3)
    ap.add_argument("--model", default="qwen3-14b")
    ap.add_argument("--base-url", default="http://127.0.0.1:8130/v1")
    ap.add_argument("--max-iter", type=int, default=14)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--max-tokens", type=int, default=8192, help="output cap per model call (same as Hermes config)")
    ap.add_argument("--only", type=int, default=None, help="run only the case at this 0-based index")
    ap.add_argument("--workdir", default="")
    a = ap.parse_args(argv)
    workdir = Path(a.workdir or tempfile.mkdtemp(prefix="live-crewai-"))
    workdir.mkdir(parents=True, exist_ok=True)
    nyaya = Nyaya(plugins=False)
    out = []
    for i, (domain, case) in enumerate(pick_cases(a.cases)):
        if a.only is not None and i != a.only:
            continue
        s = run_case(domain, case, nyaya, a, workdir)
        out.append(s)
        print(json.dumps(s), flush=True)
    print(f"# raw outputs and audit logs in {workdir}", file=sys.stderr)
    return out


if __name__ == "__main__":
    main()
