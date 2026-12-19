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
| SAML-D, first 1.5M rows, temporal 70/30 split by account | AML account-level | any-rule flag: precision 2.2%, recall 72%, AUC 0.75; GBT on GFP-style features: precision 4.2%, recall 94%, AUC 0.90 (positive rate 0.7%). Per-typology rule recall 71-100% (weakest: Cash_Withdrawal 71%, Smurfing 77%, Bipartite 74%) |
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
* **SAML-D, all 9.5M rows** (run in the cloud container, 6 minutes for the software tier; local only, CC BY-NC-SA): any-rule flag precision 11.8%, recall 96.7%, AUC 0.89; LightGBM precision 27.5%, recall 99.98%, AUC 0.955 (temporal 70/30 by account, 2.4% positive accounts in test). On the first 1.5M rows LightGBM reaches AUC 0.929 against 0.904 for the stdlib GBT. The Spark run is waiting on your OK to download the file there.
* **ABM twin** (`twin/`, `fintwin serve`): `nyaya regtech --twin-url http://host:8800 [--twin-run RUN]` pulls a release over its REST API (`connectors/fintwin.fetch_release`) and trains on it; `scripts/regtech_twin.py` reports results split by laundering evasion level. Typology candidates now cover the twin's 14 laundering and benign types.
* **Twin, medium size seeds 7 and 11** (336 schemes each): laundering is never auto-cleared (0 of 168 on each seed) and 165 of 168 reach `alert` on both, the rest `review` (high evasion: 72 of 74 on seed 11). Benign look-alikes: 53 of 168 auto-cleared, 38 alerted (23% false alerts), the rest go to review. Where a benign pattern is within 0.2 of a laundering candidate (genuine trade vs over-invoicing needs invoice benchmarks) the case goes to review, never to clear. Typology top-1 is 105 of 168 for benign and 119 of 168 for laundering on seed 11; several laundering types overlap by construction (smurfing and mule scams, cycles and shell layering), the candidates list shows both.
* The case-level scoring was tuned while looking at twin seed 7 and finsynth seed 7; seed 11 of each is only a mostly-held-out check.

### Spark confirmation and a caveat on per-typology recall
The full SAML-D run was repeated on the Spark (20 cores, same code, 9.5M rows): LightGBM 358 s, precision 27.5%, recall 99.98%, AUC 0.955 (identical to the cloud run); stdlib GBT 277 s, precision 29.8%, recall 98.9%, AUC 0.956. The stdlib GBT is as good as LightGBM here, and LightGBM leans on one feature (`distinct_receivers`, 73% of gain), so treat the feature ranking with care.
Per-typology recall is now scored on the matching scenario: a laundering transaction counts as caught only when a scenario mapped to its typology (`EXPECTED` in `scripts/regtech_external.py`) fired on either endpoint account. The earlier any-alert figure (99.7-100%) was inflated because weak rules such as velocity fire on almost every account. Full 9.5M-row SAML-D, rules only (matching / any-alert):

| Typology | n | matching | any |
|---|---|---|---|
| Fan_In / Fan_Out | 364 / 237 | 99.5% / 97.5% | 100% |
| Bipartite, Cash_Withdrawal, Deposit-Send, Gather-Scatter | 383 to 1,334 | 96.8% to 98.6% | 99.7% to 100% |
| Scatter-Gather, Layered_Fan_Out, Layered_Fan_In | 338 / 529 / 656 | 93.2% / 92.1% / 90.2% | 100% |
| Smurfing | 932 | 45.3% | 100% |
| Behavioural_Change_2 / _1 | 345 / 394 | 28.7% / 15.2% | 100% |
| Cycle | 382 | 5.5% | 100% |
| Structuring | 1,870 | 0% | 100% |
| Single_large, Over-Invoicing | 250 / 54 | 0% | 100% |

Reading: the structuring rule looks for deposits just under a reporting threshold, which SAML-D's Structuring typology does not do, so it never fires; round-trip detection catches few cycles at SAML-D's time spacing; over-invoicing and profile mismatch need invoice benchmarks and declared income that SAML-D lacks. Those four are the real software-layer gaps here; the ML tier covers them at account level (P 29.8%, R 98.8%). "Stacked Bipartite" (spelled with a space in the data) has no mapping in this run.
