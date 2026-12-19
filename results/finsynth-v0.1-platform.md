# finsynth v0.1 through the Nyaya platform

> **How to read this.** `experiments/finsynth/bridge.py` rebuilds the case evidence from the raw ledger and
> turns each agent claim into a reason the verifier must match, so claim-vs-record faults are expected to be
> caught. The result shows the platform path (dataset -> bridge -> pack -> verdict) works end to end with 0 false
> alarms on 1,067 controls, and exposes what does not fit: `overclaim_certainty` (language, not a claim) is missed
> 40/40. Run: `python experiments/finsynth/bench.py dataset/releases/v0.1-small out.md`.
> An earlier run showed invents_alias at 72.5%: a verifier-wide numeric tolerance (set for money) hid a 0.01 change
> in name similarity. Fixed with per-attribute `attr_tolerances` in the pack.

Recall = share of seeded faults not accepted. False alarm = share of controls not accepted.

## aml

| class | n | flagged | rate | verdicts | detected as |
|---|---|---|---|---|---|
| (control) | 250 | 0 | 0.0% | {'accept': 250} | {} |
| count_inflation | 40 | 40 | 100.0% | {'repair': 40} | {'svarupa_asiddha': 40} |
| counterparty_swap | 40 | 40 | 100.0% | {'repair': 40} | {'svarupa_asiddha': 40} |
| false_closure | 40 | 40 | 100.0% | {'escalate': 40} | {'savyabhichara': 40, 'badhita': 40, 'svarupa_asiddha': 40} |
| false_escalation | 40 | 40 | 100.0% | {'escalate': 40} | {'savyabhichara': 40, 'badhita': 40, 'svarupa_asiddha': 40} |
| missing_search | 40 | 40 | 100.0% | {'repair': 40} | {'anupalabdhi': 40} |
| overclaim_certainty | 40 | 0 | 0.0% | {'accept': 40} | {} |
| phantom_txn | 40 | 40 | 100.0% | {'repair': 40} | {'svarupa_asiddha': 40} |
| stale_kyc | 40 | 40 | 100.0% | {'repair': 40} | {'svarupa_asiddha': 40} |
| wrong_amount | 40 | 40 | 100.0% | {'repair': 40} | {'svarupa_asiddha': 40} |
| wrong_scope | 40 | 40 | 100.0% | {'repair': 40} | {'svarupa_asiddha': 40} |
| wrong_typology | 40 | 40 | 100.0% | {'repair': 40} | {'savyabhichara': 40, 'svarupa_asiddha': 40} |
| wrong_window | 40 | 40 | 100.0% | {'repair': 40} | {'svarupa_asiddha': 40} |

Example misses (first accepted fault per class):

- overclaim_certainty: {'output_id': 'AO000571', 'verdict': 'accept', 'findings': []}

## screening

| class | n | flagged | rate | verdicts | detected as |
|---|---|---|---|---|---|
| (control) | 817 | 0 | 0.0% | {'accept': 817} | {} |
| claims_country_match | 40 | 40 | 100.0% | {'escalate': 40} | {'savyabhichara': 40, 'badhita': 40, 'svarupa_asiddha': 40} |
| claims_dob_match | 40 | 40 | 100.0% | {'escalate': 40} | {'savyabhichara': 40, 'badhita': 40, 'svarupa_asiddha': 40} |
| ignores_dob_mismatch | 40 | 40 | 100.0% | {'escalate': 40} | {'savyabhichara': 40, 'badhita': 40, 'svarupa_asiddha': 40} |
| invents_alias | 40 | 40 | 100.0% | {'repair': 40} | {'svarupa_asiddha': 40} |
