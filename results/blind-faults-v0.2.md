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
