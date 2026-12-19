# Schema v0.1

All files are UTF-8 CSV or JSONL. Money is EUR. Timestamps are ISO-8601, naive (synthetic clock, 2026-01-01 start).

## aml/
- `customers.csv`: customer_id, type (individual|company), name, dob, country, country_tier (A|B|C, configurable, not a real-world risk statement), onboarded_day, email (`@example.invalid`), phone (`+1-555-01xx`).
- `accounts.csv`: account_id (`XX00SYNT…`, invalid IBAN), customer_id, bank_id, opened_day, segment, monthly_income.
- `transactions.csv`: txn_id, ts, src_account, dst_account, amount, currency, payment_format (ACH|wire|card|cash_deposit|cash_withdrawal), **label** (1 = laundering), scheme_id, **typology**, decoy_type.
- `schemes.jsonl`: one row per planted scheme or benign look-alike: scheme_id, kind (`laundering`|`benign_lookalike`), typology, accounts, txn_ids, n_txns, total_amount, start, end, red_flags, expected_sar, facts.
  Typologies: structuring, smurfing_fan_in, fan_out_layering, cycle, rapid_pass_through, trade_over_invoicing. Decoys: payroll_fan_out, rent_fan_in, cash_intensive_business, reimbursement_round_trip.

## screening/
`watchlist.csv` (list_type sanctions|pep|adverse_media, aliases `|`-joined), `customers.csv`, `alerts.csv` (name_similarity, dob_match, country_match, **label** true_match|false_positive, variant).

## fraud/
`cards.csv`, `transactions.csv` (label, fraud_type: card_testing|account_takeover|impossible_travel, decoy_type: legit_travel|legit_large_purchase, scenario_id), `scenarios.jsonl`.

## agent_outputs/ (for verifier benchmarks)
`aml_outputs.jsonl`, `screening_outputs.jsonl`. One record per agent output:
- `kind`: `control` (correct) or `fault`; `fault_class`, `fault_form` (`argument` | `case_record`), `operator`, `difficulty` (blatant|subtle), `hetvabhasa_hint` (advisory mapping only).
- `case_record` (AML): the evidence bundle the agent saw: txn_ids_in_bundle, kyc_as_of, searches, bundle_complete, decision_time.
- `agent_output`: disposition, `claims` (typed values), `narrative` (text rendered from the claims, so text and claims agree).
- `gold`: disposition and typology.

Fault classes — argument-level: wrong_amount, count_inflation, wrong_window, phantom_txn, counterparty_swap, wrong_typology, false_closure, false_escalation, overclaim_certainty (AML); claims_dob_match, claims_country_match, ignores_dob_mismatch, invents_alias (screening).
Case-record-level: stale_kyc, wrong_scope, missing_search.

## Independent oracle
`finsynth.oracle` (AML) and `finsynth.screening.oracle` recompute each checkable claim from the raw tables and share no code with `nyaya_verify`. `quality_report.json` records oracle-vs-label disagreements (must be 0).

## Evasion variants (opt-in, `--variants`, release `v0.3-variants-small`)
`aml/schemes.jsonl` rows for `cycle` and `rapid_pass_through` gain `variant` (`base` | `split_hops` | `long_dwell`) and `evasion` (`low` | `medium` | `high`); same labels as the ABM twin. `split_hops`: each ring hop is split into two halves through two fresh intermediaries (medium: half the hops, high: all). `long_dwell`: pass-through forwards after 10 days (medium) or 30 days (high) instead of hours. Default releases are byte-identical to before. The rule baseline in `quality_report.json` adds `recall_by_variant`: on the checked-in release, simple rules reach 0.8 on base cycles but 0.11 on high-evasion split hops, and 1.0 on base pass-through but 0.0 on long dwell.

### Extended variants (`--extended-variants`, release `v0.4-extended-seed23-small`)
Adds `cycle/long_dwell` (hops ~30 days apart), `structuring/split_accounts` (deposits spread over 3 accounts of one person, each wiring on), `smurfing_fan_in/two_collectors` (senders split over two collection accounts, as in a mule scam), with `variant`/`evasion` labels. Reference rules on seed 23: split hops 0.2/0.17, long-dwell pass-through 0.0/0.17, two collectors 0.07, split accounts 0.75; cycle long-dwell is 1.0 only because the reference cycle rule has no time window (this tests the rule, not the data).

## What counts as held-out (read before citing results)
Releases made by this generator, including `v0.3-variants-small` (seed 11), `v0.4-extended-seed23-small` and the Spark runs for seeds 23 and 31, are **unseen seeds or unseen variants of one generator, not independent data**. Thresholds that mirror generator parameters, and rules patched after a held-out miss, make such results development numbers. Treat only results from a source not authored for the rules (for example IBM AMLworld or SAML-D at account level, or a separately authored generator) as independent, report pre-fix numbers only, and run a +/-25% threshold sensitivity check. Tracked in issue 75.

## Sizes and speed
`large` (400k customers, about 3M AML transactions) generates in about 2 minutes on one core (v0.4.1). Sizes up to `medium` use exact filtered sampling and reproduce earlier releases byte for byte; `large` uses rejection sampling, so a large run is not seed-for-seed comparable with smaller sizes.
