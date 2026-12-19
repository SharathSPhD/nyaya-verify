# nyaya-verify

A Navya-Nyaya argument verifier for agentic financial-crime work: sanctions screening, AML alert
investigation and SAR drafting, and fraud decisions. Domain agents or copilots emit a five-member
argument (thesis, reason, rule, application, conclusion). The verifier checks every member against
the case record and a versioned policy store, and returns typed **hetvabhasa** findings that drive
a repair loop or a human escalation. It is deterministic: no model sits inside the verifier.

See [docs/SPEC.md](docs/SPEC.md) for requirements and [docs/TRIZ.md](docs/TRIZ.md) for the design
contradictions and how they were resolved.

## Plug-and-play (v0.2)

```python
from nyaya_verify.sdk import Nyaya
v = Nyaya().verify("aml", case, agent_output, adapter="openai-tools")   # accept | repair | escalate | reject
```

SDK, versioned JSON schemas, REST service + Docker, adapters (OpenAI-style, Claude Agent SDK /
Messages, LangGraph, plain JSON), pack lint / test / compile-once, hash-chained audit export, Prometheus
metrics. Start at [docs/QUICKSTART.md](docs/QUICKSTART.md); then [INTEGRATION](docs/INTEGRATION.md),
[PACKS](docs/PACKS.md), [AUDIT](docs/AUDIT.md). One runnable example per domain: `examples/run.py`.

## RegTech modules (software + ML tiers)

Deterministic screening (fuzzy/phonetic/transliteration), AML monitoring (rules + graph) and fraud engines,
one ML model per module, exposed as REST (`/v1/regtech/*`) and MCP tools whose outputs are evidence for the
agent before verification. Process map: [docs/PROCESS_MAP.md](docs/PROCESS_MAP.md); method survey:
[docs/REGTECH_RESEARCH.md](docs/REGTECH_RESEARCH.md); train with `nyaya regtech --out models/regtech`.

## Platform shape

```
domain agent / copilot ──► adapter ──► Argument ──► Verifier core ──► Trace (findings, verdict)
  (Claude, rules engine,    (native,                 9 hetvabhasa          │
   your own model)           narrative,              detectors + tarka     ▼
                             claude-extractor,                       repair loop ─► agent.revise
                             pkg.mod:Class)                          or human escalation
                    ▲
   shared FeatureStore (configs/features.yaml) ──► evidence for every domain pack
```

- **Core** (`core/`): model, fact resolution with sublation (badha), rules, detectors, routing.
  Imports nothing from outer layers (enforced by `tests/test_architecture.py`).
- **Domain packs** (`configs/packs/*.yaml`): predicates, decisions, pramana precedence, absence
  standards and versioned rules. Adding a domain is a YAML file plus, optionally, a world generator.
- **Feature store** (`configs/features.yaml`): one catalogue of features reused across domains;
  `nyaya features` prints the reuse report. Packs that cite an unknown feature fail at load.
- **Adapters**: `native` (structured JSON), `narrative` (tagged prose), `claude-extractor`, or any
  dotted path. **Agents** implement `decide(case)` and `revise(case, argument, findings)`.
- **Platform** (`platform/service.py`, `configs/platform.yaml`): registry of domains, agents and
  adapters, the repair loop, and a small HTTP endpoint (`POST /verify/{domain}`, `GET /domains`).

## Quickstart

```bash
pip install -e ".[dev]"            # add ,llm for the Claude copilot
pytest -q
nyaya generate --out runs/full/data.jsonl         # seeded-fault benchmark (configs/experiment.yaml)
nyaya evaluate --data runs/full/data.jsonl --out runs/full   # report.md + metrics.json
nyaya serve --port 8080                            # REST service (see docs/QUICKSTART.md)
nyaya run-agent --agent aml-claude --n 50 --out runs/live/aml.jsonl   # live Claude copilot
```

The Claude copilot reads its key from the environment (`ANTHROPIC_API_KEY`, or
`MA_ANTHROPIC_API_KEY[_OVERRIDE]`). No key is stored in this repository.

## Results so far

[results/synthetic-v1-report.md](results/synthetic-v1-report.md): 10,800 seeded faults and 12,000
clean items over 3 domains × 9 classes. Every class reaches 100% recall on this regression suite (co-designed with the detectors; see results/fix-round-report.md for what it does and does not show) (Wilson 95% lower bound
99.7% pooled, 99.1% per domain), with 0% false alarms on matched controls and decoys. A shadow rules
engine that rechecks only the outcome catches 25.1%.

**Read this as a ceiling, not as evidence of transfer.** The operators and detectors were written
against the same specification, so the synthetic set confirms the implementation and the necessity
of each detector (the ablation is diagonal), not real-world recall. The next measurements are real
Claude copilot outputs and harder operators; see `docs/SPEC.md` §11.


## Pivot round (2026-12-19)

See `results/pivot-round-report.md`. Short version: 98% per-class recall is certified at the template level on 520 independently authored held-out policies; Nyaya's measurable advantage over a rule-trace and an LLM judge is testing the *rules* against history (upadhi), not checking a single argument, where an Opus judge is as good. Independent templates live in `templates/`, harnesses in `experiments/`.

## Formal-proof arm (antt)
`nyaya_verify.formal` checks an argument by having the AnTT proof-assistant kernel accept one theorem per audit, and registers as a core `ProofArm` (`proof_arms: ["nyaya_verify.formal.proof:AnttProofArm"]`, needs `ANTT_BIN`, `ANTT_LIB`). Ties Nyaya on detection, loses on rule audits against noisy history. See `results/formal/formal-arm-report.md`.
