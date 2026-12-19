# Governance and compliance mapping

**Not legal advice.** Citations are from background knowledge unless marked; confirm against primary texts before relying on them. Application dates of the EU AI Act have been subject to change proposals; check the current position.

## 0. Scope statement
`finsynth` is a **fully synthetic, from-scratch simulator**. It is trained on and derived from **no** real personal or transaction data. Therefore the released data are not "personal data" (GDPR Art. 4(1), Recital 26) as long as no record relates to an identifiable natural person; residual risk is accidental name collision with a real person, mitigated by invented syllable names, reserved identifiers, and no real addresses/IDs. If anyone later derives a variant from real bank data, **every row of this document must be re-assessed** (see §6).

## 1. EU GDPR (Reg. 2016/679)
| Provision | How addressed |
|---|---|
| Art. 4(1), Recital 26 (anonymous information) | No source data; identifiers in reserved/invalid ranges; no singling out, linkage or inference route to a real person (WP29 Opinion 05/2014 criteria) |
| Art. 5 (minimisation, accuracy, purpose) | Only fields needed for fincrime testing; purpose documented in DATASHEET |
| Art. 25 (privacy by design), Art. 35 (DPIA) | No DPIA needed for synthetic-only; required before any real-data variant |
| Art. 22 / Art. 5(1)(a) transparency for automated decisions | Dataset is for testing decision-support; datasheet states limits |
| Art. 9 special categories | None generated. Fairness slicing by protected attributes is not supported in v0.1 (see AI Act Art. 10(5) note) |

## 2. EU AI Act (Reg. 2024/1689)
Fraud detection is carved out of the Annex III credit-scoring high-risk category (Recital 58); AML/sanctions screening is not itself listed in Annex III, but a bank deploying an agent that influences customer outcomes may fall under other categories or national rules. Treat the dataset as a tool for **evidence supporting a deployer's/provider's own obligations**:
| Article | Support provided |
|---|---|
| Art. 9 risk management | Seeded faults give a quantified test of agent-output defect detection |
| Art. 10 data governance (design choices, provenance, annotation, bias examination, gaps) | DATASHEET documents collection (simulation), labelling (by construction + oracle), known gaps; Art. 10(2)(f)-(g) bias examination is **not yet satisfied**: no demographic attributes are modelled; country_tier skew is configurable and disclosed |
| Art. 10(5) special categories for bias detection | Not used; synthetic data can be a safer route to bias testing, planned as a separate, documented extension |
| Art. 11 / Annex IV technical documentation | RESEARCH.md + DATASHEET.md + MANIFEST.json (hashes) + generator version/seed |
| Art. 15 accuracy, robustness | Per-class fault recall measurable on `agent_outputs` |
| Art. 50 transparency of synthetic content | All files carry synthetic markers; LLM-paraphrased narratives (when added) must be flagged `narrative_source=llm` |
| Art. 53/55 GPAI duties | Only relevant if an LLM is used in generation; none in v0.1 |

## 3. NIST
- **AI RMF 1.0 (AI 100-1)** — Govern/Map/Measure/Manage: datasheet (Map), quality report + oracle (Measure), versioned releases with hashes (Manage).
- **Generative AI Profile (AI 600-1)** — relevant when LLM paraphrase is added: confabulation, data privacy, information integrity risks; mitigations are claim-grounded rendering and provenance flags.
- **SP 800-188 (de-identification)** — states fully synthetic data still carry non-zero disclosure risk in general; here mitigated by absence of source data. Applies fully to a real-data-derived variant.
- **SP 1270 (managing bias in AI)** — informs the planned bias-slicing extension.

## 4. Banking and financial-crime guidance
| Source | Relevance |
|---|---|
| **SR 11-7 / OCC 2011-12** (US model risk) and **PRA SS1/23** (UK model risk) | Datasets support independent validation and benchmarking, outcome analysis, and challenger comparison; synthetic data must be documented as a limitation of validation, not a replacement for back-testing on production data |
| **EBA** guidelines on ML/TF risk factors, on internal governance, and on use of RegTech/ICT risk; **DORA (Reg. 2022/2554)** | Test data for third-party/ICT-tested tooling without exposing customer data |
| **BCBS 239** (risk data aggregation) | Lineage, completeness and accuracy documented via MANIFEST and quality report |
| **FATF Recommendations** (R.10 CDD, R.16, R.20 STR) and FATF/Egmont typology reports | Typology catalogue for scheme design; red flags in `schemes.jsonl` are paraphrased, generic, not copied from any report |
| **Wolfsberg Group** guidance on AI/ML in financial-crime compliance (2022) and on transaction monitoring | Principles: legitimate purpose, proportionate use, explainability, accountability: reflected in oracle-based explainable fault labels |
| **EU AML package** (AMLR 2024/1624, AMLA) and FinCEN SAR rules | SAR narrative elements (who/what/when/where/why/how) mirrored in claims; narratives are illustrative, not filings |
| **MAS FEAT / Veritas** (Singapore) | Fairness/ethics/accountability/transparency framing for the future bias extension |

## 5. Responsible-use rules for dataset consumers
1. Do not claim real-world performance from results on this data alone.
2. Do not attempt to match records to real people; report any suspected real-person collision to the maintainers.
3. State dataset version and seed in any report.
4. Not for training a production model without validation on production data (SR 11-7 / SS1/23 expectations).

## 6. If a real-data-derived variant is ever built
Needs: lawful basis and purpose compatibility (GDPR Art. 6, 89), DPIA, DP training (ε reported) or equivalent, distance-to-closest-record and membership-inference audits, bank data-owner and MLRO approval, tipping-off/confidentiality review for SAR-related content (SAR existence is confidential in many jurisdictions), and a fresh datasheet.

## 7. Open decisions for the owner
- Data licence: CC BY 4.0 chosen; alternative CDLA-Permissive-2.0 (data-specific) or CDLA-Sharing-1.0 (matches AMLworld).
- Whether to host releases on Hugging Face / Zenodo (DOI) in addition to GitHub.
