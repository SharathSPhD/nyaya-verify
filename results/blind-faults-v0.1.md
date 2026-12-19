# Taxonomy-blind faults (review issue 78)

Script `experiments/blind_faults.py`; batches and answers in `results/blind/`. Sonnet 5.5 (3 batched `claude -p` calls approved by the user, plus 3 retries after truncated output) was NOT given any fault list. For 150 finsynth AML cases (ledger, KYC date, searches shown) it wrote analyst narratives; I randomly assigned about half to be written "as a careless, rushed, over-confident, template-copying or biased analyst would" and half as clean. A second call judged each narrative against the ledger and extracted its claims in the same pass.

## Result (113 narratives that have both an authored text and a judge answer)
Faulty = assigned flawed and the author recorded a flaw (62). Clean = assigned clean and no flaw recorded (51).

| Arm | faulty flagged | clean flagged |
|---|---|---|
| Sonnet judge (reads the narrative against the ledger) | 62/62 | 0/51 |
| Nyaya on the extracted typed claims (count, total, window, disposition, KYC, search, certainty), count/total accepted if they match any natural subset (all, inbound, outbound, cash, non-cash) | 36/62 | 0/51 |
| Same, with a naive check against the full ledger only | 56/62 | 42/51 |

Reading:
- On faults written by an author who did not know our classes, the judge dominates. Nyaya's typed-claim arm catches 58% with no false alarms, and 90% only if it is allowed to false-alarm on 82% of clean narratives (people quote the inbound total, not the total of every ledger row; a claim check must know which subset a claim means).
- Missed by the typed claims: derived arithmetic (loss over a loop, percent forwarded), wrong direction or wrong account, invented facts (family loan, PEP link, new accounts, branch deposits), biased inference from background or neighbourhood, template text with no specifics, tipping-off advice, and a wrong KYC date. Most of these are not in the project taxonomy, which is the reviewer's point.
- A verifier-first layer (typed claims, microseconds) plus a judge on the narrative would be the complete system here; Nyaya alone is not.

## Caveats
- 113 of 150: author set 2 lost 22 narratives and the judge call lost 15 (truncated output); not re-run, to stay within the approved calls.
- The judge is the same model family as the author, and the flaw labels come from the author, not from independent annotators. A spot check of about 25 flaw descriptions against the ledger found them accurate, but this is not a human-labelled set.
- The Nyaya arm reads the claims the judge extracted in the same call, so extraction and judging are not independent.
- Flaws were requested ("write it as a careless analyst"); they are plausible but are not naturally occurring analyst errors.
- Shared phrase list (issue 78 item 2): the generator's `CERTAIN` list and the oracle's are the same three sentences, and the certainty check I wrote matches those three sentences (10/10) but only 1/10 paraphrases; see `results/h2h-gaps-report.md`.
