# Pillar 1 report: Data

Status as of 2026-12-19, repository `SharathSPhD/nyaya-verify`, `main` at 7aa02cc. Every number below is copied from a result file in the repo (named beside it). Where a number is generator-internal or circular, the text says so. Companion reports: [Platform](02-platform-pillar.md), [Verification](03-verification-pillar.md); open problems across all three are in [04-open-issues-and-roadmap.md](04-open-issues-and-roadmap.md).

## 1. Purpose and scope

The data pillar supplies cases, evidence and gold labels for three fincrime domains (sanctions/PEP screening, AML transaction monitoring, card and account fraud) so that the platform and verifier can be scored with exact ground truth, including **seeded faults in agent outputs**. It has four sources, all feeding one schema:

| Source | Where | What it is | Licence |
|---|---|---|---|
| **finsynth** | `dataset/` (stdlib Python) | Deterministic generator from `(size, seed)`; planted typologies, decoys, agent outputs with seeded faults | code MIT, data CC BY 4.0 |
| **fintwin** | `twin/` | Agent-based digital twin of 209 jurisdictions with REST `/v1` API and map frontend; same schema, same integrity gate | same |
| **Templates** | `templates/{dev,test,fresh}` | 788 independently authored decision policies (each its own attributes, thresholds, rules, versions, rival pairs) that a generic sampler turns into worlds | repo |
| **External benchmarks** | `/tmp` only, never committed | PaySim, SAML-D (CC BY-NC-SA, non-commercial), used only to test the ML tier | their own |

Nothing real is modelled. No real person or institution appears; identifiers use reserved or invalid ranges; names are composed from invented syllables (`dataset/docs/DATASHEET.md`).

## 2. finsynth

### 2.1 Design
Deterministic simulation, stdlib only, `finsynth --size {tiny,small,medium,large} --seed N`. Outputs `aml/`, `screening/`, `fraud/`, `agent_outputs/`, `quality_report.json`, `MANIFEST.json` (sha256 per file); CI regenerates and compares the manifest. Labels are by construction (the generator knows which transactions belong to which scheme). Agent-output faults are applied to typed claims and the text is rendered from the claims. An **independent oracle** (`oracle.py`) recomputes every checkable claim from the raw tables, and a release is accepted only with zero oracle/label disagreements and zero integrity violations.

Contents: six laundering typologies and four benign look-alikes (AML); watch list, customers, alerts with variant-name true matches and namesake false positives (screening); three fraud scenarios and two legitimate look-alikes; 12 AML and 4 screening seeded fault classes plus controls.

### 2.1b Large size (PR 91)
`finsynth --size large` now generates in about 2 minutes on one core (it ran over 30 minutes before): three quadratic loops were fixed (per-scheme transaction index rebuilds, per-take account-pool filtering, fraud scenario labelling). Releases up to `medium` are byte-identical (checked on v0.1, v0.3, v0.4); **`large` uses rejection sampling and is not seed-for-seed comparable with earlier releases, so do not mix them.**

### 2.2 Releases in the repo
| Release | What it adds |
|---|---|
| v0.1-small | baseline three domains, seeded faults (PR 25) |
| v0.2-policies | policy documents and outcome histories with **planted upadhi** (hidden-condition rules), derived from the Pivot templates with 0 model calls (PR 38; dev slice checked in) |
| v0.3-variants-small | unseen graph variants: `split_hops` cycles, `long_dwell` pass-through |
| v0.4-extended-seed23-small | unseen `smurfing_fan_in/two_collectors` and related variants, different seed |

### 2.3 Governance
`dataset/docs/GOVERNANCE.md` maps GDPR (fully synthetic from scratch, so no DP needed; any variant derived from real data needs the section 6 review), EU AI Act (Art. 10 data governance, Art. 50 provenance flag `narrative_source=llm` for any model-written text), NIST AI RMF and banking model-risk practice. `DATASHEET.md` follows the Gebru format. `PUBLIC_DATA.md` records every open source considered: GeoNames is used (calibration of coordinates); OpenSanctions is excluded (CC BY-NC); AMLworld (share-alike) and SAML-D (non-commercial) are external benchmarks only.

### 2.4 Known limitations (from the datasheet, still true)
Clean typologies (simple rule baselines reach 96 to 100% recall), deliberately enriched prevalence (about 5% of AML transactions in `small`), single currency, grammar-rendered narratives, no demographic attributes, no human labels, evasion labels all "none" in finsynth. It is **not** a basis for estimating real-world detection rates.

## 3. fintwin (agent-based digital twin)

