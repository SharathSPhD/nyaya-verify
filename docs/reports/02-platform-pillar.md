# Pillar 2 report: Platform

Status as of 2026-12-19, `main` at 7aa02cc. Numbers are copied from result files named beside them. Companion reports: [Data](01-data-pillar.md), [Verification](03-verification-pillar.md), [Open issues](04-open-issues-and-roadmap.md).

## 1. Purpose

The platform is the product an operator deploys: a verification layer that sits between an agent's reasoning and the action it wants to take (file a SAR, clear a screening hit, block a payment). It is independent of the research: research lands as detectors and packs, the platform loads them through plugin entry points, and the `/v1` API does not move. Data feeds both; the platform evaluates any installed dataset connector and files coverage gaps as `gap` issues.

## 2. The five-layer process map (`docs/PROCESS_MAP.md`)

```
DATA -> SOFTWARE (deterministic modules) -> ML -> AI (agents + harness) -> VERIFICATION -> accept | repair | escalate | reject
```
Each layer reads only the one before, so a bank can swap its own screening engine, model or agent framework without touching the rest.

| Layer | Code | Contract |
|---|---|---|
| 1 Data | `dataset/`, `twin/`, `connectors/`, `datasets.py` | dataset connector `cases()` |
| 2 Software | `regtech/{textsim,dmetaphone,translit,screening,aml,typology,fraud}.py`, `configs/regtech.yaml` | typed outcomes with rule ids, component scores, txn ids |
| 3 ML | `regtech/{ml,train}.py` (depth-1 GBT, logistic, robust anomaly, optional LightGBM) | `MLTier.score(row)`; any external model plugs in |
| 4 AI | `integrations/`, `examples/agents/`, `POST /v1/regtech/*`, MCP `regtech_*` | tool output carries `evidence[]` |
| 5 Verification | `core/`, `POST /v1/verify/{domain}`, MCP `verify_decision` | verdict plus hash-chained audit |

## 3. Components

- **SDK** `nyaya_verify.sdk.Nyaya` (`verify`, `guard`), adapters `json`, `openai-tools`, `anthropic-tools`, `langgraph`, `narrative`, `native`, or custom `pkg.module:Class`.
- **REST `/v1`** with OpenAPI 3.1 (`GET /v1/openapi.json`, `docs/openapi.json`), typed stdlib client `NyayaClient`, API key, batch endpoint `/v1/verify/{domain}/batch`, audit retrieval `/v1/audit/{case_id}`, Prometheus `/metrics`, Docker image and compose file. Wire documents carry `schema_version`; changes inside `/v1` are additive only. **gRPC is not built.**
- **MCP server** (`nyaya mcp`, stdlib JSON-RPC, works with MCP SDK v1 and v2): tools `verify_decision`, `list_domains`, `list_rules`, `get_schema`, `audit_record`, plus `regtech_screen|aml|fraud`.
- **Plugin interface** (API 1): entry-point groups `nyaya_verify.adapters`, `.detectors`, `.packs`, `.sinks`, `.datasets`. A plugin that fails to import or declares a newer API version is skipped and reported (`nyaya plugins`, `GET /v1/plugins`), never taking the verifier down.
- **Pack tooling**: YAML packs, `nyaya pack lint | test | publish`, deploy by digest pin; `docs/NEW_DOMAIN.md`, `docs/PACKS.md`.
- **Audit**: HMAC-signed, hash-chained append-only log, single-writer per replica.
- **Feature store** (`features/`): catalogue of derived facts (`configs/features.yaml`), graph facts (`features/graph.py`).
- **Connectors**: `connectors/finsynth.py`, `connectors/fintwin.py` (reads a release directory or pulls from a running twin by URL), benchmark runner `python -m nyaya_verify.connectors.benchmark`, twin `vet()`.
- **Formal arm slot**: `ProofArm` interface; `AnttProofArm` encodes a case and argument as theorems checked by the antt kernel (certificate = statement digest + kernel build id). Optional; skips in CI when antt is not configured.

## 4. Performance (`results/platform-perf.md`, DGX Spark, 20 cores, Python 3.12, single process)

| Path | verifications/s | p50 ms | p99 ms |
|---|---|---|---|
| SDK in-process, no audit | 20,895 | 0.05 | 0.05 |
| SDK + signed hash-chained audit | 6,847 | 0.15 | 0.16 |
| REST, 1 client | 1,303 | 0.64 | 1.22 |
| REST, 8 concurrent clients | 937 | 4.43 | 7.44 |

