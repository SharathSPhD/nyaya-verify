# Independent adversarial review of nyaya-verify

Reviewer stance: skeptical peer reviewer, no involvement in the build. Scope: `main` at 6503622, PR 1 (live Claude rounds v1 to v3, branch `claude/project-thread-1oam1k` at 6eef20c), `docs/SPEC.md`, results reports. The paper draft had not appeared in the repo at review time; it needs its own pass (see section 6).

Reproduction: `python review/attacks_screening.py` and `python review/attacks_tie.py` (output saved in `review/attacks_output.txt`). All counterexamples below use the shipped screening pack and the unmodified verifier. I ran the existing suite on the PR branch: 93 passed.

## Verdict

The engineering is clean and the honesty notes in the reports are good. But the headline claim, "100% recall per class, 0% false alarms, 98% target met", does not support the conclusion the project wants (that a Navya Nyaya layer reliably verifies fincrime agent reasoning). Reasons, in order of weight: the verifier has at least five concrete soundness holes that the benchmark cannot see; the benchmark and oracle are circular by construction; the statistics treat pseudo-replicates as independent samples; and no experiment tests the part of the pipeline that is hard in practice (free-text to claim graph). I would not accept the strength of the current claims. Several can be fixed cheaply.

## Severity key

- **Critical**: invalidates a headline claim or lets a wrong decision through.
- **Major**: materially weakens the evidence; needs a fix or an explicit limitation in the paper.
- **Minor**: should be fixed or stated.

---

## A. Verifier soundness (counterexamples I built)

### A1. Critical: an argument with no cited rule and no reasons is accepted, even when the decision is wrong

Case: customer has `id_number_match=True` (rule SCR-ID-MATCH, priority 3, says `match`, so the right action is `block_and_report`). Argument: thesis `non_match`, decision `clear`, `hetu=[]`, `udaharana=[]`. Result: **accept, no findings** (`A1`). Same with bogus-but-true reasons and no rule (`A2`), and a "match" claimed with no rule when nothing decisive holds (`D0`).

Cause: every logical detector keys off `cited_rules` / `supporting_rules`. With none cited, `savyabhichara` returns silently (`ctx.cited_rules` empty), `badhita`'s `cited_max` is None so the stronger-rule check is skipped, and `satpratipaksha` returns when `max_supporting_priority` is None. `viruddha` only checks that decision matches thesis, not that the thesis is licensed. No detector requires a thesis to be supported by at least one in-force vyapti that the record satisfies.

Why the benchmark missed it: no operator deletes the udaharana or hetu. The `format_only` baseline would flag this item while the verifier does not, which is the reverse of the report's "format_only 0% detection" line. The 0.0% there is an artefact of the operators never producing a missing member.

Fix: add a detector (or extend `savyabhichara`) so that an argument citing no vyapti that supports the thesis, or whose cited supporting vyaptis are not all satisfied, is a fault. Add a no-support operator and a fuzz test.

### A2. Critical: priority and rebuttal gaming defeats `satpratipaksha` and `badhita`

- **Decoy rule (B1).** Thesis `non_match` via SCR-NAME-WEAK (priority 2) while rival SCR-ALIAS-MATCH (priority 2) holds. Alone this is flagged `satpratipaksha` (B0). Add SCR-ID-MISMATCH (priority 3) to the citations although its conditions are not satisfied: **accept, no findings**. Cause: `savyabhichara` passes if *any* cited vyapti is satisfied, while `max_supporting_priority` and `cited_max` take the maximum over *all* cited supporting rules, so an unsatisfied high-priority citation raises the bar that `satpratipaksha` (needs equality) and `badhita` (needs strictly greater) compare against. An agent, or a Claude copilot optimising to pass, can bypass both by adding one inflated citation.
- **Junk rebuttal (B2).** `satpratipaksha` is cleared by any rebuttal naming the rival rule (`ctx.rebutted` checks only `rule_id`). The `reason` field is never inspected. A rebuttal with reason "x" passes. The spec says the rebuttal must show the rival is defeated; the implementation checks only that it was mentioned.

Fix: require all cited vyaptis to hold; compute priority comparisons over rules that actually hold and support the thesis; validate rebuttals (the rival must be non-applicable or lower priority on the record, or the decision must be the escalation decision).

### A3. Major: verdict depends on evidence order when pramana and time tie

Two same-pramana, same-timestamp pieces of evidence that disagree (E0 `id_number_match=True`, E1 `False`). With the list order `[E0, E1]` the verdict is **accept**; with `[E1, E0]` it is **escalate** (`badhita`, `satpratipaksha`). `resolve_record` sorts with a stable sort on a key that ties, so list order decides. REQ-F1 says ties break by latest `observed_at`, which says nothing when equal. The audit trace would not even record that a coin flip occurred. Also the oracle and verifier agree on this only because both inherit the same behaviour.