### 3.1 What it is
Standalone application (`fintwin generate | serve | refresh`), dependency-free, deterministic. Countries are calibrated from World Bank statistics (GDP per capita, population, Gini, account ownership, remittances, trade, credit) plus sanctions-list density from OFAC aggregates (no personal names). Agents: persons, businesses, employers, landlords, migrants who remit, banks, and criminal organisations of varying sophistication. Lawful economy: payroll, rent, bills, peer transfers, cash, remittances, trade, cards. Ten laundering typologies (cash_commingling, cycle, fan_out_layering, mule_app_scam, rapid_pass_through, sanctions_evasion through a hidden ownership graph, shell_layering, smurfing_fan_in, structuring, trade_over_invoicing), seven benign look-alikes (payroll fan-out, rent fan-in, charity fan-in, seasonal cash peak, reimbursement round trip, cash-intensive business, genuine trade payment), card fraud with legitimate-travel and large-purchase decoys, screening matches against namesakes.

### 3.2 Large run (`results/fintwin-large-run.md`, DGX Spark, 54.6 s, 349 MB)
60,000 persons, 8,562 businesses, 379 banks, 209 jurisdictions; 2,538,340 AML transactions; 1,680 laundering schemes (84 per typology) and 840 decoys (120 per type); 825,189 card transactions; 925 screening alerts; 2,589 agent outputs. Gate: bad foreign keys 0, label inconsistencies 0, oracle disagreements 0 of 2,589.

Calibration against open statistics, 10 of 10 checks pass (income Gini error 0.0145; income vs GDP Spearman 0.978; Benford MAD 0.0023; laundering share 0.272%; cash use vs financial exclusion Spearman 0.934; degree tail 6.9; typology signatures 1.0; zero identifier violations; zero accidental watch-list matches).

**Read this correctly.** The independent review (issue 76) calls the 10/10 largely tautological: several checks (Gini, GDP rank correlation, cash vs exclusion) are properties the generator was built to reproduce from the very statistics it loads. They show the generator does what it was configured to do, not that its behaviour is realistic.

### 3.3 Difficulty axis: evasion levels
Finsynth transparent-rule recall falls with organisational sophistication: structuring 1.0 / 0.529 / 0.0 (low / medium / high), smurfing 1.0 / 0.35 / 0.0, rapid pass-through 0.913 / 0.667 / 0.0; cycles and fan-out stay at about 1.0; over-invoicing 0.0 at every level (no rule exists). Decoy false-alert rate of those rules 0.124. These are generator-internal numbers.

### 3.4 Held-out variants
`fintwin generate --variants --seed N` adds graph shapes the rules were not tuned for. Used for the graph-rule held-out runs (see Verification report, section 7). Per PR 91 and issue 75, seeds and variants from the same generator are labelled **unseen, not independent**; an independence claim needs a different generator or a documented plus or minus 25% parameter sensitivity.

### 3.5 Validation of the twin (PRs 88 and 90, `twin/docs/VALIDATION.md`, `twin/docs/ODD.md`)
Done in response to issues 76 and 77:
- **Second implementation in Mesa 3.5** and docking (Axtell et al.), 20 seeds at 8,000 persons and 150 days. Counts per payment format agree within a stated plus or minus 5% (TOST p < 0.001; wire ratio 0.998, CI 0.978 to 1.019). Distribution distances are compared with a same-population replicate noise floor. Cost: Mesa about 3 times slower, so the custom engine stays as the generator and Mesa stays as a standing reference in CI (`fintwin[validation]`).
- **Global sensitivity** (Sobol via SALib, 2,560 runs): volume and cash share are driven by the P2P rate (ST about 0.49) and base cash rate (about 0.39); degree concentration almost entirely by P2P rate (0.82).
- **A real bug found and fixed:** weekly cash deposits could be dated after the horizon (94 of about 98,000 transactions). Two stylised-fact failures (Poisson-like burstiness B = -0.04, flat weekday volume) were fixed with a cluster-process timing model.
- **Calibration relabelled:** checks that recover input parameters (Gini, income vs GDP, cash vs exclusion, typology signatures) are marked `parameter_recovery`; the independent checks are Benford, degree tail, burstiness, weekday effect.
- **Comparison with external simulations** (SAML-D 3M lawful rows, PaySim 6.35M; neither is real bank data, kept local): the twin's degree tail is much lighter (p99/median 5.5 vs 27 and 14; Hill 2.8 vs 1.5 and 1.9), the amount tail heavier (Hill 1.9 vs 3.0 and 2.5), and Benford too clean (MAD 0.002 vs 0.027 and 0.015). SAML-D has no weekday effect or burstiness, so those two facts are not validated against any data.

