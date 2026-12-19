# RegTech methods survey and what we build from it

Scope: what screening, AML transaction-monitoring and fraud systems typically do, in the **software tier**
(deterministic rules and algorithms) and the **ML tier** (scoring, anomaly, graph). Status: desk research from
public sources (links at the end). Vendor internals (Actimize, Verafin, Feedzai, Fircosoft, World-Check) are
proprietary and were **not found in public documentation**; where they appear below it is only as "typical",
inferred from open material. The user's own "RegTech project context" does not exist in an accessible form,
so this survey replaces it. Swap in a different tier list through `configs/regtech.yaml`.

## 1. Sanctions / PEP / adverse-name screening

| Tier | Typical method | Evidence | Built here |
|---|---|---|---|
| Normalise | case/accents/punctuation, transliteration (Cyrillic, Greek; Arabic/CJK need dictionaries), honorific and legal-suffix removal, variant tables (Mohammed/Muhammad) | Bank of Scotland Cyrillic fine; OpenSanctions notes no single canonical name, organisation suffix and symbol lists | `textsim.normalize`, `transliterate`, company-suffix stripping |
| Block | phonetic keys, n-gram or prefix indexes so 1M entries are not all scored | standard in matching engines (yente uses an index then scores) | double-metaphone, Soundex and 3-char prefix inverted index |
| Score | blend of edit distance (Levenshtein/Damerau), Jaro-Winkler, token-set/sort, n-gram, phonetic | all vendor guides; thresholds are bands (about 0.80-0.92 review, above alert); no vendor publishes accuracy | six-component weighted blend, config-driven bands |
| Context | date of birth, country, ID numbers adjust the score; aliases scored separately | OpenSanctions: screening often has name only, so partial matches must be flagged | DOB (fuzzy year), country, alias scoring |
| Explain | per-component scores, matched alias, reason | regulators need auditable decisions; OpenSanctions prefers explainable methods over LLMs | `Hit.components` |
| ML tier | supervised alert-disposition model (true match vs false positive) on component scores and context features, to cut false positives while keeping recall | common "alert scoring / auto-closure" product category | `regtech.ml` logistic + boosted stumps on screening features |

Not built (listed so nobody assumes it): Arabic, CJK and Indic script transliteration beyond Cyrillic/Greek;
full Double Metaphone (we ship a documented subset); embedding-based matching; list ingestion (OpenSanctions
data is CC BY-NC, see `dataset/docs/PUBLIC_DATA.md`).

## 2. AML transaction monitoring

Typical software tier is a **scenario library** with thresholds, tuned above/below the line, then tiered
escalation (L1 flag, L2 review, L3 investigation and SAR decision).

| Scenario | Definition used | Source basis |
|---|---|---|
| Structuring / smurfing | repeated cash deposits just under a reporting threshold, summing over it in a window; FinCEN Ruling 2005-6 says multi-day sub-threshold deposits are structuring even if not aggregated for a CTR | FinCEN |
| Rapid movement / pass-through | inflow followed by outflow of most of it within hours or days, no retained balance | FATF-style red flags, training material |
| Fan-in / fan-out | many distinct counterparties paying in (or receiving from) one account in a window | typology guides |
| Velocity | count and value over sliding windows vs customer profile | all vendors |
| Profile mismatch | activity vs declared income / segment | KYC-driven rules |
| Dormant-to-active, high-risk geography, round amounts | simple thresholds | typology guides |
| Graph | cycles (round-tripping), scatter-gather, layering chains, degree/PageRank, connected components | IBM AMLworld and Graph Feature Preprocessor (GFP: vertex statistics, simple-cycle counts, 6-hour windows for scatter-gather, 1-day for the rest) |

ML tier in the literature: LightGBM/XGBoost on engineered graph features (GFP) is the strong baseline; GNNs
(GIN, PNA with edge features) are the research frontier. Account IDs are excluded from features to prevent
memorising accounts. We follow that: gradient-boosted trees over GFP-style features, no account IDs.

Built: `regtech.aml` (rules + graph) and `regtech.ml` (GBT on the same features).

## 3. Fraud

| Tier | Typical method | Built here |
|---|---|---|
| Rules | velocity (counts and uniques per 1h/24h/7d), amount vs customer average, new device, new country, high-risk MCC, card-not-present | `regtech.fraud` rules |
| Device | fingerprint reuse across accounts: one device on many cards is a ring signal | shared-device ring check |
| Geo | impossible travel: haversine speed between consecutive events above about 1,000 km/h | haversine + speed rule |
| Rule engine output | risk modifier + triggered rule ids + hard-block flag, added to the ML score | `FraudScore(rules, score, block)` |
| ML tier | gradient-boosted trees on behavioural features (the usual primary model), unsupervised anomaly for "does this look like this customer", shadow mode for new models, P99 under 100 ms | GBT + robust per-customer anomaly; latency measured in tests |

## 4. Cross-cutting patterns we adopt
* Every alert carries rule ids, evidence ids and component scores (explainability is a regulatory need).
* Config-driven thresholds; tuning is a YAML change, not code.
* ML never replaces rules silently: final score = rule signal + model score, both exposed.
* Models are trained on finsynth labels only and saved as JSON with their training manifest hash.
* The software and ML outputs reach agents as **evidence** (`source: regtech.*`) before the verification layer.

## 5. Sources
* Name matching: [OpenSanctions on name matching](https://www.opensanctions.org/articles/2025-06-24-name-matching), [yente](https://www.opensanctions.org/docs/yente), [Oracle matching guide](https://docs.oracle.com/en/industries/financial-services/ofs-analytical-applications/customer-screening-cloud/25.11.01/csmat/matching-guide.pdf), [Sanctionscanner fuzzy matching](https://www.sanctionscanner.com/knowledge-base/fuzzy-matching-in-anti-money-laundering-screening-how-name-matching-algorithms-work-1445), [Cyrillic transliteration case](https://dev.to/verifex/bank-of-scotland-was-fined-ps160k-for-a-cyrillic-transliteration-failure-heres-the-technical-3h5m)
* AML: [FinCEN Ruling 2005-6 on structuring](https://www.fincen.gov/sites/default/files/administrative_ruling/fincenruling2005-6.pdf), [Scalable Graph Learning for AML](https://arxiv.org/pdf/1812.00076), [AMLworld](https://arxiv.org/pdf/2306.16424), [Graph Feature Preprocessor](https://arxiv.org/pdf/2402.08593), [typology vs red flag](https://www.flagright.com/insight/money-laundering-typologies)
* Fraud: [fraud rules engine and ML hybrid design](https://www.techinterview.org/post/3233472827/lld-fraud-detection-system/), [Trackly rule-based anomaly detection](https://arxiv.org/pdf/2601.22800), [SEON fraud rules](https://seon.io/resources/fraud-rules-for-fintechs/)

Caveats: several sources are vendor blogs or training pages; thresholds quoted there are examples, not
standards. Our defaults are calibrated on finsynth only and say nothing about real portfolios.
