# Validation against an established generator: stylised facts

Honest status: **finsynth has not been validated against real bank data** (none is available to this project), and SAML-D is itself synthetic (aggregate statistics below are from it for comparison, CC BY-NC-SA 4.0, attribution Oztas et al.). This compares finsynth `medium` (seed 5) with the 9.5M-transaction SAML-D file, using `scripts/stylized_facts.py`. Numbers are aggregates only; no SAML-D records are stored here.

| Statistic | finsynth medium | SAML-D | Reading |
|---|---|---|---|
| Illicit share of transactions | 4.7% | 0.10% | finsynth is deliberately enriched; not a realistic prevalence |
| Amount quantiles (10/50/90/99/99.9%) | 21 / 197 / 5,813 / 28,646 / 86,055 | 508 / 6,114 / 16,561 / 45,022 / 343,100 | **Large mismatch**: finsynth median is about 30x lower; SAML-D has a far heavier upper tail |
| Out-degree (distinct recipients) median / 99% | 11 / 24 | 1 / 45 | **Mismatch**: finsynth accounts have many repeat counterparties; most SAML-D senders have one |
| In-degree median / 99% | 3 / 83 | 1 / 17 | finsynth has a few large collectors (landlords, employers) |
| First-digit share of amount: digit 1 / 2 / 9 | 28% / 17% / 5% | 32% / 12% / 6% | both near, not exactly, Benford (30% / 18% / 5%) |
| Share of transactions between 00:00 and 06:00 | 13.9% | 7.7% | finsynth generates more night activity (card purchases use any hour) |
| Payment-format mix | card 52%, ACH 36%, wire 9%, cash 2.6% | each of 5 card/cheque/ACH types about 21%, cross-border 10%, cash 5.6% | different taxonomies, not comparable |

## Conclusions
1. finsynth marginals and degree structure differ materially from SAML-D; they are **not** calibrated to any real-world reference. Do not claim realism; claim ground-truth structure and seeded faults.
2. The established-generator comparison also shows what rules tuned on finsynth can latch onto: for instance, degree thresholds that fit finsynth's repeat-counterparty baseline will not transfer to a ledger where most senders have one recipient. This supports running the frozen rules on SAML-D (see EXTERNAL.md).
3. Next steps: (a) calibrate amount and degree distributions to SAML-D and AMLworld aggregates as a second profile, with a sensitivity report; (b) re-run this table after each generator change; (c) add real-world published stylised facts (heavy-tailed amounts, burstiness) as targets and report misses.
