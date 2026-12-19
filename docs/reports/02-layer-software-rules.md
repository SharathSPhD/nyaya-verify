# Layer 2 report: Software and rules

Status as of 2026-12-19. This layer is deterministic code with no learned model: fuzzy matching, rule scenarios and graph-pattern rules over the data layer. **Each result here is judged against its own labels only.** It is not compared with the ML layer (report 03), the agents (report 04) or the verifier (report 05); those answer different questions.

## 1. Modules (`src/nyaya_verify/regtech/`, `configs/regtech.yaml`; PRs 45, 58, 63)
Screening: Levenshtein, Jaro-Winkler, token-set, Soundex/Metaphone/Double Metaphone subset, transliteration. AML: structuring, pass-through, fan-in/out, velocity, profile mismatch, round trips, layering chains, PageRank, components, 14 typology candidates (benign clears only with a 0.2 margin over laundering candidates, else review). Fraud: velocity, amount, new device/country, impossible travel, shared-device rings. Evidence ids `RT-SCR`, `RT-AML`, `RT-FRD`, facts prefixed `rt_`; evidence is additive and never changes the verdict of a sound argument (tested).

Outputs are typed (rule ids, component scores, transaction ids). Thresholds live in config. Evidence ids `RT-SCR`, `RT-AML`, `RT-FRD`, facts prefixed `rt_`, are produced here and consumed by later layers.

## 2. Rule scenarios on external data: SAML-D (PR 101, leakage-free protocol)
Time-split 50/20/30; features, labels and rules per window; threshold frozen on validation. Test window positive rate 0.53%. Rule layer: precision 1.8%, recall 62.7%, PR-AUC 0.015. A plus or minus 25% sensitivity run moved recall only between 0.577 and 0.593 (precision about 1.3%), so the rules are insensitive to their thresholds, which is a statement about stability, not quality. The earlier whole-period figures (any-rule recall 96.7%, and the matching-scenario table of PR 86) are superseded and must not be cited. Reviewer caveat (issue 93): the expected-typology map and rules were written after seeing SAML-D, so SAML-D is no longer blind for these rules; always report PR-AUC and alert-budget precision.

## 3. Rule scenarios on the data layer
- **finsynth:** transparent rules reach 96 to 100% recall on clean typologies (datasheet), so finsynth is not a hard benchmark.
- **fintwin, by evasion level** (`results/fintwin-large-run.md`): structuring recall 1.0 / 0.529 / 0.0 (low / medium / high), smurfing 1.0 / 0.35 / 0.0, rapid pass-through 0.913 / 0.667 / 0.0, cycles about 1.0, over-invoicing 0.0 at every level (no rule: it needs goods-price data). Decoy false-alert rate 0.124. Generator-internal; laundering is scripted (issue 77).
- **fintwin, AML scenarios** (twin medium, seed 11): 165 of 168 laundering schemes raise an alert and 38 of 168 benign look-alikes are alerted; rules flag benign look-alikes about 95% of the time on the earlier release, so decoys are not separated by software rules alone.

## 4. Graph-pattern typology rules
Graph facts (`features/graph.py`: fan-in/out width, pass-through ratio and hold time, cycles, chains, border crossings, cash share and just-below-threshold cash, onward-to-cash, identical and round amounts, price over benchmark, ownership hops) and one rule per typology (`configs/rulesets/aml_graph_rules.yaml`):

| Run | Laundering | Decoys flagged | Note |
|---|---|---|---|
| twin-large seed 7 (development) | 840/840 flagged, 828 typed | 0/840 | thresholds set by eye on this release |
| twin seed 11 held-out, frozen | 528/540 | 0/648 | 12 misses: `long_dwell` guard too tight; 540/540 only after fix on that data |
| finsynth v0.3 | 150/150 | 0/100 | |
| finsynth v0.4 (seed 23) | 145/150 held-out, 150/150 after threshold fix | 0/100 | fix made on that data |


**Reviewer findings that qualify these numbers (issues 74, 75, 76, 77):**
- **74 (critical):** the harness groups transactions by the gold `scheme_id`, so the table is **typology attribution given the scheme**, not detection. A probe with background-only windows flags about 32% (782/2,426, crude upper bound).
- **75 (high):** the "held-out" runs share the generator, and thresholds were adjusted after their own misses; post-fix numbers are development numbers. PRs 91 and 92 label seeds and variants from the same generator "unseen, not independent".

**Detection from the unlabelled ledger (PR 92, a negative result).** `experiments/twin_detect.py` slides 30-day windows per account, adds low-degree counterparties within plus or minus 7 days, computes the same facts and applies the same frozen rules with no scheme, label or typology column. Run once on finsynth seed 31 (medium, extended variants), scored at account level:

| Measure | Value |
|---|---|
| laundering accounts flagged | 9,923 of 10,640 (recall 0.93) |
| precision among flagged | 0.56 |
| decoy accounts flagged | 5,602 of 6,800 |
| other lawful accounts flagged | 2,204 of 2,560 |
| schemes with at least one member flagged | 1,239 of 1,250 |
| typology right from the window | cycle 58/250, rapid pass-through 1/250, smurfing 130/250, structuring 0/250 |

So the 840/840 does not carry over: most decoys and neighbours are flagged and the typology is usually wrong (two-hop expansion pulls scheme rows into adjacent windows; the rules were written for isolated groups). Next: pivot-specific facts, time-respecting paths with amount continuity, thresholds fit on a development seed only and frozen before a new seed. Per the reviewer (issue 93), the SAML-D or AMLworld account-level test counts only if rules and thresholds are frozen in a commit first, the pre-fix numbers are the headline, and the unlabelled ledger is scanned.

## 5. Pack coverage of these modules' evidence
Which evidence the software layer can materialise decides what later layers can use; see report 05 section 7 for pack coverage.

## 6. What this layer does not show
Detection of schemes inside unlabelled ledgers at useful precision; thresholds fit on a development seed and frozen before an independent run; a SAML-D or AMLworld account-level run with rules frozen in a commit first; ownership-graph use (gap 47); over-invoicing rule needing a price benchmark; emergent (non-scripted) laundering behaviour in the twin.

## 7. Reproduce
`nyaya regtech --out models/regtech`; `python experiments/twin_graph_eval.py`; `python experiments/twin_detect.py`; `python scripts/regtech_external.py`; `python scripts/regtech_sensitivity.py`.
