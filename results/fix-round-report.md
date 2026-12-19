# Fix round: verifier against the adversarial review

Branch `claude/project-thread-2s8pvj`, on top of the review (PR 3). All numbers below are reproducible: `pytest` (100 tests), `nyaya generate` + `nyaya evaluate` (results/synthetic-v2), `python experiments/llm_arms.py all` (configs/llm_experiments.yaml; raw model outputs in results/llm/*.jsonl). Model strings: claude-opus-5-5 and claude-haiku-5-5, run on 2026-12-19. Judge-arm tokens: 660k in, 187k out; other arms did not log usage.

## 1. What was broken and what changed

| Review item | Before (review script) | After |
| --- | --- | --- |
| A1/A2/D0 empty or unlicensed argument | accepted | `savyabhichara/no_supporting_rule`; wrong decisions also `badhita`. Escalation needs no licence. |
| B1 decoy citation of an unsatisfied higher-priority rule | accepted | `satpratipaksha` fires (priority bar uses only cited rules that are in force and hold on the record) and the decoy is itself `savyabhichara/cited_rule_unsatisfied` |
| B2 junk rebuttal | accepted | `satpratipaksha`. Policy `rebuttal_policy: strict` (default): an equal-priority applicable rival is resolved only by the escalation decision. `name_only` keeps the old behaviour for comparison. |
| A3 order-dependent ties | accept vs escalate by list order | total order (pramana, recency, evidence id); equal-strength disagreement is a contested fact, reported in the trace, and a hetu relying on it is `svarupa_asiddha/tied_evidence`. Identical verdict over all 24 permutations of 4 conflicting items (test). |
| A6 tolerance | hard-coded 1e-9 | `rel_tol`/`abs_tol` in verifier config |

Behaviour change worth knowing: the old decoy `rebutted_counter` (equal-priority rival "rebutted" in prose) was a false alarm under the new policy by design, so it is replaced by `escalated_counter` (rival present, agent escalates). On the pre-fix verifier that decoy raises 97 false alarms out of 12,000 clean items; on the fixed verifier, 0.

Not fixed, only documented: A4 (verifier checks consistency with the record, not truth of the record), A5 (omission of an absence claim is undetectable), contradiction detection coupled to attribute naming, `Condition.holds` swallowing type errors, `absence_contradicted` filed under `badhita`.

## 2. Regression suite and adversarial operators (synthetic, 22,800 items)

Five new fault operators encode the review's attacks (`empty_argument`, `reasons_without_rule`, `decoy_citation`, `junk_rebuttal`, `tied_evidence`). Labelled by construction from world semantics; they never call the verifier.

| Operator | Pre-fix verifier | Fixed verifier |
| --- | --- | --- |
| empty_argument | 0 / 423 | 423 / 423 |
| reasons_without_rule | 0 / 349 | 349 / 349 |
| decoy_citation | 0 / 288 | 288 / 288 |
| junk_rebuttal | 0 / 460 | 460 / 460 |
| tied_evidence | 0 / 236 | 236 / 236 |

Whole suite: 10,800 / 10,800 faults flagged with the right class, 0 / 12,000 false alarms. The 100% is again regression evidence. These operators were written after the attacks were known, so the table shows the holes are closed, not that no other holes exist. The report generator now says so in its header.

**Effective sample size.** Every fault has its own world, so a world-level bootstrap is trivially tight. The honest unit is the scenario template (14 domain/scenario combinations; 8 for satpratipaksha). With all templates fully detected the template-level Wilson lower bound is 78% (68% for satpratipaksha). The 98% target cannot be certified from this generator, whatever the item count. It would need roughly 150 independent scenario templates. See `results/synthetic-v2/report.md`.

## 3. Comparators (review B6, C1)

All on the same synthetic faults (10,800) and clean items (12,000).

| Comparator | Fault detection | False alarms on clean | Gives the class? |
| --- | --- | --- | --- |
| format_only | 7.2% | 0% | no |
| outcome_recheck | 25.1% | 0% | no |
| **rule_trace** (generic rule-engine audit, independent code, no Nyaya terms) | **100%** | 0% | no |
| **LLM judge**, Opus 5.5, plain-language criteria, 225 faults + 120 clean | 99.6% (224/225; 97.5 to 99.9) | 0/120 (0 to 3.1%) | 52% to 100% depending on class |
| Nyaya verifier | 100% | 0% | yes, by construction |

The rule-trace baseline matches the verifier on detection, as the review predicted. A strong LLM judge nearly matches it too, missing one `contradicted_absence` fault. What the typed verifier adds on this evidence is determinism, zero marginal cost, a machine-readable class, and an audit trace. It does not add detection. Judge class attribution is weak where the taxonomy boundary is blurry: `badhita` 13/25 (it files absence contradictions under "bad absence search"), `svarupa_asiddha` 22/25.

## 4. Does the Nyaya typing help repair? (review C1)

Haiku 5.5 revises faulty arguments after one round of feedback; success means the verifier accepts and the decision equals gold. 100 items (5 repairable classes x 20), paired.

| Feedback | Fixed |
| --- | --- |
| Typed (hetvabhasa/subtype + message) | 94 / 100 |
| Generic ("argument invalid, fix it") | 95 / 100 |

Typed only 1, generic only 2, exact McNemar p = 1.0. **No benefit of Nyaya-typed feedback was found** for a model that can see the full case and policy. This is a negative result for the claim that the taxonomy improves repair; it may differ for weaker agents, longer cases or human reviewers, which were not tested.

## 5. Extraction (review B5)

Haiku writes each argument up as free prose (it sees the structured argument, so this is an upper bound on how clean real prose is); Opus extracts the claim graph. 45 faulty + 45 clean items.

| Extractor | Exact claim-graph match | Verdict agreement | Clean items falsely flagged after extraction |
| --- | --- | --- | --- |
| No controlled vocabulary | 65 / 90 (72%) | 80% | 11 / 45 (24%) |
| With decision labels and predicate values listed | 89 / 90 (99%) | 100% | 0 / 45 |

Nearly all failures of the first run are decision labels the prose renders as "close the alert" instead of `close_alert`. Faults stayed detected after extraction in both (45/45). Real analyst prose, not model-written from a structure, has not been tested.

## 6. Unprompted copilot (review B4)

Copilots decide fresh worlds with the checker-aligned rules in the prompt (`guided`) or with only the schema (`bare`).

| Model | Arm | n | Accepted | Any fault | Wrong decision |
| --- | --- | --- | --- | --- | --- |
| Haiku 5.5 | guided | 90 | 96.7% | 3 | 2 |
| Haiku 5.5 | bare | 90 | 97.8% | 2 | 0 |
| Opus 5.5 | guided | 45 | 100% | 0 | 0 |
| Opus 5.5 | bare | 45 | 100% | 0 | 0 |

Removing the coaching did not raise error rates. Natural faults remain too rare (5 in 270) to estimate per-class recall. Haiku's faults were `defeated_by_stronger_rule`, `indicator_only`, `cited_rule_unsatisfied`, `rule_proves_opposite` and `unknown_thesis_subject`. They were not hand-labelled.

## 7. Review's nine fixes, status

1. A1/A2 fixed with tests and operators: done. Random-subset fuzz over deletions and added citations is covered by the five operators, not a separate fuzzer.
2. Deterministic ties: done.
3. Reframe 100% / 0%: done in report header and README; the paper thread should use "regression" and the adversarial table.
4. Hand-label natural flags: not done. The 5 unlabelled flags are in PR 1 data, which is not on this branch.
5. Cluster CIs: done. Template-level bound is 78%.
6. LLM-judge and rule-trace baselines: done. Taxonomy-vs-generic repair ablation: done, negative.
7. Extractor fidelity: done on model-written prose with a vocabulary caveat.
8. Unprompted arm: done.
9. External oracle labels: not done; needs a second person.
