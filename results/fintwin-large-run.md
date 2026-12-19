# fintwin large run (60,000 agents), DGX Spark

Command: `fintwin generate --size large --seed 7 --out ~/twin-large` on main at 0131bc4 (fintwin 0.1.0), DGX Spark. Wall time 54.6 s (user 53.2 s); output 349 MB at `~/twin-large` on the Spark (not committed).

## Gate (finsynth integrity, identifier scan, oracle)
accepted = true. Bad foreign keys 0, label inconsistencies 0, labelled without scheme 0, non-positive amounts 0, unique txn ids. Oracle disagreements 0 of 2,589 outputs.

## Counts
60,000 persons, 8,562 businesses, 379 banks, 209 jurisdictions. AML: 2,538,340 transactions; 1,680 laundering schemes (84 for each of 10 typologies: cash_commingling, cycle, fan_out_layering, mule_app_scam, rapid_pass_through, sanctions_evasion, shell_layering, smurfing_fan_in, structuring, trade_over_invoicing); 840 benign look-alikes (120 for each of 7 types). Screening alerts 925. Fraud: 825,189 card transactions, 300 scenarios for each of account_takeover, card_testing, impossible_travel, legit_large_purchase, legit_travel. Agent outputs 2,589 (finsynth-supported typologies).

## Calibration against open statistics: 10/10
| check | value | target |
|---|---|---|
| income Gini vs World Bank (mean abs error) | 0.0145 | <= 0.07 |
| income vs GDP per capita (Spearman) | 0.978 | >= 0.85 |
| Benford first digit, lawful ACH/wire (Nigrini MAD) | 0.0023 | < 0.015 |
| laundering transaction share | 0.272% | 0.05% to 1% |
| cash withdrawal share vs financial exclusion (Spearman) | 0.934 | >= 0.2 |
| counterparty degree p99 / median | 6.9 | >= 4 |
| typology signatures recomputed from raw rows | 1.0 each | >= 0.95 |
| reserved identifiers violations | 0 | 0 |
| accidental watchlist matches | 0 | 0 |
| lawful cross-border value share | 3.63% | informational |

## Rule-baseline recall by evasion level (finsynth transparent rules)
| typology | low | medium | high | all levels |
|---|---|---|---|---|
| structuring | 1.0 | 0.529 | 0.0 | 0.571 |
| smurfing_fan_in | 1.0 | 0.35 | 0.0 | 0.417 |
| rapid_pass_through | 0.913 | 0.667 | 0.0 | 0.464 |
| cycle | 1.0 | 0.962 | 1.0 | 0.988 |
| fan_out_layering | 1.0 | 1.0 | 1.0 | 1.0 |
| trade_over_invoicing | 0.0 | 0.0 | 0.0 | 0.0 (no rule; needs goods-price data) |

Decoy false-alert rate of those rules: 0.124.

## Reading
Fixed-threshold rules lose recall as organisation sophistication rises (structuring, smurfing and pass-through go to zero at high evasion), so the twin yields hard cases a simple rule misses. Cycles and fan-out layering stay fully detected by the graph rules at all levels in this run, which motivated the held-out split-hop and long-dwell variants (`fintwin generate --variants`). These are generator-internal numbers on synthetic data; they say nothing about real-world performance (twin/docs/GOVERNANCE.md section 7).
