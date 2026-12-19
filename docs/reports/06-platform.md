# Platform report (cross-cutting product)

Status as of 2026-12-19, `main` at 7aa02cc. Numbers are copied from result files named beside them. The platform is the product that wires the five layers together; it is not itself a layer. Layer results are in reports 01 to 05. Layers: [README](README.md).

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

## 5. Agent-framework integrations
Seven hosts are wired through MCP, REST or an in-process node; status and live-model runs are in report 04.

## 6. Where layer results live
Software and rules: report 02. ML: report 03. Agents and framework runs: report 04. Pack coverage and verifier results: report 05. The platform only carries them: connectors read datasets, tools return evidence, the verifier route returns verdicts, and the audit chain records them.

## 7. Verdict on the platform

| Claim | Status |
|---|---|
| Plug-and-play SDK, REST, MCP, plugin interface, audit chain, Docker | **Delivered and tested** |
| Throughput | **Measured**: about 7k to 21k per second in-process, about 1k per second REST per replica |
| gRPC | Not built |

## 8. Next (detail in report 07)
1. Close pack coverage: claim-level transaction features (gap 31), payee/reset data for fraud (32), ownership graph (47), policy-prose compile on real documents (24).
2. Larger and adversarial live-model runs (pressure to skip the verifier, reject hand-off behaviour), CrewAI and Hermes driven by an LLM.
3. Replace "scripted agent" results with LLM agents everywhere they are quoted, or label them.
4. ASGI front end if a latency-bound integrator appears; gRPC on demand.
