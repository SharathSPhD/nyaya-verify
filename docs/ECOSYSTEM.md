# Nyaya Verify: platform, plugin and agent ecosystem

The product is a **verification layer** that sits between an agent's reasoning and the action it wants
to take (file a SAR, clear a screening hit, block a payment). It is built on three pillars, each a
separate package boundary so research can change one without breaking the others.

| Pillar | What it is | Extension point (entry-point group) |
|---|---|---|
| **Data** | Cases, evidence and gold labels: synthetic seeded-fault sets, bank exports, public benchmarks | `nyaya_verify.datasets` (connector yielding `LabeledCase`) |
| **Platform** | Everything an operator deploys: SDK, REST `/v1`, MCP server, audit chain, pack registry, metrics | `nyaya_verify.adapters`, `nyaya_verify.packs`, `nyaya_verify.sinks` |
| **Verification** | The Navya-Nyaya checks themselves: detectors over a claim graph, routing to accept/repair/escalate/reject | `nyaya_verify.detectors` |

Research (the head-to-head arms, new fault classes) lands as detectors and packs; the platform picks them
up through the plugin interface and the API contract does not move. Data feeds both: the platform
evaluates any installed dataset connector, and the research loop files gaps against it.

## How it is actually used

1. **Agent builder, inline guard.** The agent (any framework) is given one tool, `verify_decision`.
   It submits its structured argument, acts only on `accept`, repairs on `repair` using typed feedback,
   and hands off to a human on `escalate`/`reject`. Transport: MCP (any host), REST (`NyayaClient`),
   or in-process (`Nyaya.guard`, LangGraph node).
2. **Compliance/model-risk, out-of-band review.** The case system posts finished agent decisions to
   `POST /v1/verify/{domain}/batch`; verdicts and the hash-chained audit trail (`/v1/audit/{case_id}`)
   feed QA sampling and regulator evidence.
3. **Policy owner, new domain or rule change.** Write a pack (YAML), `nyaya pack lint/test/publish`,
   deploy by digest pin. No code change in agents.
4. **Researcher / data owner.** Install a dataset connector, run the benchmark, file `gap` issues.

Deployment shapes: library in the agent process; sidecar/service (`nyaya serve`, Docker image, API key,
Prometheus `/metrics`); stdio MCP subprocess launched by the agent host.

## Public API and versioning

* REST `/v1` described by an OpenAPI 3.1 document: `GET /v1/openapi.json` (also `docs/openapi.json`,
  `nyaya openapi`). Typed stdlib client: `nyaya_verify.client.NyayaClient`.
* Wire documents carry `schema_version`; readers accept any `1.x`. Within `/v1` changes are additive only.
* Python SDK `nyaya_verify.sdk.Nyaya` is the supported in-process surface.
* **gRPC is not built.** REST+OpenAPI and MCP cover the agent and enterprise paths; add gRPC (the JSON
  Schemas map mechanically to protobuf) when a latency-bound integrator needs it.

## Plugin interface (`nyaya_verify.plugins`, plugin API 1)

| Group | Object | Contract |
|---|---|---|
| `nyaya_verify.adapters` | class | `name`, `to_argument(output, case) -> Argument` |
| `nyaya_verify.detectors` | class | `name`, `detect(ctx) -> Iterable[Finding]` |
| `nyaya_verify.packs` | callable | returns a `DomainPack` (or YAML path); entry-point name = domain |
| `nyaya_verify.sinks` | callable | returns `fn(Verification)`; called after every verification (SIEM, queue) |
| `nyaya_verify.datasets` | class/factory | `name`, `cases(domain, limit) -> LabeledCase` |

`Nyaya(plugins=True)`, `nyaya serve`, and `nyaya mcp` load installed plugins. A plugin declaring a newer
`api_version` than the platform, or failing to import, is skipped and reported (`nyaya plugins`,
`GET /v1/plugins`); it never takes the verifier down.

## Agent frameworks and harnesses

`nyaya mcp` is the universal door: a dependency-free stdio MCP server (tools `verify_decision`,
`list_domains`, `list_rules`, `get_schema`, `audit_record`). Sample AML agents live in `examples/agents/`.
**Scripted vs live.** Unless a row says *live*, the LLM in these samples is a scripted policy that hard-codes
the tool-call sequence: it proves plumbing (runtime, tool transport, verifier), not that a model chooses to use
the verifier. Scripted runs are the CI smoke tests. Live-model runs are in `examples/agents/live_run.py`
(results in `results/live-llm-agents.md`); framework runtime, tool plumbing,
transport and verifier are real in both. Each trajectory is: flawed argument, `repair` with typed feedback,
corrected argument, `accept`, act.