Fix: define a total order (for example, evidence id) and report a `tie` sublation as an explicit finding or escalation.

### A4. Major: the verifier checks consistency with the case record and policy, not truth

By design (the spec does not claim otherwise, but the paper must say so): fabricated or wrong evidence in the case record passes. Absence is established by a search record whose `variants_checked`, `sources` and window are self-reported fields, and the record has no field for what the search found. Contradiction is detected only if some evidence happens to store the hit under an attribute named exactly like the pratiyogin (`badhita/absence_contradicted` reads `record.value(subject, a.pratiyogin)`). A hit stored under any other attribute name is invisible. This is a naming coupling between the generator and the detector, not a property of absence reasoning.

### A5. Major: omission is undetectable

Nothing requires an absence claim where the decision depends on one (E0 accepts `clear` with no absence claim). `escalate_decision` is accepted for any thesis, so an agent that always escalates is never faulted by `viruddha` (that is correct for safety but means the verifier gives no information about usefulness). Document both.

### A6. Minor

- `Condition.holds` swallows `TypeError` and returns False, so a string-typed fact fails conditions silently rather than raising a data-quality finding.
- `same()` uses `isclose` with 1e-9 tolerance, so a reason that rounds the evidence value (0.9199 stated as 0.92) is a `fabricated_value` fault. That may be right, but threshold-adjacent rounding is exactly where fincrime reasoning lives; make the tolerance a config value.
- `absence_contradicted` runs inside the `badhita` class although it is a different phenomenon; the class label then hides what happened.

---

## B. Evaluation design and validity

### B1. Critical: the benchmark is circular; "100% recall, 0% false alarms" is a unit test, not evidence

- The gold argument is built by evaluating the same rules, using the same `resolve_record`, the same condition semantics and the same decision table that the detectors use. REQ-D12 says "no false alarms by construction". So 0% false alarms on 10,800 controls and 1,200 decoys is guaranteed, not measured.
- The fault operators were written to violate exactly the invariants the detectors check. The project's own pivot log shows the loop: operator bugs were found because the verifier did *not* flag them, and operators were fixed until it did. Recall of 100% after that fix is the fixed point of a co-design process.
- The independent oracle (v3) was written by the same author against the same spec, and the report states its first draft agreed with only 231 of 907 `badhita` labels until clauses were added "from SPEC section 5". So the oracle was tuned toward the operators' labels. The report is candid about this; the abstract and any headline should be too.
- All 10,800 faulty items come from a few scenario templates per domain (6, 5 and 4 scenario types in `configs/experiment.yaml`) with discrete thresholds. The verifier-versus-`outcome_recheck` comparison (100% vs 25.1%) is determined by construction: operators were chosen to keep the final decision correct while breaking the reasoning, which is exactly the set an outcome check cannot see. It is a sound demonstration that reasoning checks add information beyond outcome checks, but not a measure of detection.

Recommendation: treat the synthetic benchmark as a regression suite. Do not report its recall as a result without an adversarial counterpart (A1 to A3 show how quickly one is found).

### B2. Major: statistical dependence is ignored

- Intervals treat n=1,200 per class as independent. Items are mutations of a few thousand worlds drawn from about 15 scenario templates, with matched controls sharing worlds. The effective sample size is far smaller than 1,200; Wilson `[99.7%, 100%]` is overconfident. Use a cluster bootstrap over worlds or scenario templates.
- Live rounds: "122/122" and "148 to 159 per class" are model-generated edits of the same pool of worlds, filtered afterwards by the oracle. Zero misses at n=150 gives a Wilson lower bound of 97.5%, which the report correctly says is under 98%. But it is a lower bound for *this generator*, not for deployment.
- Selection: recall is conditioned on oracle confirmation, and 189 `satpratipaksha` requests (91 + 98, per the v3 report) were impossible and dropped. If the dropped worlds are the harder ones, the retained subset is easier. Report the full denominator.
- `McNemar p=0` is a rounding display of a tiny p-value; report the exact value or "< 1e-300".

### B3. Major: natural faults are scarce and unscored; precision on natural data is unmeasured

- Opus: 0 natural faults in 239 cases. Haiku on hardened worlds: 15 of 150 first-pass non-accepts, but only 10 oracle-confirmed. The other 5 flagged cases (in `viruddha`, `svarupa_asiddha`, `savyabhichara`, which the oracle does not cover) have no verified label. If they are false alarms, natural precision is about 67%; if true, unknown. Either way the report's "0 false alarms" claim excludes exactly the classes where it cannot check. That is 5 of 15 flagged cases of unknown status; they should be hand-labelled.
- 10 natural faults across 2 classes is not an estimate of recall for any class.
- 138 Claude-authored faults: 16 did not produce the intended class and were dropped from recall. Authored faults are produced by an LLM told the target class and shown the verifier's vocabulary, so detection of them tests whether Claude can follow instructions, not natural error.