The verifier is not the bottleneck (about 50 microseconds per decision, 100 more for the audit write). The stdlib HTTP server is GIL-bound and does not scale with clients; production throughput means replicas behind a load balancer, one audit chain per replica. An ASGI front end is possible, not needed for correctness. Cost versus an LLM judge: 0.09 ms per check on one core against about 2,300 judge input tokens per item (`experiments/cost_latency.py`, token count estimated at 4 characters per token).

## 5. Agent-framework integrations (status as run, `docs/ECOSYSTEM.md`)

| Framework | Path | What was actually exercised |
|---|---|---|
| LangGraph | native node + conditional edges, also REST | run end to end in tests, scripted LLM |
| OpenAI Agents SDK | MCP stdio | run end to end, scripted LLM |
| AutoGen AgentChat | `McpWorkbench` (needs `mcp<2`, own CI env) | run end to end, scripted LLM |
| CrewAI 1.15 | `crewai-tools` MCP adapter | run end to end, scripted LLM, own CI job |
| Claude Agent SDK 0.2.200 | MCP server in options | **run live with a real model** on the signed-in CLI: flawed first argument, `repair`, fix, `accept` (6 turns, no API key) |
| Claude Code plugin | MCP + 2 skills + `/verify` command | installed from the repo marketplace, `claude mcp list` Connected, 5 tools loaded, `list_domains` called |
| Nous Hermes Agent 0.19 | `mcp_servers` in `config.yaml` | `hermes mcp test` connects and discovers 5 tools; Hermes registry dispatches `verify_decision` (flawed `repair`, corrected `accept`); no LLM drove it |

"Scripted" means the model's replies are fixed; the framework runtime, tool plumbing, transport and verifier are real. Issue 80 (closed, PR 85, `results/live-llm-agents.md`): LangGraph, OpenAI Agents SDK and AutoGen were then also driven by a live model (Claude haiku via `claude -p`, 29 calls, 3 cases x 3 frameworks = 9 runs). The model called the verifier 9/9, never acted without a preceding accept (0/9), no harness errors. First verdicts: accept 3, reject 5, repair 1; the one repair was obeyed, and on all 5 rejects the model rewrote and resubmitted instead of handing off as instructed (safe ending, but not the prescribed behaviour). It re-verified an already accepted argument in 3/9 runs. This is a smoke test (zero bypass has a rule-of-three upper bound near 30%); adversarial prompts, other models and CrewAI/Hermes with an LLM are untested.

## 6. What the platform found about itself (fixes by use)

Running real data through the packs produced the gap list that drives research:

- **Coverage is the main failure, not detection** (`results/finsynth-v0.1-platform-eval.md`). On finsynth v0.1 the built-in packs can justify the gold decision in: screening 690 of 817 (47 disagree, 80 undecidable); AML 43 of 250 (200 undecidable); fraud 17 of 120 (103 undecidable). In the restricted view (cases the pack can decide), screening claims_country_match 37/37 and claims_dob_match 38/38, AML false_closure 4/4, false_escalation 10/10, missing_search 3/3, stale_kyc 3/3, wrong_typology 2/3, **wrong_scope 0/2**; six claim-level AML faults (wrong_amount, count_inflation, wrong_window, phantom_txn, counterparty_swap, overclaim_certainty) are not scorable because no feature checks raw transactions. AML decidable controls number only 38, so per-class recall is indicative.
- **Twin vetting** (`results/fintwin-vet.md`, oracle disagreements 0 of 866): AML pack agrees on 14 of 69 sampled schemes, cannot decide 52; screening undecidable blocks are common-name collisions (58 of 138), namesake different-country (60 of 100), namesake different-DOB (72 of 100); fraud `impossible_travel` fully decided once the connector reads the release's `geo/jurisdictions.csv` (about 200 countries against 20 built in) while `legit_travel`, `legit_large_purchase`, `account_takeover` stay undecidable (no payee or password-reset features in the schema). Weak fault classes honestly noted: `invents_alias` recall 0.45, `false_closure` 0.5.
- **Graph typology rules** (gap 47) were then added as facts plus rules (see Verification report section 7), with the caveats of issues 74 and 75: those results are **typology attribution given the scheme**, not detection.

Open `gap` issues: 24 compile-once misreads exceptions and cross-references on messy text; 27 language-only overclaim invisible (0/40 on finsynth AML, and 1/10 on fresh wording); 30 AML pack cannot justify 200/250; 31 claim-level AML faults uncheckable; 32 fraud undecidable on 103/120; 33 wrong_scope and alias/initial names; 47 graph-pattern typologies.

## 7. RegTech software and ML tiers (PRs 45, 58, 63)

