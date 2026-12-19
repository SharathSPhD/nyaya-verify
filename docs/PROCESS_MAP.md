# Process map: from data to verified decision

The full ecosystem has five layers. Each layer only reads from the one before it, so any layer can be swapped
(a bank's own screening engine, a different model, another agent framework) without touching the rest.

```
 DATA ──► SOFTWARE ──► ML ──► AI (agents + harness) ──► VERIFICATION ──► action / human
 finsynth   deterministic   scoring &    LLM agents decide,      Navya-Nyaya checks      accept | repair |
 ABM twin   modules         anomaly      cite evidence ids       the argument against    escalate | reject
 bank feed  (rules, fuzzy   models       via MCP/REST tools      the case record + policy
            match, graph)
```

| Layer | What it is | Code | Contract |
|---|---|---|---|
| 1 Data | Cases, transactions, watch lists, gold labels. Synthetic finsynth release, the ABM twin API, or a bank export | `dataset/`, `nyaya_verify.datasets`, `regtech/data.py` | dataset connector (`cases()`), finsynth CSV release |
| 2 Software | Deterministic RegTech modules, no model inside: screening (Levenshtein, Jaro-Winkler, token-set, Soundex/Metaphone/Double Metaphone subset, transliteration), AML (structuring, pass-through, fan-in/out, velocity, profile mismatch, round-trips, layering chains, PageRank, components), fraud (velocity, amount, new device/country, impossible travel, shared-device rings) | `regtech/textsim.py`, `screening.py`, `aml.py`, `fraud.py`; thresholds in `configs/regtech.yaml` | typed outcomes with rule ids, component scores and txn ids |
| 3 ML | One model per module: GBT (depth-1 boosting), logistic, robust anomaly; trained on finsynth, saved as JSON; combined with the rule score (`max` or `mean`) | `regtech/ml.py`, `train.py`, `nyaya regtech --out models/regtech` | `MLTier.score(row)`; any external model plugs in via the same interface |
| 4 AI | Agents (Claude Agent SDK, LangGraph, OpenAI Agents, AutoGen, CrewAI, Hermes, Claude Code) call the modules as tools, read the evidence, and write a structured argument | `POST /v1/regtech/{screen,aml,fraud}`, MCP tools `regtech_*`, `integrations/`, `examples/agents/` | tool output includes `evidence[]` documents the agent attaches to its case |
| 5 Verification | The agent's argument is checked against the case record and policy pack; typed findings drive repair or escalation | `core/`, `POST /v1/verify/{domain}`, MCP `verify_decision` | `accept | repair | escalate | reject` + hash-chained audit |

## How a decision flows (screening example)
1. Data: a customer record arrives (finsynth case or bank feed).
2. Software: `regtech_screen` returns ranked hits, each with component scores and the matched alias.
3. ML: a gradient-boosted disposition model scores each hit; it can clear a weak review-band hit.
4. AI: the agent reads hits and evidence `RT-SCR`, decides (clear / escalate / file), and cites evidence ids.
5. Verification: the verifier rejects arguments that cite stale, contradicted or absent evidence, or rely on an
   unsearched negative. The regtech evidence is additive: it never changes the verdict of a sound argument
   (tested), and an argument that ignores a strong regtech alert is a finding a policy pack can require.

## Feedback loop
Verifier findings on agent output become labelled gaps (`gap` issues); regtech false positives and misses
become training rows for layer 3 and rule changes for layer 2; the data layer (finsynth, ABM) gets new
typologies where the software and ML tiers disagree.

## Evidence contract
Regtech evidence has ids `RT-SCR`, `RT-AML`, `RT-FRD`, `source: regtech.<module>`, and facts prefixed `rt_`
(`rt_screen_score`, `rt_aml_scenarios`, `rt_aml_txn_ids`, `rt_fraud_rules`, ...). The prefix keeps them apart from the
shared feature catalogue, so existing packs are unaffected until a pack adopts a fact explicitly.

## Running it
```
pip install -e ".[dev]"
nyaya regtech --out models/regtech        # train the ML tiers on dataset/releases/v0.1-small, prints metrics
nyaya serve                               # POST /v1/regtech/screen | aml | fraud
nyaya mcp                                 # tools regtech_screen, regtech_aml, regtech_fraud, verify_decision
```
Heavy training (large releases, LightGBM/XGBoost) belongs on the Spark; export the model behind
`predict_proba` and wrap it in `MLTier` (see `regtech/ml.py` docstring).

## Honest limits
* finsynth is synthetic and saturates easily: fraud AUC 1.0 and screening 0.999 on held-out rows say the dataset
  is easy (and that `country_match`/`dob_match` dominate screening), not that the models are production-grade.
  AML is the informative module (ML AUC about 0.96 vs 0.72 for any-rule).
* Screening alerts in finsynth are already name-near candidates, so the rule baseline there flags everything;
  the ML tier's gain is false-positive reduction, not discovery.
* Transliteration is lossy: Arabic and Hebrew (no short vowels, matched through consonant skeletons), Indic abugidas, Kana, Hangul, and Han characters (built-in table of common characters; `pypinyin` is used when installed). No real watch lists are bundled.
* No vendor internals were available; the design follows public method descriptions (docs/REGTECH_RESEARCH.md).

## External benchmarks (run locally, data not bundled; `scripts/regtech_external.py`)
Licences: SAML-D is CC BY-NC-SA 4.0 (non-commercial), PaySim is MIT per its mirror card; neither is redistributed here.
Only aggregate numbers are committed (`results/regtech/external-*.json`).

| Dataset | Module | Result |
|---|---|---|
| SAML-D, first 1.5M rows, temporal 70/30 split by account (superseded: see the corrected protocol below) | AML account-level | any-rule flag: precision 2.2%, recall 72%, AUC 0.75; GBT on GFP-style features: precision 4.2%, recall 94%, AUC 0.90 (positive rate 0.7%). Per-typology rule recall 71-100% (weakest: Cash_Withdrawal 71%, Smurfing 77%, Bipartite 74%) |
| PaySim, all 6.36M rows, chronological split | fraud (tabular) | GBT precision 99.8%, recall 99.5%, AUC 0.9998; leans on a balance-arithmetic artefact (`dest_delta_err`, `drain`), so PaySim says little about real fraud |

Lesson: on a harder, imbalanced AML set the rule tier alone is almost all false positives; the ML tier roughly doubles
precision at higher recall but is still far from deployable at 0.7% prevalence. finsynth is easy by comparison.

## Case-level typologies (issues 50 and 51)
`regtech/typology.py` scores ten candidate typologies per case (six laundering, four benign look-alikes) from
regularity, equal-amount, counterparty diversity, closed-flow and cash features, exposed as `rt_aml_typologies`,
`rt_aml_top_typology`, `rt_aml_case_disposition`. Over-invoicing: `AMLMonitor.over_invoicing` (needs a benchmark per
payment) plus a per-format reference-median outlier signal (`RegTech.fit_reference`). On finsynth schemes: top-1
typology 238/250 (seed 7) and 235/250 (seed 11, designed on seed 7); laundering schemes alerted 145-147/150; benign
look-alikes cleared 95-97/100. A scheme-level ML model (`aml_case`) scores AUC 1.0 on seed 11, which mostly shows the
generator's regularity artefacts are learnable.

## Round 3: full-size SAML-D, LightGBM, ABM twin
* **LightGBM backend** (`kind: lightgbm`, optional `pip install lightgbm`; `nyaya regtech --kind lightgbm`). Same `MLTier` interface, model saved as LightGBM's text dump inside the JSON.
* **SAML-D, all 9.5M rows (superseded by the corrected windowed protocol below; do not cite these figures)** (run in the cloud container, 6 minutes for the software tier; local only, CC BY-NC-SA): any-rule flag precision 11.8%, recall 96.7%, AUC 0.89; LightGBM precision 27.5%, recall 99.98%, AUC 0.955 (temporal 70/30 by account, 2.4% positive accounts in test). On the first 1.5M rows LightGBM reaches AUC 0.929 against 0.904 for the stdlib GBT. The Spark run is waiting on your OK to download the file there.
* **ABM twin** (`twin/`, `fintwin serve`): `nyaya regtech --twin-url http://host:8800 [--twin-run RUN]` pulls a release over its REST API (`connectors/fintwin.fetch_release`) and trains on it; `scripts/regtech_twin.py` reports results split by laundering evasion level. Typology candidates now cover the twin's 14 laundering and benign types.
* **Twin, medium size seeds 7 and 11** (336 schemes each): laundering is never auto-cleared (0 of 168 on each seed) and 165 of 168 reach `alert` on both, the rest `review` (high evasion: 72 of 74 on seed 11). Benign look-alikes: 53 of 168 auto-cleared, 38 alerted (23% false alerts), the rest go to review. Where a benign pattern is within 0.2 of a laundering candidate (genuine trade vs over-invoicing needs invoice benchmarks) the case goes to review, never to clear. Typology top-1 is 105 of 168 for benign and 119 of 168 for laundering on seed 11; several laundering types overlap by construction (smurfing and mule scams, cycles and shell layering), the candidates list shows both.
* The case-level scoring was tuned while looking at twin seed 7 and finsynth seed 7; seed 11 of each is only a mostly-held-out check.

### SAML-D, corrected protocol (review issue 79) — supersedes every SAML-D number above
The numbers above (LightGBM P 27.5%, R 99.98%, AUC 0.955; GBT AUC 0.956) came from features and labels computed over the whole period, split by account. An account's features then included the laundering activity itself and the future of the prediction time, so they overstated what a deployed model sees. They should not be cited.

Protocol now (`scripts/regtech_external.py samld`, all 9.5M rows): transactions are ordered by time and cut into consecutive windows, train 50% / validation 20% / test 30% (4.75M / 1.90M / 2.85M transactions). Rules, account features and labels of each window use only that window's transactions (a label is "account is an endpoint of a laundering transaction in the window"). The model is fitted on the train window, the alert threshold is the best-F1 point on the validation window and is frozen, then applied once to the test window. Negatives are subsampled to about 8,000 in training only. Test positive rate 0.53% (2,753 of 516,308 accounts); a random ranking has PR-AUC 0.0053.

| Test window | precision | recall | ROC AUC | PR-AUC | precision at recall 50% / 80% / 90% |
|---|---|---|---|---|---|
| Rules, any alert | 1.8% | 62.7% | 0.72 | 0.015 | n/a |
| Stdlib GBT (frozen threshold) | 9.7% | 62.4% | 0.930 | 0.070 | 8.8% / 6.4% / 3.0% |
| LightGBM (frozen threshold) | 31.8% | 43.2% | 0.983 | 0.287 | 29.8% / 19.2% / 8.3% |

Alert budget (LightGBM): reviewing the top 0.5% of accounts (2,581) finds 32.3% of laundering accounts at 34.4% precision; the top 5% finds 89.1% at 9.5%. LightGBM still leans on `distinct_receivers` (71% of gain), so it is a strong but narrow signal. Per-typology rule recall (matching scenario fired on an endpoint, test window): Structuring 99.8%, Cycle 99.1%, Fan_Out 100%, Fan_In 99.0%, Bipartite 96.8%, Gather-Scatter 96.0%, Smurfing 95.0%, Scatter-Gather 88.8%, Layered 78-81%, Deposit-Send 80.1%, Cash_Withdrawal 67.9%, Stacked Bipartite 52.9%, Behavioural_Change 64.7% and 81.8%, Over-Invoicing and Single_large 0%.

How the four gaps were closed, with established methods: Smurfing and Structuring by CTR-style cash aggregation (repeated sub-threshold cash deposits summing past the reporting threshold) and a 30-day fan-in horizon next to the 7-day one; Cycle by relaying-chain tracing, since SAML-D's "Cycle" is a 10+ hop relay with decaying amounts over weeks rather than a closed loop (`chain_max_gap_days`, 30-day total window); Behavioural change by profile-deviation monitoring (robust z-score on the account's own history plus new counterparties). Rule thresholds were tuned only on a slice of the train period (first 2.5M rows), then frozen; the final test window was run once, with one later correction: the typology map for Behavioural_Change, which I had left out of `EXPECTED`, was fixed after the first test run (that run showed 0% and 20% for it because the scenario was not mapped; no threshold changed). Typology mapping for Structuring (many senders into one receiver, so `fan_in` counts) and Cycle (relay chain) was chosen from a train-slice look at the data. Sensitivity (`scripts/regtech_sensitivity.py`, train slice, each threshold at 75% and 125%): the union of rules moves by under 0.2 points of recall and under 0.1 point of precision for every threshold tried; the rules alone stay weak (precision about 1.3%), which is why the ML tier matters.

