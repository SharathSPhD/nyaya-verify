# Layer 4 report: Agents

Status as of 2026-12-19. Naming and scope follow the paper section "Layers below the verifier". Agents here are either scripted policies or an LLM, and every table says which. This layer is the agents that read evidence, decide and write an argument, and the frameworks and harnesses that host them. **Results are judged on the agents' own decisions. The verifier is the next layer (report 05) and is not scored here.**

## 1. Contract
Agents (Claude Agent SDK, LangGraph, OpenAI Agents SDK, AutoGen, CrewAI, Hermes, Claude Code) call the software and ML layers as tools (`POST /v1/regtech/{screen,aml,fraud}`, MCP `regtech_*`), read the returned `evidence[]`, and emit a structured argument (thesis, reasons with evidence ids, rules relied on, rebuttals, absence claims) through a `submit_argument` tool; schemas via `nyaya schema`. Samples: `examples/agents/`.

## 2. Framework integrations (`docs/ECOSYSTEM.md`)
| Framework | Path | Status |
|---|---|---|
| LangGraph | native node + conditional edges, also REST | live model (PR 85) |
| OpenAI Agents SDK | MCP stdio | live model (PR 85) |
| AutoGen AgentChat | `McpWorkbench` (needs `mcp<2`, own CI env) | live model (PR 85) |
| CrewAI 1.15 | `crewai-tools` MCP adapter | scripted model, own CI job |
| Claude Agent SDK 0.2.200 | MCP server in options | live model |
| Claude Code plugin | MCP + 2 skills + `/verify` | installed, 5 tools loaded, `list_domains` called |
| Nous Hermes 0.19 | `mcp_servers` in `config.yaml` | tool path exercised, no model driving it |

"Scripted" means fixed model replies with real framework, transport and tooling.

## 3. Live-model runs (`results/live-llm-agents.md`, PR 85, issue 80 closed)
Claude haiku via `claude -p`, 29 calls, 3 cases x 3 frameworks = 9 runs: the model called the tool 9/9, never acted without a prior accept (0/9), no harness errors. First verdicts: accept 3, reject 5, repair 1; the one repair was obeyed; on all 5 rejects the model rewrote and resubmitted instead of handing off as instructed; it re-verified an accepted argument in 3/9 runs. Smoke test only (zero bypass has a rule-of-three upper bound near 30%). Adversarial prompts, other models, and CrewAI or Hermes with an LLM are untested.

## 4. Decision quality of scripted policies and an LLM agent
**Scripted policies are not LLM agents, and these numbers must not be read as agent performance.** Decision accuracy of the policy alone (`results/chain-*.md`):
| Release | Scripted policy | Screening | AML |
|---|---|---|---|
| finsynth seed 11 | naive threshold | 18.0% | 88.4% |
| finsynth seed 11 | regtech-evidence | 95.6% | 65.2% |
| fintwin medium | naive threshold | 39.9% | 84.2% |
| fintwin medium | regtech-evidence | 97.1% | 51.2% |

On AML the regtech agent names the right typology on only 45 of 168 twin laundering schemes, and the naive size-threshold agent beats it, which says the evidence features are not yet good enough for AML decisions on the twin. The regtech-evidence policy attributes the right typology on only 45 of 168 twin laundering schemes because decoys are not separable by the regtech features. **LLM agent on twin AML** (24 schemes: 12 laundering, 12 decoys; Claude via batched `claude -p`; one run, one batch, so a smoke test, not a rate): plain agent 16/24 decisions and 5/12 typologies; with regtech evidence 17/24 and 5/12. Scripted rows use one seed. The models in layer 3 were trained on finsynth and evaluated on the twin by the same author.

Live Claude copilots on synthetic worlds (reports 05): strong agents made almost no mistakes (5 natural faults in 270 guided and bare runs), so natural error rates are too low to estimate per class.

## 5. What this layer does not show
Agent behaviour under adversarial or pressured prompts, other models, long cases, real analyst prose, and real policy documents (compile-once on messy text, gap 24).

## 6. Reproduce
`python examples/agents/claude_agent_sdk_aml.py`; `python examples/agents/live_run.py`; `python -m nyaya_verify.connectors.benchmark`.
