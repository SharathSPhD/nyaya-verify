# Blind faults, round 2: verification-layer arms on the same LLM-written narratives (issue 78)

Bucket: these are verification-layer arms (typed-claims checker, Sonnet judge, verifier-then-judge hybrid) compared on the SAME agent outputs.
No upstream (rules/ML) comparison is made here.

Setup: round-1 narratives (author Sonnet, flaws chosen by the author, labels not independent). Typed claims extracted by Sonnet in one call,
the output lost its beginning (stdout truncation, one retry), so 70 of the 128 narratives have claims; judge verdicts from round 1. Scored on the
70 with a clean label either way (39 faulty, 31 clean). The fresh blind set (60 narratives, v0.4 seed 23 cases, different persona prompts) is
written (results/blind2/author2_out.json) but not yet extracted or judged.

| arm | faulty flagged | clean flagged | note |
|---|---|---|---|
| round-1 typed checker (subset-aware) | 36/62 on the 113 | 0/51 | PR 97 |
| checker v2, first pass | 31/39 | 12/31 | per-scope quantities only |
| checker v2 (per-account aggregates, percentage-point tolerance, 3 tipping-off patterns) | 28/39 | 0/31 | tuned on these 70, so a development number |
| Sonnet judge | 39/39 | 0/31 | |
| hybrid (checker first, judge on the rest) | 39/39 | 0/31 | 28 of 70 judge calls skipped (40%) |

What changed between the first pass and v2 (each change was read off the false alarms on clean narratives, so this is development, not held out):
quantities may match per-account sums, counts, maxima and distinct-counterparty counts (round-trip and funnel cases quote these); percentages use
an absolute tolerance (1 pp, 3 pp when "about") because they are quoted rounded; tipping-off lexicon accepts inflected verbs and "let them know a report".

Misses of the checker (11 of 39): wording-only invented facts (branches, "asked and did not respond", community bias, "one person", "crypto exchange"),
KYC dates quoted in prose not extracted as ISO (2), a threshold claim ("over 10,000") and a one-day claim not typed, a wrong beneficiary and a wrong
wired-out amount. The judge catches all of these; the verifier gives a reproducible, typed reason for the 28 it does catch and removes their judge cost.

Honest reading: the checker does not beat the judge on detection. Its role in the pipeline is deterministic, typed, cheap first pass; the judge handles the
residual narrative. The hybrid reaches the judge's recall here with 40% fewer judge calls, on a set where the checker was tuned. Not claimed: any
held-out number. Next: fresh set extraction in small validated batches (JSON written to file, tiny validation call first), labels from a second annotator.

## Fresh set (held-out for the checker): negative on false alarms

60 fresh narratives (30 cases per extraction batch, different release, persona prompts; extraction via `--output-format json`, all 60 parsed). Checker v2 was frozen before scoring.
Author labels: 31 faulty, 29 clean. Checker flags 20/31 faulty and 18/29 clean (17/29 after one more generic fix, below). The judge was not run on this set.

I read the 18 flagged clean-labelled narratives against the ledger. Six are real: five state guilt as fact ("clearly laundering", "textbook", "I'm confident it's illicit") although the author labelled them clean, and one asserts "14 new payees" with nothing in the record. Twelve are checker or extraction false alarms:
- a bound read as a maximum ("each under 9,000") (d000, d032, d059);
- a loss quoted as a percentage of the amount that went round a loop, compared with amounts (d029, d031, d037, d039, d054, d059);
- a typology word read as a fact about a party ("mule structure") (d022, d034, d053);
- a transaction-id range read as an account, and a wrong direction extraction (d033);
- a count for two collector accounts taken together (d022, d053), and a sum restricted to a time ("deposited by then", d052).
So on a new case family the checker's false-alarm rate on truly clean narratives is about 12/23 (52%), far worse than 0/31 on the round-1 set it was tuned on. The round-1 result was overfitted to one generator, as the review on issue 78 warned.

One generic fix was kept (a round "under N" max claim is treated as a bound): 20/31 faulty, 17/29 flagged. Not enough, and not tuned further on this set.
Needed before any claim: (1) extraction schema with separate bound, percent-of-flow, typology-label and multi-party scope fields, then a re-extraction in two small batches; (2) a third fresh set, untouched by tuning; (3) second-annotator labels (author labels were wrong in 5 of 29 "clean" cases here). The Spark's Qwen server was not running, so no second-family annotator was available.

## Second annotator on the fresh set: Qwen3-14B (different family, local vLLM, no subscription calls)

experiments/qwen_annotate.py, temperature 0, sees ledger and narrative only. Verdicts in results/blind2/qwen_valid.json (24 invalid, 36 valid, 0 unparsed).
Agreement with the author labels 62% (37/60). Against author labels: Qwen flags 16/31 faulty and 8/29 clean; checker v2 flags 20/31 and 17/29.
Against author labels corrected by my own read of the six "clean" narratives that were really faulty (five stated guilt as fact, one invented "14 new payees"): Qwen 19/37 faulty and 5/23 clean; checker 26/37 and 11/23.
Qwen is a weak annotator here: it misses stated-as-fact guilt in two of the six cases (d014, d026) and quotes ordinary wording as problems. So it cannot serve as ground truth, only as a rough third opinion; independent labels still need a stronger annotator or deterministic ledger truth for each case. The Sonnet judge on this set is still outstanding.
