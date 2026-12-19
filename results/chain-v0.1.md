# Full chain on a held-out finsynth release

Release `fs11` (models trained on the checked-in seed-7 release). Agents are scripted policies, not LLMs.

## Screening (alert disposition)

| stage | n | flagged | precision | recall |
|---|---|---|---|---|
| 1 software rules alone | 798 | 795 | 30.7% | 98.8% |
| 2 rules + ML | 798 | 276 | 88.4% | 98.8% |

| agent | decision acc | wrong decisions | wrong flagged by verifier | right decisions | right but flagged | verdicts |
|---|---|---|---|---|---|---|
| naive | 18.0% | 654 | 654 | 144 | 0 | {'escalate': 654, 'accept': 144} |
| regtech | 95.6% | 35 | 35 | 763 | 0 | {'accept': 763, 'escalate': 35} |



## AML (scheme disposition, subject account)

| stage | n | flagged | precision | recall |
|---|---|---|---|---|
| 1 software rules alone | 250 | 237 | 63.3% | 100.0% |
| 2 rules + ML | 250 | 237 | 63.3% | 100.0% |

| agent | decision acc | wrong decisions | wrong flagged by verifier | right decisions | right but flagged | verdicts |
|---|---|---|---|---|---|---|
| naive | 88.4% | 29 | 29 | 221 | 124 | {'accept': 97, 'repair': 124, 'escalate': 29} |
| regtech | 65.2% | 87 | 87 | 163 | 80 | {'repair': 80, 'accept': 83, 'escalate': 87} |

Regtech agent typology correct on laundering schemes: 70/150.

## Reading the numbers

* **Screening:** the software tier alone flags 795 of 798 candidates (precision 31%, recall 99%): finsynth alerts are already
  name-near candidates, so the lift is in the ML tier (precision 88%). The verifier flags every wrong decision, but that
  is partly by construction: the screening pack encodes finsynth's own policy (date of birth decides), so a decision
  that contradicts the record contradicts the rule. It is a safety net, not independent proof.
* **AML:** the software rules flag 237 of 250 schemes: all 150 laundering and 87 of 100 benign look-alikes (payroll, rent,
  cash-intensive business, reimbursement round trips). The ML tier adds nothing at the scheme level. The regtech agent
  attributes the right typology on only 70 of 150 laundering schemes (scenario names do not map one-to-one to
  typologies), and the verifier correctly refuses those arguments (`repair`), which is why "right but flagged" is
  high. The naive amount-threshold agent is more accurate on decisions here (88% vs 65%) only because the 100 decoys
  are cheap to separate by size; this says finsynth decoys are weak, not that the naive agent is good.
* Scripted agents, one seed, no LLM. An LLM-agent arm is a separate run.
