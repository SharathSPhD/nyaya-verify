# Review of the paper draft (PR 2, `paper/paper.md`, draft v0.1)

Companion to `review/ADVERSARIAL_REVIEW.md`. Same reviewer stance. Finding IDs (A1, B2, ...) refer to that report.

## Summary and recommendation

The draft is unusually candid: it calls 100% a ceiling, refuses to certify 98%, reports the oracle's flawed first draft, and separates "established" from "not established". Recommendation: **major revision before any external circulation**. The remaining problems are not wording. Section 6 lists "no miss and no false alarm" as established, and three cheap counterexamples (A1, A2, A3) show the verifier misses faults the paper never tests for. Two of the abstract's strongest sentences need to change.

## Findings

### P1. Critical: the "established" list is contradicted by trivially constructed misses

Section 6 says "the verifier produced no miss". Running `review/attacks_screening.py` on the shipped screening pack shows: an argument with no cited rule and no reasons is accepted although its decision is wrong (A1); one unsatisfied high-priority citation hides a rival rule from `satpratipaksha` and `badhita` (A2, B1); a rebuttal with a junk reason clears `satpratipaksha` (B2); a tie in evidence flips the verdict with list order (A3). The paper's Section 7 says adaptive adversaries are untested, but A1 and the junk rebuttal need no adaptivity; an honest-but-sloppy or optimising copilot produces them. Fix the detectors, or state these as known gaps and remove "no miss" from the abstract and Section 6 and the conclusion.

### P2. Critical: the abstract and Section 8 over-read the benchmark

- "every class reaches 100% recall with no false alarms" is followed by a correct caveat in the abstract; good. But Section 8 says "On our seeded benchmark it reaches 100% recall, and on live Claude agents ... we found no miss and no false alarm", which reads as validation. Keep the qualifier ("the detectors and benchmark were co-designed; the gold is derived by the same rules") in the sentence itself.
- "0.0% false alarms on 10,800 controls" is guaranteed by construction (REQ-D12: gold yields zero findings because the gold builder uses the detector logic). Say "by construction" next to the number in the results table, not only in 4.3.
- Section 4.3's "the ablation is diagonal, which establishes that each detector is necessary and the classes are separable" is circular for the same reason: it holds on operators written to trigger exactly one detector. It does not show necessity in practice. Section 6 repeats it as "Established". Move it to "regression evidence".

### P3. Major: statistics treat dependent items as independent

Wilson intervals on n=1,200 and n=10,800 and the McNemar test (8,092 vs 0) treat items as independent. They are mutations of a few thousand worlds from 15 scenario templates (6, 5, 4 per domain), and each fault has a matched control from the same world. The CIs are far too narrow. Report cluster-bootstrap intervals over worlds, or say the intervals are conditional on the generator. "p=0" should read "p < 1e-300". The 97.5% lower bound in Section 6 has the same flaw: it is the best case for independent draws, so the "190 instances would clear 98%" statement is optimistic.

### P4. Major: natural-fault evidence is thinner than the abstract suggests

"10 oracle-confirmed ones in 150 hardened worlds, all flagged" is 10 instances in two classes. The 5 further flags with no oracle (viruddha, svarupa, savyabhichara) are neither true positives nor false alarms in the paper, which is honest, but a reader computing precision over 15 flags gets 67% to 100%. Hand-label those five before submission and report precision. The weak copilot's prompt includes the checker's own rules (the contract tells it to state every condition and to rebut equal-priority rivals); say so in Section 5, since it lowers the natural fault rate and weakens the "strong agent made no faults" claim (5.1: "uninformative about recall" is right, but also uninformative about unprompted behaviour).

### P5. Major: Section 5.3 selection and labelling

The 16 not-flagged-as-intended items are judged "not real faults" by reading them. Who read them, and with what criterion? If Claude judged, the check is circular. Report the reader and have a second reader. Also "8 accepted" could include omission-type faults the verifier cannot see (A5). Note that authored faults are given the class name and verified against the same taxonomy, so the 122/138 figure measures instruction following, as 5.3 itself concedes.

### P6. Major: the extraction gap is the main practical risk and is under-weighted

All live agents emitted contract JSON directly. The paper lists the narrative-versus-graph issue under limitations, but the contribution claim is verification of what an agent reasoned, not of what it wrote into a schema. Add an experiment (even small, human-labelled) or restrict the claim in the title and abstract to "agents that emit a claim graph".

### P7. Major: missing baselines weaken the central claim

Only format-only and outcome-recheck are run. An outcome check is the weakest reasonable competitor, and the faults were chosen to keep the outcome right. The claim "argument-level checks are necessary" needs a plain rule-trace checker (re-evaluate cited rules and evidence against the record, no hetvabhasa vocabulary), and an LLM judge given policy and record. The first is likely to match the verifier on most classes (C1), in which case the contribution is the typed output and routing, and the paper should test exactly that: repair success with typed findings versus a generic "argument invalid" message, using the existing repair loop.

### P8. Minor

- 3.3 table: add the missing preconditions the code lacks (an argument citing no supporting vyapti is not faulted). The description reads as a complete specification and it is not.
- Section 1: "model-risk and suspicious-activity-reporting practice generally expects ... (we cite no specific guidance)". Either cite (for example SR 11-7, FinCEN SAR guidance, EU AI Act Annex III) or drop the sentence; a regulatory-flavoured claim with no source in a fincrime paper will draw a reviewer comment.
- Section 2: related work is a placeholder (acknowledged). Add argumentation frameworks, assurance cases, proof-carrying code, process supervision, and explanation-faithfulness work before submission.
- The Pramana probe figures (24% vs 28%) are flagged for checking; do it. They are the paper's motivation.
- "the test suite has 93 tests and passes": that is the PR 1 branch, not `main`; say which commit.
- Section 5.5 calls the absence fix "a design flaw the synthetic benchmark could not find". True, and it argues the same applies to A1 to A3, which the live study also did not find. Use this as the lesson: adversarial argument fuzzing is a separate experiment from seeded faults and from live agents.
- Author line credits "Claude as research and engineering assistant"; check the venue's policy on AI authorship statements.
- Costs are estimates at assumed prices; keep the word "assumed" wherever the 29 USD appears.

## What is good and should stay

The "ceiling not result" framing, the oracle's disclosed first draft, the per-claim limits in Section 6, the refusal to treat a missed objective as an end point, and the reproducibility paragraph with the dataset hash.

## Minimum changes before circulation

1. Fix or disclose A1 to A3; rerun the suite; add an adversarial-fuzz result to Section 5.
2. Rewrite abstract, Section 6 "Established" and Section 8 so no sentence implies validation from the synthetic set.
3. Cluster-aware intervals, or explicit conditional language.
4. Label the five unexplained natural flags.
5. State the prompt leakage and the extraction assumption in the abstract.
6. Add a rule-trace baseline and an LLM-judge baseline, or say plainly that they are missing and the necessity claim is untested.
