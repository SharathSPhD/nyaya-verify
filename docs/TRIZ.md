# TRIZ resolution of design contradictions

Grounded in the triz-engine knowledge base (`data/triz-matrix.json`, 39x39 matrix,
40 principles). Parameter mapping uses the engine's software equivalents.

| # | Contradiction | Improving -> worsening (TRIZ params) | Matrix principles | Chosen resolution | Resolves? |
|---|---|---|---|---|---|
| C1 | Fault recall vs analyst workload | 28 Measurement accuracy -> 39 Productivity | 10, 34, 28, 32 | **34 Discarding & recovering + 32 Colour changes**: every finding is *typed* (hetvabhasa class = colour) and routed by config. Repairable faults (asiddha, kalatita, vyapyatva) go back to the agent as typed feedback for regeneration; only residual or genuinely ambiguous faults (satpratipaksha, badhita) reach analysts. Recall rises; human workload is measured on residuals only. | Eliminates |
| C2 | Structured verifiable contract vs agent flexibility | 28 -> 35 Adaptability; 37 Detectability -> 35 | 13, 35, 2; 1, 15 | **2 Taking out + 1 Segmentation + 13 Other way around**: take out only the load-bearing part. The contract is a minimal *claim graph* (atomic claims, each with evidence refs and rule refs); narrative stays free text. Agents that cannot emit it go through an extractor adapter (verifier side does the structuring). | Eliminates |
| C3 | Verification rigour vs latency/cost | 28 -> 9 Speed; 28 -> 19 Energy | 28, 13, 32, 24; 3, 6, 32 | **3 Local quality + 24 Intermediary + 28 Mechanics substitution**: tiered cascade. Tier 1 = deterministic symbolic checks for every case (O(claims), no LLM). Tier 2 = tarka counterfactual / solver checks only when a risk tier or tier-1 uncertainty gate fires. Gates are config. | Eliminates for the common case; residual cost bounded by gate rate |
| C4 | Ground-truth control vs realism (physical: data must be controlled AND natural) | Separation | system level + time | **Separation at system level**: realistic world generation is separate from fault injection (mutation operators on otherwise-gold arguments, as in mutation testing), with matched clean controls. **Separation in time**: phase 1 seeded faults; phase 2 natural faults from a real LLM agent, audited on a sample, with a seeded-vs-natural transfer statistic. | Eliminates by separation |
| C5 | One common core vs domain precision | 35 Adaptability -> 28; 35 -> 36 Complexity | 35, 5, 1, 10; 15, 29, 37, 28 | **1 Segmentation + 15 Dynamics + 35 Parameter changes + 10 Preliminary action**: hexagonal core holds only Nyaya logic (argument graph, pramana typing, generic hetvabhasa detectors). Domain precision lives in *domain packs*: YAML vyapti rules, evidence schemas, precedence, thresholds, fault generators, registered via a plugin registry. Rules are compiled/validated ahead of time. | Eliminates |

IFR (ideal final result): the agent's own argument proves or disproves itself against the
institution's policy and the case record, with no extra human effort and no extra model calls
in the common case. The tier-1 symbolic check over a claim graph is the closest we get to it.

## Round 2 (2026-12-19): the verifier ties the baselines

The fix round showed Nyaya matches a rule-trace and an Opus judge on per-argument detection. TRIZ pass on that
(engine matrix lookups 27x36 -> 13, 35, 1; 28x32 -> 6, 35, 25, 18; 35x27 -> 35, 13, 8, 24).

| # | Contradiction | Resolution | Built |
|---|---|---|---|
| C6 | The verifier must equal a plain rule engine (to be sound) yet differ from it (to add value). Physical contradiction. | **Separation by system level + 13 Other way around**: at the level of one argument against given rules, Nyaya and a rule engine are the same machine. At the level of the rules themselves they differ, because a rule engine takes the rules as true. Test the vyapti against outcome history (upadhi, Gangesa's test) instead of only testing the argument against the vyapti. | `core/upadhi.py`, detector `upadhi` (tier 3), `synth/vyapti_study.py` |
| C7 | Certifying 98% needs about 190 independent scenarios, but hand-writing scenarios is slow and co-designed with the detectors. | **1 Segmentation + 24 Intermediary + 25 Self-service**: the scenario (template) is the unit; an LLM that never sees the verifier authors templates as data; a generic sampler turns any template into worlds. Dev slice for fixing, frozen verifier, held-out slice for the claim. | `synth/templates.py`, `experiments/author_templates.py`, `experiments/certify.py` |
| C8 | Operators the project designed cannot reveal faults the project did not imagine. | **13 Other way around + 24 Intermediary**: an independent red team (blind to checkers and taxonomy) invents flaws, a jury labels them, escapes are mapped back to the taxonomy. | `experiments/redteam.py` |

## Round 4 (2026-12-19): platform hardening

| # | Contradiction | Resolution | Built |
|---|---|---|---|
| C9 | A stable integration contract vs a taxonomy that keeps evolving. | **15 Dynamics + 10 Preliminary action**: versioned schema, tolerant reader (any `1.x`), additions optional only; schemas exported as artefacts integrators pin. | `schema.py`, `schema_version` fields |
| C10 | Strict verification vs low-friction adoption (every agent stack emits a different shape). | **24 Intermediary + 6 Universality**: one tool (`submit_argument`) and thin adapters per stack; the agent is not changed. | `adapters/frameworks.py`, `integrations/langgraph.py` |
| C11 | Complete audit evidence vs no customer data in logs. | **2 Taking out + 1 Segmentation**: log digests and decisions, keep payloads in the bank's store; hash chain proves integrity without holding data. | `audit.py` |
| C12 | LLM convenience for authoring rules vs determinism in verification. | **10 Preliminary action**: the LLM runs once at authoring time, output is linted and frozen as YAML. | `packtools.compile_policy` |
