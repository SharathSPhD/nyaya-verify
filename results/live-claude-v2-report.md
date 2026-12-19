# Live Claude agents v2: case-record faults with an oracle, and hardened worlds (2026-12-18)

Follows `results/live-claude-v1-report.md`. Approved pivot: test the classes that live in the case record, with fault labels
confirmed by an oracle rather than by what Claude was asked to do. Script: `scripts/case_perturbation.py`. Raw data: `results/live/perturb.jsonl`, `results/live/harden.jsonl`.

## 1. Case-record perturbation (Sonnet 5.5 edits the record, 150 requests)

Claude edits a world's evidence and search records so the unchanged gold argument becomes faulty in a named class, or stays
valid (benign control). The **oracle** judges each result from world semantics only (record resolution, evidence validity windows,
rule satisfaction, search adequacy). It never calls a detector. Recall is counted on oracle-confirmed (item, class) pairs, whatever Claude intended.

| Class | Oracle-confirmed instances | Flagged by verifier | Recall |
|---|---|---|---|
| badhita | 37 | 37 | 100% |
| kalatita | 30 | 30 | 100% |
| satpratipaksha | 25 | 25 | 100% |
| anupalabdhi | 30 | 30 | 100% |

- 11 requests were "impossible" (all satpratipaksha, where the world has no opposing equal-priority rule to satisfy), 139 usable.
- Every usable edit was oracle-confirmed for its intended class (badhita 30/30, kalatita 30/30, anupalabdhi 30/30, satpratipaksha 19/19). Counts above are higher for badhita and satpratipaksha because some edits confirmed a second class too; no confirmed fault was missed.
- **False alarms:** 0 of 30 benign controls flagged, and 0 flagged items anywhere without an oracle-confirmed fault. No spurious extra classes either.
- Per class, 25 to 37 instances. A 100% observed rate on n=25 to 37 does not by itself show 98% recall (the lower 95% bound is about 87 to 90%), so read this as "no miss found", not as a certified rate.

Limit of the oracle: it shares `resolve_record` with the verifier, so a bug in how sublation or mistiming is resolved would be invisible to both. The class definitions and the satisfaction, adequacy and validity checks are re-implemented independently.

## 2. Harder worlds (Sonnet adds traps, Opus 5.5 copilot decides, 90 cases)

Traps: later corrections, lower-precedence disagreeing sources, expired records, near-threshold values, uneven searches, kept decidable
(1 world came back undecidable and was dropped). Opus decided each through the platform and the oracle judged its argument and decision.

| Domain | Cases | Wrong decision | Oracle-confirmed faults | Flagged | Accepted first pass |
|---|---|---|---|---|---|
| screening | 29 | 0 | 0 | 0 | 29 |
| aml | 30 | 0 | 0 | 0 | 30 |
| fraud | 30 | 0 | 0 | 0 | 30 |

Opus 5.5 still made no errors, so these traps are not hard enough to elicit natural faults, and the verifier again raised no false alarm (0/89).

## Conclusions

1. Across rounds 1 and 2, no verified detector miss has been found: 0 misses in 122 oracle-confirmed case-record faults and in 138 Claude-authored argument faults, and 0 false alarms in about 450 clean or benign items.
2. Natural fault rates for a strong copilot are near zero (Opus 0/239 across both rounds, Haiku 2/150), so a per-class recall of the verifier on *natural* faults still cannot be estimated. That is a property of the agent, not a verifier result.
3. The 98% target per class is not contradicted by anything observed, and not certified either: per-class n is 25 to 37 here.

## Suggested next steps (not done)

- Close the shared-code gap: an independent reimplementation of record resolution in the oracle, or human review of a sample of oracle labels.
- Scale perturbation to about 150 per class (cost is small, about 2 USD per 150 requests) to tighten the bound.
- Elicit natural faults differently: weaker or smaller models on harder policy (multi-rule conflicts, long policies), or removing the policy from the prompt.
- Fix the unstandardised absence claim gap noted in v1 section 4.

## Cost

Perturbation: 150 Sonnet requests, 274k in / 175k out. Harden: 90 Sonnet hardening requests plus 90 Opus copilot runs (167k in / 124k out).
Estimated total for this round about 6 USD (perturbation about 3.4, hardening and Opus copilots about 2.5) at assumed list prices.
