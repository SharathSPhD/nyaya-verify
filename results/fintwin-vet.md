# Platform vetting of the ABM twin release (`fintwin generate --size small --seed 7`)

Release gate: accepted=True, oracle disagreements 0 of 866 outputs, integrity violations 0, calibration 10/10. Reproduce: `fintwin generate --size small --seed 7 --out /tmp/r && python -c "from nyaya_verify.connectors.fintwin import *; print(vet(FintwinDataset('/tmp/r')))"`.

`agrees` = the built-in pack reaches the dataset's gold decision; `disagrees` = it reaches a different one; `undecidable` = the pack cannot reach any decision from the evidence the connector can materialise. A `*` marks a benign look-alike (gold is not-suspicious / genuine).


## screening

| segment | agrees | disagrees | undecidable |
|---|---|---|---|
| alias | 30 | 0 | 0 |
| common_name_collision | 73 | 7 | 58 |
| exact | 30 | 0 | 0 |
| namesake_different_country | 38 | 2 | 60 |
| namesake_different_dob | 27 | 1 | 72 |
| reordered | 30 | 0 | 0 |
| transliteration | 30 | 0 | 0 |
| typo | 28 | 0 | 2 |

## aml

| segment | agrees | disagrees | undecidable |
|---|---|---|---|
| cash_commingling | 1 | 0 | 2 |
| cash_intensive_business* | 0 | 1 | 4 |
| charity_fan_in* | 3 | 1 | 1 |
| cycle | 1 | 0 | 3 |
| fan_out_layering | 0 | 0 | 4 |
| genuine_trade_payment* | 0 | 0 | 5 |
| mule_app_scam | 0 | 0 | 3 |
| payroll_fan_out* | 1 | 1 | 3 |
| rapid_pass_through | 0 | 0 | 4 |
| reimbursement_round_trip* | 0 | 0 | 5 |
| rent_fan_in* | 0 | 0 | 5 |
| sanctions_evasion | 5 | 0 | 0 |
| seasonal_cash_peak* | 0 | 0 | 5 |
| shell_layering | 0 | 0 | 3 |
| smurfing_fan_in | 0 | 0 | 4 |
| structuring | 3 | 0 | 1 |
| trade_over_invoicing | 0 | 0 | 3 |

## fraud

| segment | agrees | disagrees | undecidable |
|---|---|---|---|
| account_takeover* | 0 | 0 | 20 |
| card_testing* | 2 | 0 | 18 |
| impossible_travel* | 20 | 0 | 0 |
| legit_large_purchase* | 0 | 0 | 20 |
| legit_travel* | 0 | 0 | 20 |

## Agent outputs with seeded faults (finsynth-supported typologies only)


**screening**, all outputs: control accept rate 0.5287; fault recall: claims_country_match 1.0 (n=20), claims_dob_match 1.0 (n=20), ignores_dob_mismatch 1.0 (n=20), invents_alias 0.45 (n=20).

**aml**, all outputs: control accept rate 0.2069; fault recall: count_inflation 0.95 (n=20), counterparty_swap 1.0 (n=20), false_closure 0.5 (n=20), false_escalation 1.0 (n=20), missing_search 1.0 (n=20), overclaim_certainty 1.0 (n=20), phantom_txn 1.0 (n=20), stale_kyc 1.0 (n=20), wrong_amount 1.0 (n=20), wrong_scope 0.95 (n=20), wrong_typology 1.0 (n=20), wrong_window 0.95 (n=20).

## Findings

1. **Pack coverage is the main gap, not detection.** The AML pack decides only a minority of twin schemes (see table). The typologies that are mostly undecidable are the ones whose red flag is a graph or multi-hop pattern (fan-out layering, cycles, shell chains, mule fan-in with onward cash-out) or a price comparison (over-invoicing). The same undecidable pattern holds on finsynth v0.1, so it is a pre-existing platform gap that the twin makes measurable on four extra typologies.
2. **Sanctions evasion is decided** by the current AML pack on the twin's front-company schemes (all schemes agree) but why was not investigated here; ownership edges in `graph/ownership.csv` are not an input to any pack, so the hidden-control signal itself is unused.
3. **Fraud: geography matters.** `impossible_travel` is fully decided on twin data because the release ships coordinates for ~200 countries; on finsynth v0.1 half were undecidable because the connector's built-in centroid table covers ~20. This PR makes the connector read a release's `geo/jurisdictions.csv`. `legit_travel`, `legit_large_purchase` and `account_takeover` stay undecidable: the pack needs payee and password-reset features the dataset schema does not carry.
4. **Screening:** common-name collisions and namesakes are the largest undecidable block (name matches without enough corroborating attributes), which is the behaviour a compliance analyst would expect to escalate or clear with more evidence.
5. **Verifier faults still missed** on this data: `invents_alias` recall below 0.5 and `false_closure` at 0.5 across all outputs.

These feed the `gap` issue filed with this PR.
