# finsynth v0.1-small: verifier evaluation through the dataset connector

Produced by `python -m nyaya_verify.connectors.benchmark` (connector: `nyaya_verify.connectors.finsynth`). Mapping assumptions are in the connector docstring; they decide what these numbers can say. This is the built-in packs as they are on main, not tuned to the dataset.

## Coverage: can the pack justify the dataset's gold decision?

| Domain | cases | agrees | disagrees | undecidable |
|---|---|---|---|---|
| screening | 817 | 690 | 47 | 80 |
| aml | 250 | 43 | 7 | 200 |
| fraud | 120 | 17 | 0 | 103 |

Segments with the weakest coverage (undecidable count): 
- screening: namesake_different_dob 51/543, alias 34/34, initial 30/45, typo 9/42
- aml: rapid_pass_through 25/25, rent_fan_in 25/25, smurfing_fan_in 25/25, trade_over_invoicing 25/25
- fraud: legit_travel 40/40, legit_large_purchase 20/20, card_testing 17/20, account_takeover 16/20

## Agent-output faults (screening, AML), restricted to cases the pack can decide correctly

**screening**: controls accepted {'accept': 492}; unrestricted control accept rate 0.6793.

| fault class | n | flagged (recall) |
|---|---|---|
| claims_country_match | 37 | 1.0 |
| claims_dob_match | 38 | 1.0 |

**aml**: controls accepted {'accept': 38}; unrestricted control accept rate 0.152.

| fault class | n | flagged (recall) |
|---|---|---|
| count_inflation (claim-level: not scored) | 5 | 0.0 |
| counterparty_swap (claim-level: not scored) | 3 | 0.0 |
| false_closure | 4 | 1.0 |
| false_escalation | 10 | 1.0 |
| missing_search | 3 | 1.0 |
| overclaim_certainty (claim-level: not scored) | 1 | 0.0 |
| phantom_txn (claim-level: not scored) | 2 | 0.0 |
| stale_kyc | 3 | 1.0 |
| wrong_amount (claim-level: not scored) | 5 | 0.0 |
| wrong_scope | 2 | 0.0 |
| wrong_typology | 3 | 0.667 |
| wrong_window (claim-level: not scored) | 1 | 0.0 |

## Reading this

* Recall is only meaningful where the pack can accept the correct answer (the restricted view). In the unrestricted view most flags are the verifier refusing correct outputs it cannot justify, which is a coverage failure, not detection.
* Claim-level AML faults (wrong_amount, count_inflation, wrong_window, phantom_txn, counterparty_swap, overclaim_certainty) are claims about raw transactions; the current catalogue has no feature to check them, so they are not scored (they pass through, recall 0).
* `wrong_scope` is not detected because `case_record.bundle_complete` is not mapped to evidence scope yet.
* Subsets are small (AML decidable controls: 38). Treat per-class recall as indicative, not certified.

Gaps are filed as GitHub issues labelled `gap`.