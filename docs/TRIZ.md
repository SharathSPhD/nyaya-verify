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
