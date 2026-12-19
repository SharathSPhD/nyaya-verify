# Full chain on the ABM twin release (medium)

Release `twm` (models trained on the checked-in seed-7 release). Agents are scripted policies, not LLMs.

## Screening (alert disposition)

| stage | n | flagged | precision | recall |
|---|---|---|---|---|
| 1 software rules alone | 752 | 565 | 31.9% | 100.0% |
| 2 rules + ML | 752 | 202 | 89.1% | 100.0% |

| agent | decision acc | wrong decisions | wrong flagged by verifier | right decisions | right but flagged | verdicts |
|---|---|---|---|---|---|---|
| naive | 39.9% | 452 | 452 | 300 | 0 | {'accept': 300, 'escalate': 452} |
| regtech | 97.1% | 22 | 22 | 730 | 0 | {'accept': 730, 'escalate': 22} |



## AML (scheme disposition, subject account)

| stage | n | flagged | precision | recall |
|---|---|---|---|---|
| 1 software rules alone | 336 | 322 | 51.6% | 98.8% |
| 2 rules + ML | 336 | 332 | 50.6% | 100.0% |

| agent | decision acc | wrong decisions | wrong flagged by verifier | right decisions | right but flagged | verdicts |
|---|---|---|---|---|---|---|
| naive | 84.2% | 53 | 53 | 283 | 130 | {'accept': 153, 'repair': 130, 'escalate': 53} |
| regtech | 51.2% | 164 | 164 | 172 | 123 | {'repair': 123, 'accept': 49, 'escalate': 164} |

Regtech agent typology correct on laundering schemes: 45/168.

| scheme (L = laundering) | n | rules flag | rules+ML flag |
|---|---|---|---|
| L cash_commingling | 16 | 15 (94%) | 16 (100%) |
| L cycle | 17 | 17 (100%) | 17 (100%) |
| L fan_out_layering | 17 | 17 (100%) | 17 (100%) |
| L mule_app_scam | 17 | 17 (100%) | 17 (100%) |
| L rapid_pass_through | 17 | 17 (100%) | 17 (100%) |
| L sanctions_evasion | 16 | 16 (100%) | 16 (100%) |
| L shell_layering | 17 | 17 (100%) | 17 (100%) |
| L smurfing_fan_in | 17 | 17 (100%) | 17 (100%) |
| L structuring | 17 | 17 (100%) | 17 (100%) |
| L trade_over_invoicing | 17 | 16 (94%) | 17 (100%) |
| decoy cash_intensive_business | 24 | 24 (100%) | 24 (100%) |
| decoy charity_fan_in | 24 | 24 (100%) | 24 (100%) |
| decoy genuine_trade_payment | 24 | 22 (92%) | 24 (100%) |
| decoy payroll_fan_out | 24 | 24 (100%) | 24 (100%) |
| decoy reimbursement_round_trip | 24 | 15 (62%) | 20 (83%) |
| decoy rent_fan_in | 24 | 24 (100%) | 24 (100%) |
| decoy seasonal_cash_peak | 24 | 23 (96%) | 24 (100%) |

## Reading the numbers (twin)

* Models trained on the finsynth seed-7 release, evaluated on the ABM twin (10 laundering typologies, 7 decoys):
  a cross-simulator transfer test. The twin's decoys defeat the software rules (benign look-alikes are flagged
  about 95% of the time) and the ML tier flags nearly all of them (precision 50.6%): the tiers learned finsynth's
  decoy shapes, not what makes behaviour benign.
* Scenario-to-typology attribution is right on 45 of 168 laundering schemes (27%); the verifier correctly refuses
  the rest (`repair`) because the claimed typology contradicts the ledger.
* Screening transfers well (ML precision 89%), consistent with DOB dominating the label in both simulators.
* The naive size-threshold agent beats the regtech agent on AML decisions again (84% vs 51%): decoys are not
  separable from laundering by the regtech features. Scripted agents, one seed, no LLM.