### B4. Major: agent prompts leak the verifier's spec

The copilot contract (`adapters/claude.py`) tells the agent: "state every condition of each cited rule as a hetu; if an opposing rule of equal priority holds, either rebut it with a reason or use the escalation decision". The agent is being coached to satisfy the checker, so low natural fault rates from Opus say little about unprompted reasoning. Run one arm without the checker-aligned instructions, and one with narrative output through the extractor.

### B5. Major: the extraction step, the hard part, is untested

All reported agents emit the contract JSON directly. Real copilots emit prose. The narrative adapter is a rule-based stub and the LLM extractor has no reported accuracy. Every verification claim is conditional on the claim graph faithfully representing the agent's reasoning, and the agent also supplies `evidence_refs`. Measure extraction fidelity (human-labelled sample) before claiming verification of agent reasoning.

### B6. Major: only one comparator class; no learned or LLM baseline

REQ-E3 promises an LLM-judge baseline when an API is configured. API access exists, and none is reported. A fair comparison is: (a) outcome recheck, (b) an LLM judge given the policy and record, (c) a plain rule-engine trace check that re-evaluates cited rules against the record with no Nyaya vocabulary. (c) would likely match the verifier on most classes: see novelty below.

### B7. Minor

- Per-class recall is "class present among flagged classes", not exact attribution. The report gives exact attribution separately, good, but the objective is met on the weaker definition.
- The 5% false-alarm ceiling is flagged as assumed and never confirmed with the user.
- All three packs were written by the same author, rules are small (five to eight each), with equal-priority conflicts rare, so "common core across domains" is shown for three packs of the same shape.

---

## C. Novelty and contribution

### C1. Major: the hetvabhasa taxonomy may be a relabelling of rule-trace checks

Each detector reduces to: entity exists, evidence exists, value matches evidence, rule exists, rule in force, source precedence, rule priority, rule conditions, search adequacy. These are the standard checks of a rule-engine audit log (provenance, versioning, effective dating, conflict resolution by priority and source authority, evidence sufficiency). The paper has to show what Nyaya adds that "check the cited derivation against the policy engine" does not: for example, that the taxonomy gives better repair messages, better routing, or better human review. That is testable (repair-loop success by finding type versus generic "invalid argument" feedback) and the repair-loop data in v3 (6 of 7 repaired) could be the start of that ablation, but no ablation exists. Also the project's own prior result (pramana: Nyaya fine-tuning gave no gain on vyapti probes) shows that the benefit, if any, is in the checker, not the framework; the paper should say what is Nyaya-specific, and what is generic.

### C2. Minor: related work is thin in the spec

Argumentation frameworks, proof-carrying code, structured argument assurance cases, XAI faithfulness checks, process verification for LLM agents, and rule-based explanation auditing in regulated finance each address "verify a stated justification against a policy and a record". A novelty claim needs those baselines named.

---

## D. Process and reproducibility

- Results of live runs depend on model names and effort settings, and cached raw JSONL is in the repo (good). Record the model version strings and date, and pin the prompt text in the results files.
- The results use `results/live/*.jsonl` produced by scripts that call the platform, but the oracle is imported by the evaluation; a leaked-label test (operator class names must not be visible to the verifier) would be cheap.
- Costs reported (about 29 USD total) are estimates at assumed prices; label as such in the paper.

---

## E. Ranked list of fixes (cheapest, highest-value first)

1. Fix A1 and A2; add fuzz tests: random subset deletion of udaharana, hetu, rebuttal-reason; random added citations. Expect new hetvabhasa subtypes.
2. Make evidence ties deterministic and explicit (A3).
3. Replace "0% false alarms" and "100% recall" with: regression pass rate on the synthetic suite, plus an adversarial-suite result (my counterexamples as the first cases).
4. Hand-label the 5 unexplained natural flags and report precision.
5. Cluster-bootstrap CIs over worlds and scenario templates.
6. Run an LLM-judge and a plain rule-trace baseline; run an ablation of taxonomy-specific repair messages versus generic ones.
7. Extractor-fidelity study on free-text narratives.
8. Unprompted copilot arm (no checker-aligned contract language).
9. Add a second author or external reviewer for oracle labels.

## F. What holds up

- Determinism, config-driven packs, the dependency-direction test, and the fixed-point honesty in the pivot log are good practice.
- The v3 report names its own limits: oracle authorship, rare rival worlds, 97.5% bound versus 98% target. Those statements should be carried verbatim into the paper.
- The result that outcome-only checking misses most reasoning faults is real but follows from what the operators change.

## 6. Paper review

Not yet reviewable: no paper PR in the repo at the time of this review. I will review it when it appears. Pre-commitments: the paper's abstract must not use "100% recall" or "0% false alarms" without "on a synthetic benchmark co-designed with the detectors"; must state A1 to A3; must separate regression from validation evidence; and must report the extractor gap.