**Independent reviewer's verdict (issue 93):** good work, but the Mesa model shares the population, lognormal and timing code with the custom engine, so agreement is weak evidence; burstiness and weekday were tuned until they passed (in-sample); `VALIDATION.md` carried two contradictory verdict paragraphs; the release gate `degree_tail >= 4` still passes a twin 3 to 5 times lighter-tailed than references. **Issue 77 stays open: laundering is still scripted** (injected typology templates, evasion levels are parameters), so recall by evasion level reflects chosen distributions. The Mesa-docked twin is a V&V artefact, **not an independent test of the rules**.

## 4. Policies, outcome histories and templates

- **788 templates** (70 dev, 520 test, 198 fresh) authored by Sonnet 5.5 without sight of the verifier. Template definition (agreed with the Pivot thread): a distinct policy and rule pack, not a random draw within one pack. 140 requested fresh templates, 2 failed validation and were dropped without retry.
- **v0.2 policies and outcomes**: grammar-rendered policy documents with the rules they compile to, and adjudication histories with planted upadhi, so a rule-base audit has ground truth. Because the documents are rendered from rules, they do **not** reproduce the messy-text failures seen on real documents (compile-once on them is an upper bound, `results/h2h-gaps-report.md`).
- Real regulation: verbatim 31 CFR 1010.311, .313, .314 and 1020.320 (eCFR, 1 Dec 2026) kept in `results/round3/regtext/` as a compile-once test input.

## 5. External data used for the ML tier (not redistributed)
| Dataset | Rows | Result with the regtech ML tier |
|---|---|---|
| PaySim (6.36M) | 8,213 fraud | rules (drain) P 0.36% R 99.6%; LightGBM P 99.84% R 99.51% AUC 0.9998 |
| SAML-D (9.5M rows, time-split 50/20/30, PR 101) | test positive rate 0.53% | **Corrected protocol:** rules P 1.8% R 62.7% PR-AUC 0.015; GBT P 9.7% R 62.4% PR-AUC 0.070; LightGBM P 31.8% R 43.2% PR-AUC 0.287 (base rate 0.0053; alert-budget precision at 0.5% flagged 34.4%). **Supersedes** the whole-period figures (LightGBM R 99.98%, P 27.5%, AUC 0.955), which were not time-split and implied a very low threshold |
| finsynth held-out (seed 11) | 2,000 AML | GBT AUC 0.961, P 0.874 R 0.899 |

Issue 79 (leakage): PR 101 replaced the whole-period SAML-D numbers with a time-split protocol (features, labels and rules per window, threshold frozen on validation); the earlier 99.98% recall is superseded and should not be cited. A plus or minus 25% sensitivity run on the SAML-D rule layer moved recall only between 0.577 and 0.593 (precision about 1.3%): the rules are insensitive to their thresholds, which is a statement about stability, not quality. The separate caveat remains that the ML tier trained on finsynth and evaluated on the twin is same-author.

## 6. Verdict on the data pillar

| Claim | Status |
|---|---|
| Open, governance-mapped synthetic fincrime data with exact labels, reproducible by seed and manifest | **Delivered** |
| Seeded-fault agent outputs covering 12 AML and 4 screening classes, with independent oracle | **Delivered**, but faults are structured-field perturbations (issue 78) |
| Hard benchmark | **Not yet**: rule baselines score 96 to 100% on clean typologies; evasion levels exist only in the twin |
| Realistic behaviour | **Partly**: Mesa-docked (counts within 5%), sensitivity and stylised facts run; degree tail 3 to 5 times lighter and Benford too clean against SAML-D and PaySim; laundering still scripted |
| Natural (non-synthetic-operator) faults | **Not built**: no LLM-written natural fault set at scale, no human-labelled subset |

## 7. What is not built (all tracked in report 04)
LLM-paraphrased narratives (opt-in, flagged `narrative_source=llm`); human-labelled subset with a second labeller; messy real-world policy text; evasion levels in finsynth; multi-currency and entity-resolution noise; balances and liquidity in the twin; heavier-tailed degree distribution; emergent (adaptive, interacting) criminal agents; bias slicing on synthetic demographics; scheduled open-data refresh job; SAML-D and PaySim leakage checks.

## 8. Reproduce
```
pip install -e dataset && finsynth --size small --seed 7 --out out/v0.1-small
pip install -e twin && fintwin generate --size small --seed 7 --out /tmp/r
fintwin generate --size large --seed 7 --out ~/twin-large   # 55 s on the Spark
```
