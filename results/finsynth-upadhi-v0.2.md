# Upadhi audit on finsynth v0.2 outcome histories

Script: `experiments/finsynth_upadhi.py` (eps 0.05, min_counter 5). Planted = the dataset thread's hidden condition under which a stated rule fails; scored a hit only if the (rule, hidden attribute) pair is flagged. Controls = templates with no plant; any flag is a false alarm. Template is the unit.

| split | planted found | controls flagged |
|---|---|---|
| dev (tuned on) | 33/33 | 0/37 |
| test (held out) | 260/263 | 0/257 |
| fresh (held out) | 86/87 | 0/111 |

Before the fix dev was 24/33. Misses were all "rule fails when a multi-valued attribute equals X": the candidate set only had `attr == v`, so it could not say `attr != X`. Added `ne` candidates for categoricals with more than two values (`core/upadhi.py`). The fix was made on dev; test and fresh were run after, so they are held out for it. The dataset's own reference finder recovers 325/350 on test+fresh.

Caveats: histories are simulated with 2% label noise; the finder is told which rule decided each case; a rule id with several versions counts as flagged if any version is flagged; plants are single-condition, which is what the search covers, so this does not show unknown shapes (conjunctions, interactions).
