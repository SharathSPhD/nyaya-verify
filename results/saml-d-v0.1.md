# SAML-D: upstream layers only (software/rules vs ML). Not a verification-layer result.

Pipeline buckets (user, 2026-12-19): software/rules -> ML -> LLM agents -> AI verification layer (Nyaya, antt). This note compares two
upstream buckets for the detection stage. Nyaya and antt take no part in it; they are evaluated on agent outputs (blind-faults rounds).

Data: SAML-D via `finsynth-external saml-d` (CC BY-NC-SA, local only, nothing committed). 9,504,852 txns, 855,460 accounts, 7,902 laundering accounts.
Frozen rules: configs/rulesets/aml_graph_rules.yaml (sha256 e4f33984...), committed before the run (59a5237). Detector: experiments/ledger_detect.py (same windows and facts as twin_detect.py, vectorised). Cash formats normalised by lowercasing ("Cash Deposit" -> cash_deposit): an input adapter, no threshold touched. Currencies are not converted (SAML-D has several).

| run | population | flagged | precision | recall | lift over flag-all | precision at 0.9% prevalence |
|---|---|---|---|---|---|---|
| rules, scale 1.0 | full period | 37.6% of accounts | 0.0216 | 0.877 | 2.33 | 0.021 |
| rules, thresholds -25% | full period | 38.1% | 0.0214 | 0.882 | 2.31 | 0.021 |
| rules, thresholds +25% | full period | 34.5% | 0.0213 | 0.794 | 2.31 | 0.021 |
| rules, scale 1.0 | last 40% of time (test half) | 37.6% | 0.0134 | 0.820 | 2.18 | 0.020 |
| LightGBM (account aggregates, train first 60%) | test half | thr 0.5: 12,072 | 0.263 | 0.900 | PR-AUC 0.620, ROC-AUC 0.993 | 0.344 |

LightGBM top-k on the test half: top 1,000 precision 0.891 (lift 145), top 5,000 0.461 (lift 75, recall 0.653), top 20,000 0.168 (recall 0.956).

Rules recall by typology (full period): cycle 373/384, fan-out 827/847, structuring 1,875/1,945, smurfing 520/530, rapid pass-through 1,003/1,035, bipartite 264/266; behavioural change 1 and 2 only 36/447 and 34/404 (not graph shapes).

Reading: as a detector the rules layer is weak at SAML-D scale (the rules are typology labellers on isolated schemes, the issue 74 concern); the ML layer is the right detector. Rules remain useful upstream as explanations and as typed features for the agent. Sensitivity of +-25% moves recall, not precision.
Caveats: LightGBM labels are per-half (account on a laundering txn in that half); the regtech thread has seen SAML-D, so it is not blind for them; no GNN or FlowScope-style baseline yet; GFP/twin-detect Spark runs on finsynth/twin data still running.

## Protocol and definitions (reconciled with review issue 128)
- LightGBM protocol (headline): account-level aggregates plus per-payment-format counts, 63 leaves, all negatives, train on the first 60% of transactions by time, test on the last 40%, features include the laundering transactions' own amounts and counterparties (detection inside the window). PR-AUC 0.62, ROC-AUC 0.993. The shipped small MLTier on a 50/30 split with 15 leaves and 8,000 sampled negatives gives about 0.29; gap sources measured by the platform thread: model setup +0.10 to +0.16, per-format features +0.05 to +0.10, split +0.03 to +0.05.
- "Recall by typology" rows are ANY-ALERT recall: an account counts as flagged if any rule fired in any window, whether or not the fired typology matches the labelled scenario. Matching-scenario recall was not computed here (the rules' typology names only partly map to SAML-D's).
- Prior exposure: the project has seen SAML-D, so this is not a blind result.
