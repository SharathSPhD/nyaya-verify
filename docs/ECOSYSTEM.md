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
The LLM in the samples is scripted so runs are offline and free; framework runtime, tool plumbing,
transport and verifier are real. Each trajectory is: flawed argument, `repair` with typed feedback,
corrected argument, `accept`, act.

| Framework | Integration | Status |
|---|---|---|
| LangGraph | native node + conditional edges (`integrations/langgraph.py`), also over REST | **run end to end, tested** |
| OpenAI Agents SDK | MCP stdio server on the agent | **run end to end, tested** |
| AutoGen (AgentChat) | `McpWorkbench` over stdio (needs `mcp<2`, own CI env) | **run end to end, tested** |
| Claude Agent SDK | MCP server in `ClaudeAgentOptions` | wiring tested; live run needs a signed-in Claude Code CLI, not run here |
| Claude Code | plugin: MCP server, skill, `/verify` command (`integrations/claude-code`, marketplace at repo root) | manifests validated; not installed in a live Claude Code session here |
| Nous Hermes Agent | `mcp_servers` entry in `config.yaml` (Hermes has a built-in MCP client) | config only, from Hermes docs; Hermes not run here |
| CrewAI | via MCP tools (`crewai-tools` MCP adapter) | not attempted |

## Compatibility notes

* MCP Python SDK v2 renamed APIs (`FastMCP` to `MCPServer`) and `autogen-ext` still needs v1. The
  verifier's server speaks the wire protocol directly so it works with both.
* Packs ship in the wheel; the Claude Code plugin expects `pip install nyaya-verify` (`nyaya` on PATH).

## Coordination

Platform thread owns `plugins.py`, `openapi.py`, `client.py`, `mcp_server.py`, `datasets.py`,
`examples/agents/`, `integrations/`. Research changes belong in `core/detectors/` and `configs/packs/`;
benchmark gaps are filed as `gap` issues. The synthetic dataset thread should ship a package exposing
a `nyaya_verify.datasets` entry point.
