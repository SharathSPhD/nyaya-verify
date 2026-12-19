# fintwin governance map

**Not legal advice.** Citations are from background knowledge unless marked *(checked)*, meaning confirmed by a web search in this session; confirm against primary texts before relying on them. This file extends `dataset/docs/GOVERNANCE.md` (the data pillar's map); read both. Where they differ, the stricter rule applies.

## 0. What the twin is
A **fully synthetic, from-scratch agent-based simulator**. No real customer, transaction or account record is read or reproduced. Real data enter only as **aggregate calibration inputs** (country-level statistics, counts), so the output is not personal data under GDPR Art. 4(1) and Recital 26, provided no record relates to an identifiable natural person.

## 1. Inputs and licences
| Input | Used as | Licence / status | Control |
|---|---|---|---|
| World Bank Open Data (GDP per capita, population, Gini, account ownership, internet use, remittances, trade, credit) | Country attributes that shape the agents | CC BY 4.0 for open datasets *(checked via the project's data register)*; per-indicator terms should be rechecked on refresh | Snapshot `data/snapshots/worldbank.json` carries source, URL, fetch date and indicator years |
| OFAC SDN list (US Treasury) | **Aggregates only**: entries per country, per programme, per type | US government publication; the data thread's register lists its terms as unverified | Individual names are **not stored or released**. The watchlist is synthetic and only its country, type and programme mix follows OFAC aggregates |
| OpenSanctions, AMLworld, SAML-D | **Not used** | CC BY-NC, CDLA-Sharing, CC BY-NC-SA: cannot be bundled in a CC BY release | External benchmarks only, run locally |

The twin never calls a paid or hosted LLM. Any LLM-written narrative added later must be flagged `narrative_source=llm` (AI Act Art. 50, NIST AI 600-1).

## 2. GDPR (Reg. 2016/679)
| Provision | How addressed |
|---|---|
| Art. 4(1), Recital 26 | Invented syllable names, reserved identifiers (`XX00SYNT` IBANs, `@example.invalid`, `+1-555-01xx`), no real addresses or IDs. A check (`no_accidental_list_match`) asserts no customer equals a watchlist entry by name and date of birth unless it was deliberately planted. Very common given names (e.g. a dozen) are used on purpose to create realistic namesake alerts; they cannot identify anyone without further data |
| Art. 5 minimisation / purpose | Only fields needed for fincrime testing; purpose stated in the datasheet |
| Art. 9 special categories | None generated. No demographic attributes, so fairness slicing is **not yet possible** (see §3) |
| Synthetic data and anonymity | Treated as a risk, not a guarantee: recent work argues generation methods alone do not ensure anonymity and the generator must be assessed too *(checked, secondary source)*. Here there is no training data, so there is nothing to memorise; the residual risk is name collision |
| Real-data variant | If anyone calibrates on bank data, `dataset/docs/GOVERNANCE.md` §6 applies in full (DPIA, DP, tipping-off review) |

## 3. EU AI Act (Reg. 2024/1689)
Fraud detection is carved out of the Annex III credit-scoring category; AML screening is not itself listed, but a deployer's agent can fall under other categories or national rules. The twin is a **test and evidence tool**.
| Article | Support |
|---|---|
| Art. 9 risk management | Seeded typologies and decoys give a quantified test of agent defects |
| Art. 10 data governance | Collection (simulation), calibration sources, known gaps and bias limits are documented here and in `quality_report.json`. Art. 10(5) lets providers process special-category data for bias detection only if synthetic or anonymised data cannot do the job *(checked, annotated text, verify in the Official Journal)*, so a bias-testing extension should be built **on the twin first** |
| Art. 11 / Annex IV | Manifest with hashes, model version, seed, open-data provenance |
| Art. 15 accuracy and robustness | Per-typology recall and decoy false-alert rates from the platform vetting run |
| Art. 50 transparency | Releases are marked `source=abm-twin`; synthetic markers in every table |

**Known gap:** no protected attributes are modelled, so Art. 10(2)(f)-(g) bias examination is not satisfied. Jurisdiction tiers are a modelling construct (see §6), disclosed as such.

## 4. NIST
AI RMF 1.0 (Govern, Map, Measure, Manage): this document and datasheet (Map), `/v1/vet` and calibration checks (Measure), versioned releases (Manage). AI 600-1 (generative AI profile) applies when LLM agents or paraphrase are added. SP 800-188: no source data, so de-identification does not apply, but its disclosure-risk framing does to any real-data variant.

## 5. Banking and financial-crime guidance
- **Model risk (SR 11-7, OCC 2011-12, PRA SS1/23):** the twin supports independent validation and challenger comparison. Synthetic results are a limitation of validation, never a replacement for back-testing on production data.
- **FCA synthetic data work:** the FCA's 2022 call for input and the 2023 feedback statement name fraud and AML as key synthetic-data use cases and ask for governance frameworks and standards *(checked)*; the AML synthetic data project with the Alan Turing Institute is the UK reference point.
- **FATF Recommendations, Wolfsberg, EBA, AMLR 2024/1624, MAS FEAT:** typologies are paraphrased generic patterns, not copied from any report; narratives are illustrative, not filings.
- **DORA / BCBS 239:** no customer data exposure for tool testing; lineage via manifest.

## 6. Sensitive modelling choices
- **Jurisdiction tier (A/B/C)** is derived from OFAC list density per capita, financial exclusion, internet access and trade-hub status. It can read as a statement about countries. It is a **simulation parameter**, not a risk rating, and the UI says so.
- **Criminal organisations are located by that exposure index**, which is why lower-income, sanctioned-adjacent jurisdictions appear more often in the data. That is a modelling assumption and must not be quoted as a finding about real places.
- **Sanctions-evasion schemes** name only synthetic entities. The controller is a synthetic watchlist entry.

## 7. Consumer rules
1. Do not claim real-world performance from twin results alone. 2. Do not match records to real people. 3. State twin version, seed and release hash in reports. 4. Do not train production models on it without validation on production data. 5. Re-assess this map before any real-data input is added.
