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
* Double Metaphone is a subset; Arabic/CJK/Indic transliteration is not built; no real watch lists are bundled.
* No vendor internals were available; the design follows public method descriptions (docs/REGTECH_RESEARCH.md).
