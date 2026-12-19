# Graph-fact typology rules on twin-large (gap #47)

Code: `src/nyaya_verify/features/graph.py` (facts), `configs/rulesets/aml_graph_rules.yaml` (one rule per typology),
`experiments/twin_features.py` (facts per scheme), `experiments/twin_graph_eval.py` (scoring). Run on the Spark release `~/twin-large`.

## Method
For each scheme the facts are recomputed from its raw transaction rows only (no labels, no typology fields): fan-in and fan-out
width, pass-through ratio and median hold time at the busiest pivot, longest cycle, longest chain, border crossings,
cash share, cash just below the reporting threshold, onward-to-cash ratio, identical and round amount shares,
and median payment over the benchmark unit value (trade). Rules are conjunctions of thresholds with priorities (highest wins;
equal-priority disagreement is a conflict and counts as wrong). A scheme is flagged if any rule fires.
Baseline: a naive amount rule (total at least 50,000).

## Results (all 1,680 schemes, 84 per typology and evasion level, 120 per benign look-alike)

| | schemes | flagged | right typology | naive amount rule flags |
|---|---|---|---|---|
| laundering (10 typologies, low/medium/high evasion) | 840 | 840 | 828 | 693 |
| benign look-alikes (7 types) | 840 | 0 | n/a | 184 |

Per typology, flagged is 100% at every evasion level, and typology is exact except `cash_commingling` (37/43, 9/12, 26/29 at high,
low, medium): 12 are labelled `structuring` because their deposits sit in the just-below-threshold band. Trade over-invoicing
(no rule before) is caught 84/84 by price ratio (median 3.8 against 1.03 for genuine trade). Cycles, fan-out, fan-in with forwarding,
mule scams and pass-through are all caught; the benign fan-in, payroll, rent, charity, seasonal-cash and reimbursement round-trip schemes
are all left alone because they have no forwarding, or one hop, or no cash onward.

## Held-out run (twin-large seed 11, different organisation and parameter draw, 540 laundering and 648 decoy schemes)
Frozen rules, run once before any change: 528/540 flagged, 522 right typology, 0/648 decoys flagged (naive amount rule: 443 and 138).
The 12 misses were all `rapid_pass_through` `long_dwell` variants (hold about 700 hours): the rule's guard `identical_amount_share <= 0.2`
was too tight for 4-transaction schemes with one repeated amount. The unseen `split_hops` cycle variant was caught 21/21.
After relaxing that guard to 0.5: 540/540 flagged, 534 right typology, 0/648 decoys; seed 7 unchanged (840/840, 828, 0/840).
The 528/540 is the honest held-out number; the 540/540 is after a fix made on that data, so it needs a third seed to confirm.
The six remaining wrong labels are `cash_commingling` read as `structuring` (deposits in the just-below-threshold band).

## Caveats
- Seed 7 is a development number: thresholds were set by eye from per-typology medians on that release.
- Scheme level, not account level: each scheme's transactions are already isolated. Finding the scheme inside 2.5M transactions is a separate problem.
- Evasion level barely changes scheme-level graph shape here; the simple-rule collapse at high evasion comes from per-transaction rules.
- Ownership hops (`ownership_hops`) is implemented and tested, but no rule uses it yet (sanctions evasion is caught by chain and round amounts).
