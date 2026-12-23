# What a case must carry when a decision rests on a model score

For anyone who produces score evidence. A record that does not follow this is not called wrong: it is reported as
"cannot check" with what is missing, and a person decides.

## On the case

- `meta.record_id`: the id of what is being decided.
- `meta.ledger.records`: the customer's history, each record with `id`, `ts` (ISO time), `amount`, and, for payments,
  `same_payee` (true when it went to the payee being paid now), `payee` (a number that is the same for the same payee) and
  `payee_first_paid_days`. It includes the record being decided.
- `meta.ledger.monthly_income`: for payments.
- Both are written by your own systems. Your agent must not be able to write them.

## On the evidence that holds the score

`score` is an object with:

| field | content |
|---|---|
| `model`, `model_version` | the model, and the first 12 hex digits of the model file's sha256 |
| `made_for` | the record the score was made for |
| `inputs` | ids of the ledger records the score read |
| `values` | a list of `{name, value, line}` |
| `features_fixed_at` | the features held fixed for a reference score, with their values; `{}` if none |

`values` use these names, each with the line it was held to:

| model | name | line |
|---|---|---|
| `card_fraud` | `block` | the block line |
| `card_fraud` | `release` | the release line |
| `payment_scam` | `real`, `reference` (all required) | the release line, moved: line / (1 + amount already sent to this payee in 30 days / monthly income) |
| `payment_scam` | `real_alone`, `reference_alone` (all required) | the release line, not moved |

`line` values come from the approved use of your model version (`models:` in the pack). Record them to six places.

In the evidence `facts`, a summary score is `card_score` or `scam_score`, and a flag about a line ends in
`_below_release_line` or `_above_block_line`.

## What the agent states

`claims.facts`, `claims.scores` (`evidence_id`, `value`, `side`: `below_release`, `between` or `at_or_above_block`, and
`name`: which value of the score record it is) and `claims.awaited` (`evidence_id`, `status`; the evidence holds it as a fact
named `status`). Give the `name`: a claim without one is true if any value in the record has that number, so quoting the
wrong one of several passes.

## Your own packs

A pack with a `models:` section must give `value_lines` for each model. Without them no value name is known, and every score
decision goes to a person as "cannot check".
