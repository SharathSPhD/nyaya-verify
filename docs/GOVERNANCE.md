# Governance: licensing, AI governance and model risk (public core)

Not legal advice. The EU AI Act, NIST AI RMF, ISO/IEC 42001 and model-risk (SR 26-2, formerly SR 11-7) mappings below are a starting point written from background knowledge; check them against primary texts before a customer or regulator relies on them. Dependency licences: `docs/THIRD_PARTY.md`.

## 1. Licensing
Code is MIT (`LICENSE`, `NOTICE`). Required dependencies are MIT. CI blocks copyleft and non-commercial licences in the installed tree, committed weights, wheels, keys, tool state, files over 20 MB and secret patterns (`scripts/governance_check.py`). Report vulnerabilities as described in `SECURITY.md`.

## 2. Data
The repository holds no real personal or transaction data and ships no datasets. Test cases are synthetic. A deployer who connects real data owns lawful basis, minimisation and retention. The audit log stores digests by default so payloads stay in the deployer's store.

## 3. AI governance
- **Role.** The verifier checks agent outputs. It does not make the underlying decision; it accepts, sends back for repair, escalates or rejects.
- **Human oversight.** `Verification.needs_human` is true for escalate and reject, and `guard(on_escalate=...)` routes to a human queue. A claim that cannot be extracted has no certificate and escalates. The software never files reports or blocks customers by itself.
- **Audit trail.** Hash-chained, optionally HMAC-signed JSONL records with case, argument, verdict, findings, rule versions in force, pack and config digests and engine version. Replay reproduces the verdict (`docs/AUDIT.md`).
- **Determinism.** The verifier is deterministic, so a verdict can be re-derived and challenged.

## 4. Model card: Nyaya verifier
| Field | Statement |
|---|---|
| Intended use | check agent outputs in screening, AML narratives and fraud against policy and case evidence |
| Out of scope | detecting crime, autonomous filing, customer-facing decisions |
| Evidence | seeded-fault tests on synthetic data and live agent runs on synthetic cases; recall figures describe those only |
| Limits | not validated on production data; same-generator faults flatter recall; independent validation by a separate function has not been done |
| Oversight | escalations and rejections go to a human |

## 5. Framework mapping
| Framework | Control | Where | Gap |
|---|---|---|---|
| EU AI Act Art. 9, 15 | risk testing, accuracy and robustness | tests and fault-based evaluation | no formal risk register |
| Art. 12 logging | tamper-evident audit | `docs/AUDIT.md` | retention is the deployer's job |
| Art. 14 human oversight | escalate and reject to a human | SDK | oversight tooling is the deployer's |
| Art. 11, Annex IV documentation | specs and this file | `docs/SPEC.md` | no Annex IV pack |
| NIST AI RMF | Govern, Map, Measure, Manage | this file, tests, versioned releases | no named owner or review cadence |
| ISO/IEC 42001 | AI policy, lifecycle, supplier controls | this file, THIRD_PARTY | no management system or certification |
| SR 26-2 (replaced SR 11-7) / PRA SS1/23 | development documentation, validation, monitoring | `docs/SPEC.md` | independent validation and a deployer monitoring plan are needed |

## 6. Before commercial use
Validate on data you are licensed to use commercially; do not present synthetic-data results as real-world performance; name a model owner and change log; set up drift and override monitoring; obtain independent validation; have counsel review patents and regulator-facing claims; keep a software bill of materials with each release.

## 7. Repository settings (owner)
Secret scanning, push protection, Dependabot alerts and private vulnerability reporting enabled; the `governance` workflow required for merge.
