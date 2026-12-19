# Graph-fact typology rules on twin-large (gap #47)

> **Read this first (review issues 74 and 75).** Every number below is **typology attribution given the scheme**: transactions are grouped
> by the generator's own `scheme_id` before the rules run, so this measures how well the rules name a typology for an already-isolated group,
> not detection of schemes in an unlabelled ledger. Detection from the ungrouped ledger is reported in the last section and is much weaker.
> Thresholds were chosen on twin seed 7. Numbers on seed 11 and finsynth v0.3/v0.4 are labelled **pre-fix (held-out)** where measured before any
> change and **post-fix (development)** where a threshold was changed after seeing misses; the post-fix numbers are not held out.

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

## Second generator (finsynth), held out (v0.3 seed 11, v0.4 seed 23)
Same rules, run through `experiments/twin_features.py` (ledgers there carry no country columns, so border crossings are 0 and the shell-layering rule does not apply; those schemes are not in these releases).
- v0.3 (split_hops cycles, long_dwell pass-through): 150/150 laundering flagged and typed, 0/100 decoys flagged.
- v0.4 (unseen variants, 150 laundering and 100 decoys): before any change 145/150. The 5 misses were `smurfing_fan_in/two_collectors`: splitting the senders over two collectors leaves a fan-in of 4 to 5 at the busiest account, under my threshold of 6.
  I changed the fan-in guard from 6 to 4 (the deciding fact is forwarding of at least 85% of the inflow, which no benign fan-in has) and the set is now 150/150 with 0/100 decoys. That fix was made on this data, so 145/150 is the held-out number.
- Re-run after the change: twin seed 7 and seed 11 unchanged (840/840, 828 typed, 0 decoys; 540/540, 534 typed, 0 decoys).
- The naive amount rule is uninformative on finsynth (flags all 150 laundering and 19 to 32 of 100 decoys) because its amounts are large.
- Evasion labels are all "none" in finsynth, so no per-evasion table is possible here.


## Detection from the unlabelled ledger (issue 74): negative so far
`experiments/twin_detect.py` slides 30-day windows per account (15-day step), adds the transactions of low-degree counterparties within +/-7 days,
computes the same facts, and applies the same rules with no scheme, label, typology or decoy column. Scored at account level.
Run once on `finsynth-seed31-medium` (new seed, extended variants), rules frozen, trade rule skipped (it needs an external price benchmark):

| | value |
|---|---|
| laundering accounts / flagged laundering accounts | 10,640 / 9,923 (recall 0.93) |
| flagged accounts that are laundering | precision 0.56 |
| decoy accounts flagged | 5,602 of 6,800 |
| other lawful accounts flagged | 2,204 of 2,560 |
| schemes with at least one member flagged | 1,239 of 1,250 |
| schemes typed correctly from the window | cycle 58/250, rapid pass-through 1/250, smurfing 130/250, structuring 0/250 |

So scheme attribution does not carry over: most decoy and neighbouring lawful accounts are flagged and the typology is usually wrong. Causes: the two-hop
expansion pulls scheme transactions into the windows of adjacent lawful accounts, and the rules were written for isolated groups. Next: pivot-specific facts,
time-respecting paths with amount continuity, and a threshold fit on a development seed only, frozen before a new seed (see issue 75).