Screening: Levenshtein, Jaro-Winkler, token-set, Soundex/Metaphone/Double Metaphone subset, transliteration. AML: structuring, pass-through, fan-in/out, velocity, profile mismatch, round trips, layering chains, PageRank, components, 14 typology candidates (benign clears only with a 0.2 margin over laundering candidates, else review). Fraud: velocity, amount, new device/country, impossible travel, shared-device rings. Evidence ids `RT-SCR`, `RT-AML`, `RT-FRD`, facts prefixed `rt_`; evidence is additive and never changes the verdict of a sound argument (tested).

**Evidence policy and SAML-D (PRs 86, 101).** A pack can now require software-layer evidence (`core/detectors/regtech.py`; an argument that ignores a strong regtech alert becomes a finding); PR 101 ships an `aml_regtech` pack. PR 86 corrected an any-alert inflation by scoring the matching scenario; PR 101 then replaced the whole-period protocol, which was not time-split, with a **leakage-free windowed protocol** (train 50%, validation 20%, test 30% by time; features, labels and rules per window; threshold frozen on validation). **Current SAML-D numbers (9.5M rows, test positive rate 0.53%):** rules P 1.8%, R 62.7%, PR-AUC 0.015; GBT P 9.7%, R 62.4%, PR-AUC 0.070; LightGBM P 31.8%, R 43.2%, PR-AUC 0.287. The earlier headline (LightGBM R 99.98%, AUC 0.955, and the matching-scenario table built on it) is **superseded and must not be cited**. Sensitivity of the rule layer to plus or minus 25% thresholds is small (recall 0.577 to 0.593). On the twin, 165 of 168 laundering schemes raise an alert and 38 of 168 benign look-alikes are falsely alerted. Reviewer caveats (issue 93): the expected-typology map and rules were written after seeing SAML-D, so SAML-D is no longer blind for them; evidence is trusted by its source label, so agent-submitted evidence needs provenance or fetch-by-verifier to count as a control; always report PR-AUC and alert-budget precision. These results concern the software and ML layers, not the verifier.

Chain results, scripted agents (`results/chain-*.md`):
| Release | Stage | Result |
|---|---|---|
| finsynth seed 11 | screening rules P 30.7% R 98.8%; rules+ML P 88.4% R 98.8% | regtech agent decision accuracy 95.6% vs naive 18.0% |
| finsynth seed 11 | AML rules P 63.3% R 100% | regtech agent accuracy 65.2%, naive threshold agent 88.4% |
| fintwin medium | screening rules+ML P 89.1% R 100% | regtech agent 97.1% |
| fintwin medium | AML rules+ML P 50.6% R 100% (decoys flagged about 95% by rules; the ML tier trained on finsynth learned its decoy shapes) | regtech agent 51.2%, naive 84.2%; typology correct on only 45 of 168 laundering schemes |
| LLM arm on twin (24 schemes, Claude via batched `claude -p`) | plain 16/24 decisions, 5/12 typologies; regtech evidence 17/24, 5/12 | verifier flagged 8 and 7 wrong decisions respectively |

Reading: the verifier correctly refuses wrong decisions, but the software and ML tiers do not separate the twin's decoys from laundering; the naive size-threshold agent beating the regtech agent on AML is a sign the features are not yet good enough, not a verifier result. All agents here are scripted except the 24-scheme LLM arm; one seed.

## 8. Verdict on the platform pillar

| Claim | Status |
|---|---|
| Plug-and-play SDK, REST, MCP, plugin interface, audit chain, Docker | **Delivered and tested** |
| Throughput | **Measured**: about 7k to 21k per second in-process, about 1k per second REST per replica |
| Works with the major agent frameworks | **Plumbing verified for 7 hosts; live model runs on Claude Agent SDK, LangGraph, OpenAI Agents, AutoGen (small sample, no bypass)**; CrewAI and Hermes not LLM-driven |
| Decides most real cases without human input | **No**: pack coverage is the limit (AML 43/250, fraud 17/120 on finsynth) |
| Software/ML tiers separate decoys from laundering | **No** on the twin (38 of 168 decoys alerted). On SAML-D with a time split, LightGBM reaches PR-AUC 0.287 at P 31.8%, R 43.2%; the earlier near-100% recall is superseded (issue 79) |
| gRPC | Not built |

## 9. Next (priority order, detail in report 04)
1. Close pack coverage: claim-level transaction features (gap 31), payee/reset data for fraud (32), ownership graph (47), policy-prose compile on real documents (24).
2. Larger and adversarial live-model runs (pressure to skip the verifier, reject hand-off behaviour), CrewAI and Hermes driven by an LLM.
3. Replace "scripted agent" results with LLM agents everywhere they are quoted, or label them.
4. ASGI front end if a latency-bound integrator appears; gRPC on demand.
