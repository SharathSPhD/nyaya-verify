# Response to the adversarial review

Status of each finding; full numbers in `results/fix-round-report.md`.

| Finding | Status |
| --- | --- |
| A1 empty argument accepted | Fixed (`no_supporting_rule`), regression tests `tests/test_adversarial.py` |
| A2 decoy citation, junk rebuttal | Fixed (effective-rule priorities, strict rebuttal policy) |
| A3 order-dependent ties | Fixed (total order, contested facts, `tied_evidence`) |
| A4 consistency not truth | Documented limitation; stays in the paper |
| A5 omission undetectable | Documented limitation |
| A6 tolerance, type errors, class label of absence contradiction | Tolerance now config; the other two open |
| B1 circular benchmark | Reframed as regression suite; adversarial operators added; still co-designed |
| B2 dependence | Template-level interval added: 78% lower bound, cannot certify 98% |
| B3 natural faults unscored | Open (PR 1 data) |
| B4 prompt leakage | Unprompted arm: no change in error rate |
| B5 extraction | Tested: 72% exact without vocabulary, 99% with |
| B6 baselines | Rule-trace 100%, Opus judge 99.6%; no detection advantage for Nyaya |
| C1 relabelling | Partly confirmed: detection is matched by a generic trace; typed repair feedback showed no gain |
| C2 related work | For the paper thread |
| D reproducibility | Model strings, date, raw outputs and config checked in |