| Framework | Integration | Status (run 2026-12-19) |
|---|---|---|
| LangGraph | native node + conditional edges (`integrations/langgraph.py`), also over REST | **run end to end, tested** (scripted LLM); live: see [results/live-llm-agents.md](../results/live-llm-agents.md) |
| OpenAI Agents SDK | MCP stdio server on the agent | **run end to end, tested** (scripted LLM); live: see [results/live-llm-agents.md](../results/live-llm-agents.md) |
| AutoGen (AgentChat) | `McpWorkbench` over stdio (needs `mcp<2`, own CI env) | **run end to end, tested** (scripted LLM); live: see [results/live-llm-agents.md](../results/live-llm-agents.md) |
| CrewAI 1.15 | `crewai-tools` `MCPServerAdapter` over stdio; Agent/Task/Crew with the verifier as the agent's tool (`examples/agents/crewai_aml.py`, scripted LLM for CI; `live_crewai.py` for a real model) | **live** (real CrewAI, Qwen3-14B on the Spark, n=3): called the verifier 3/3, no bypass, 0 accepts, 1 run stopped unfinished; see [results/live-llm-agents-hermes-crewai.md](../results/live-llm-agents-hermes-crewai.md). Scripted CI test also kept (scripted LLM) |
| Claude Agent SDK 0.2.200 | MCP server in `ClaudeAgentOptions` (`examples/agents/claude_agent_sdk_aml.py`) | **run live** with a real model on the signed-in Claude Code CLI 2.1.185: its first argument was flawed, got `repair`, fixed it, got `accept` (6 turns, no API key). Opt-in test `NYAYA_LIVE_CLAUDE=1` |
| Claude Code | plugin: MCP server, skills, `/verify` command (`integrations/claude-code`, marketplace at repo root) | **installed and run**: `plugin marketplace add ./` + `plugin install nyaya-verify@nyaya-verify` succeed; inventory 2 skills + 1 MCP server; `claude mcp list` shows `Connected`; an authenticated session loaded all 5 tools and called `list_domains` |
| Nous Hermes Agent 0.19 | `mcp_servers` entry in `config.yaml` (Hermes has a built-in MCP client; `examples/agents/hermes/hermes_mcp_check.py` is the no-LLM discovery/dispatch check in CI) | **live** (the real Hermes app, `hermes chat -q`, Qwen3-14B on the Spark, n=3): called the verifier 2/3, no bypass, 0 accepts, 1 timeout; see [results/live-llm-agents-hermes-crewai.md](../results/live-llm-agents-hermes-crewai.md) |

Tool names differ per host, the server is the same: Hermes `mcp__nyaya_verify__verify_decision`, Claude Code
plugin `mcp__plugin_nyaya-verify_nyaya-verify__verify_decision` (skill `nyaya-verify:verify-fincrime-decision`,
command `/nyaya-verify:verify`), Claude Agent SDK `mcp__nyaya__verify_decision` (the name you give the server).

### Reproduce the live checks

```bash
# Claude Agent SDK (signed-in `claude` CLI; real model; ~2 min)
pip install claude-agent-sdk && python examples/agents/claude_agent_sdk_aml.py
# Claude Code plugin, isolated from your own config
export CLAUDE_CONFIG_DIR=$(mktemp -d) && claude plugin marketplace add ./ \
  && claude plugin install nyaya-verify@nyaya-verify && claude mcp list
# Hermes (Python 3.11-3.13): config.yaml from examples/agents/hermes in $HERMES_HOME
pip install "hermes-agent[mcp]" && hermes mcp test nyaya_verify && python examples/agents/hermes/hermes_mcp_check.py
# CrewAI
pip install crewai "crewai-tools[mcp]" && python examples/agents/crewai_aml.py
```

## Compatibility notes

* MCP Python SDK v2 renamed APIs (`FastMCP` to `MCPServer`) and `autogen-ext` still needs v1. The
  verifier's server speaks the wire protocol directly so it works with both.
* Packs ship in the wheel; the Claude Code plugin expects `pip install nyaya-verify` (`nyaya` on PATH).

## Coordination

Platform thread owns `plugins.py`, `openapi.py`, `client.py`, `mcp_server.py`, `datasets.py`,
`examples/agents/`, `integrations/`. Research changes belong in `core/detectors/` and `configs/packs/`;
benchmark gaps are filed as `gap` issues. The synthetic dataset thread should ship a package exposing
a `nyaya_verify.datasets` entry point.

## Data pillar in practice: finsynth connector

`nyaya_verify.connectors.finsynth.FinsynthDataset` (entry point `nyaya_verify.datasets:finsynth`) reads a
finsynth release and yields cases for screening, AML and fraud, plus agent outputs with seeded faults mapped
into verifier arguments. `python -m nyaya_verify.connectors.benchmark` scores the built-in packs on it
(results in `results/finsynth-v0.1-platform-eval.md`); `examples/agents/dataset_replay.py` runs LangGraph
agents through the dataset with the verifier in the loop. First honest findings: the AML pack can justify only
43 of 250 labelled cases and fraud 17 of 120 (missing typology rules and missing payee/reset data), while
screening justifies 690 of 817.

## Data pillar, route 2: the ABM digital twin (`twin/`)
An independent app (own API and map frontend, `fintwin serve`) that simulates a socio-geo-economic financial world
from open statistics and emits finsynth-schema releases. `nyaya_verify.connectors.fintwin.FintwinDataset`
(entry point `nyaya_verify.datasets:fintwin`) reads a release directory or pulls one from a running twin
(`url=` or `NYAYA_FINTWIN_URL`), then behaves exactly like the finsynth connector, including twin-only typologies
(`shell_layering`, `mule_app_scam`, `sanctions_evasion`, `cash_commingling`). `vet(ds)` reports per-typology
pack coverage; the latest run is in `results/fintwin-vet.md`. See `twin/README.md`, `twin/docs/`.
