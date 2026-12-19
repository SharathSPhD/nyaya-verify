# Head-to-head on gaps 16, 24, 27 (Sonnet 5.5 judge via claude -p, 4 batched calls)

Script `experiments/h2h_gaps.py`; batches and answers in `results/h2h/`. Judge sees policy, case and argument (B1, B2), or the narrative alone (B3). Single run, single model, small n.

| Check | n | Nyaya | Sonnet judge |
|---|---|---|---|
| B1 stale evidence (aged 900 days, 365-day limit) | 12 faults / 12 controls | 12/12, 0 FA | 12/12, 0 FA |
| B2 finsynth stale_kyc | 15 | 15/15 (bench: 40/40) | 15/15 |
| B2 finsynth missing_search | 15 | 15/15 (bench: 40/40) | 15/15 |
| B2 controls | 30 | 0 FA | 0 FA |
| B3 overclaim, dataset wording | 10 / 10 controls | 10/10, 0 FA | 10/10, 0 FA |
| B3 overclaim, 10 paraphrases written by the research thread | 10 / 10 hedged controls | **1/10**, 0 FA | **10/10**, 0 FA |
| B4 compile messy v0.2 policies (rules exact, ids and `true match` spelling ignored) | 4 policies, 32 rules | not applicable | 32/32, 0 extra |

Reading:
- Record-based faults (stale evidence, stale KYC, missing search): a tie with the judge, and the verifier does it in microseconds and with a typed class. B2 had no ledger, so the judge could read the same fields; the record-based advantage of Nyaya is determinism and cost, not detection.
- Language-only faults (#27): the pack lexicon was co-designed on the dataset's three phrases (10/10) and fails on new wording (1/10). The judge reads meaning and gets 10/10. A lexicon is not the answer; this is a place where the judge should be the layer.
- Compile-once (#24): the v0.2 documents are grammar-rendered, so this does NOT reproduce the dropped-exception failure the platform saw on real messy text. 32/32 here is an upper bound. Needs the LLM re-authored policies.
- Caveats: B1 faults are synthetic (aging evidence), the judge was told the freshness limit, n is 10 to 30 per row, one run.

Decision: keep the lexicon only as a cheap pre-filter, and route narrative-only claims to a judge arm through the ProofArm slot (certificate = judge verdict plus digest, unproven escalates). Next: build that arm and measure the verifier-first routing cost.
