# Live Claude agents v3: closed absence gap, independent oracle, scale, weaker agent (2026-12-19)

Follows v1 and v2 reports. Four steps, in this order. Data in `results/live/` (`perturb3*.jsonl`, `harden_haiku.jsonl`).

## 1. Absence-claim gap closed

An absence claim for a thing the pack has no adequacy standard for (`prior_alerts` in screening, `prior_fraud_alert` in fraud)
was only a warning and passed. It is now a fault (`anupalabdhi / no_adequacy_standard`), test first
(`tests/test_detectors.py`). Full suite 90 passed. Synthetic benchmark rerun: 100% recall in every cell, 0.0% false alarms on 10,800
controls and 1,200 decoys, so the change cost no recall and no false alarms.

## 2. Oracle made independent

`src/nyaya_verify/evaluation/oracle.py` re-implements record resolution (REQ-F1 to F3), rule satisfaction and search adequacy
from the spec text. It imports nothing from `core.facts`, `core.rules` or `core.detectors` (a test checks this).
Checks, all in `tests/test_oracle_independence.py`:

- Its record (values, winning evidence ids, sublated values) equals the verifier's on 120 worlds per domain plus every operator's mutant of each.
- It calls every gold argument clean (300 worlds).
- It confirms all **3,041** seeded case-record fault labels (`badhita` 907, `kalatita` 1,057, `anupalabdhi` 900, `satpratipaksha` 177).

Honest note: the first draft agreed with only 231/907 `badhita` and 900/1,057 `kalatita` labels. It had left out two spec clauses
(a higher-priority rule concluding the opposite; a cited rule not in force) and the "absence contradicted by the record" case. I completed those
from SPEC §5, so the oracle was corrected against the spec but not blind to the operators. It was written by the same author as the verifier, so
independence is in code, not in authorship; a human review of a sample of labels would close that.

## 3. Scale: case-record perturbation, about 150 per class

Haiku 5.5 edited the evidence and search records of fresh worlds (50 per class per domain, plus 180 extra `satpratipaksha` requests on worlds where an
equal-priority opposing rule exists). The independent oracle judged each result; recall counts oracle-confirmed (item, class) pairs.

| Class | Oracle-confirmed | Flagged | Recall | Wilson 95% lower bound |
|---|---|---|---|---|
| badhita | 159 | 159 | 100% | 97.6% |
| kalatita | 150 | 150 | 100% | 97.5% |
| anupalabdhi | 150 | 150 | 100% | 97.5% |
| satpratipaksha | 148 | 148 | 100% | 97.5% |

- Per domain, each class has 40 to 63 confirmed instances in each of the three domains.
- False alarms: 0 of 176 oracle-clean items (150 benign controls plus 26 others), and no flagged class beyond the oracle's.
- 189 `satpratipaksha` requests (91 + 98) came back impossible: the world often has no way to satisfy the rival rule from evidence edits.
- Zero misses at n=150 gives a lower bound of 97.5%, just under 98%. About 190 instances per class with zero misses would clear it. This is a precision limit, not a miss.

Combined with v2 (Sonnet edits, earlier oracle): 122 more confirmed instances, also with no miss.

## 4. Weaker agent on hardened worlds: natural faults at last

Sonnet hardened 150 fresh worlds (50 per domain) and Haiku 5.5 (effort low) decided them through the platform with the repair loop.

| Domain | Cases | Oracle-confirmed faulty first pass | Flagged first pass | Wrong first decision | Wrong final decision | Wrong and accepted |
|---|---|---|---|---|---|---|
| screening | 50 | 2 | 4 | 0 | 0 | 0 |
| aml | 50 | 3 | 6 | 3 | 3 | 0 |
| fraud | 50 | 5 | 5 | 0 | 0 | 0 |

- Natural fallacies seen and flagged: `badhita` 5, `anupalabdhi` 5 (all oracle-confirmed, all flagged: 10/10), plus `viruddha` 3, `svarupa_asiddha` 2, `savyabhichara` 4 (the oracle does not cover those classes; 5 of these 150 cases were flagged with no oracle-confirmed fault, and one of them is a wrong decision).
- No wrong decision was accepted. The 3 wrong aml decisions ended as escalate (2) and reject (1).
- Repair loop: 7 cases went to repair; 6 ended accepted (fraud 5/5, screening 1/1), 1 (aml) still faulty after 2 rounds and escalated.
- Non-accept first verdicts: 15 of 150 (10%), versus 1.3% for Haiku on unhardened worlds, so hardening works on a weaker agent.

## Reading

1. No verified miss anywhere: 0 of 539 confirmed case-record faults in the first scaled pass (0 of 605 with the satpratipaksha top-up), 0 of 10 natural Haiku faults in the oracle's classes, 0 false alarms in 176 clean items and 0 wrong decisions accepted.
2. The 98% per-class target is not contradicted, and at n of about 150 per class the 95% lower bound is 97.5%, so it is not yet certified. It is the next precision step.
3. The oracle's classes are four of nine. `viruddha`, `svarupa_asiddha`, `savyabhichara`, `ashraya_asiddha`, `vyapyatva_asiddha` rely on the argument-level checks from v1 (100% on Claude-authored faults, no independent oracle yet).
4. The remaining weak spot is world coverage, not detection: rival-rule worlds are rare, so `satpratipaksha` needs a world generator that produces them.

## Cost

Perturbation: 750 + 180 Haiku requests, 1.6M in / 1.2M out (about 7.5 USD at assumed list prices of 1 / 5 per million). Hardening: 150 Sonnet requests (about 2.5 USD estimated). Haiku copilot: 308k in / 394k out (about 2.3 USD). This round about 12 to 13 USD against the 25 USD cap; all rounds about 29 USD.