### Reconciling the two SAML-D LightGBM results (review issue 128)
Two numbers existed for the same data: PR-AUC 0.287 above (PR 101) and 0.620 in `results/saml-d-v0.1.md` (PR 115, Pivot thread). Both are leak-free per-window detection, so neither was wrong; they differ in three settings. `scripts/regtech_saml_reconcile.py` runs every combination on the same data (threshold-free PR-AUC, test prevalence 0.53% for the 30% window and 0.61% for the 40% window):

| split | features | model | PR-AUC | ROC AUC |
|---|---|---|---|---|
| A: train 50%, test last 30% | aggregates | small (15 leaves, 200 rounds, 8,000 sampled negatives) | 0.290 | 0.984 |
| A | aggregates | big (63 leaves, 300 rounds, all negatives) | 0.399 | 0.985 |
| A | aggregates + per-format counts | small | 0.380 | 0.989 |
| A | aggregates + per-format counts | big | 0.499 | 0.989 |
| B: train 60%, test last 40% | aggregates | small | 0.336 | 0.988 |
| B | aggregates | big | 0.496 | 0.990 |
| B | aggregates + per-format counts | small | 0.385 | 0.991 |
| B | aggregates + per-format counts | big | **0.616** | 0.994 |

The 0.287 run is cell one (0.290 reproduced) and the 0.620 run is the last cell (0.616 reproduced). The gap decomposes into: model setup (+0.10 to +0.16: using all negatives with a larger model, not 8,000 sampled ones), features (+0.05 to +0.10: per-payment-format counts), and split (+0.03 to +0.05: B trains on more and tests on a longer window, so more laundering is complete in the test window). Level (transaction versus account) is the same in both: account-level labels and aggregates.

**Agreed protocol and number.** Account-level detection within a time window: features and labels of each window come from that window's transactions only; train on the first 60%, test on the last 40%; aggregates plus per-format counts; LightGBM with 63 leaves, 300 rounds, all negatives. Headline: **PR-AUC 0.62, ROC AUC 0.994** (random 0.006); at a fixed 0.5 threshold precision 27.6%, recall 90.1%. The software-layer rules and the MLTier defaults in this repo use the smaller setup, so quote 0.29 for the shipped `MLTier` and 0.62 for what a tuned LightGBM reaches. Caveats that apply to both: this is detection of laundering already inside the window, not forecasting, and features such as `distinct_receivers` include the laundering transactions themselves; the thresholds of the new rules were tuned on the train period only but the typology mapping was fixed after seeing a test run (disclosed above); the project has seen SAML-D, so it is not blind. Typology recall in this document is matching-scenario recall on the test window; the "any alert" variant is inflated and is not used.

Still open: Over-Invoicing and Single_large need invoice benchmarks and declared income, which SAML-D does not carry; Behavioural_Change_1 and Stacked Bipartite are partial. The 70/30 account split numbers earlier in this file (first 1.5M rows) are likewise superseded by this protocol.
