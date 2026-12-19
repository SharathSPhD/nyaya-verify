# Research notes: financial-crime datasets and synthetic generation

Status key: **[verified]** seen in a source during this session; **[recall]** from background knowledge, check before citing.

## 1. Existing datasets
| Dataset | Domain | Notes | Licence |
|---|---|---|---|
| IBM AMLworld / AML-Data (Altman et al. 2023, arXiv 2306.16424) | AML | Multi-agent simulation of individuals, companies, banks; HI/LI illicit-ratio variants; up to ~180M txns; laundering patterns (fan-out, cycles, scatter-gather and more) [verified] | CDLA-Sharing-1.0 per Kaggle listing [verified via secondary sources] |
| SAML-D (Oztas et al., IEEE ICEBE 2023) | AML | ~9.5M txns, ~0.1% suspicious, 28 typologies (11 normal, 17 suspicious) [verified] | CC BY-NC-SA 4.0 (non-commercial) [verified] |
| AMLSim (IBM, Suzumura & Kanezashi) | AML | Graph-based generator, 8 patterns; basis for AMLworld [verified] | Apache-2.0 [recall] |
| AMLgentex (arXiv 2506.13989) | AML | Generator for data-driven AML research [verified exists; details not read] | check |
| PaySim | Mobile-money fraud | Simulated from a real mobile-money log aggregate [recall] | check Kaggle terms |
| BankSim | Card payments | Agent-based, calibrated on a real bank's aggregates [recall] | check |
| Elliptic (and Elliptic2) | Bitcoin AML | Real, labelled transaction graph, not synthetic [recall] | check |
| IEEE-CIS, ULB credit-card fraud | Fraud | Real, anonymised/PCA-transformed [recall] | check |
| Turing Institute synthetic AML project | AML | Public-sector effort to add typologies to realistic synthetic networks [verified exists] | n/a |

Gaps relevant to this project: none of these ship **screening** data, **SAR narratives**, or **seeded faults in agent outputs**; AML sets are transaction-level only; the most permissive-licence AML set (AMLworld) is share-alike and SAML-D is non-commercial. `finsynth` is CC BY 4.0 to maximise reuse; this is a decision for the owner (see GOVERNANCE.md).

## 2. Generation methods
1. **Agent-based simulation** (AMLSim, AMLworld, BankSim, PaySim): entities with behavioural rules; labels exact by construction. Best for network typologies. Chosen for `finsynth`.
2. **Typology injection** into a benign baseline: plant FATF/Egmont-style schemes with known ground truth and add benign look-alikes (hard negatives). Chosen.
3. **Graph generators** (preferential attachment, stochastic block models, motif insertion) for realistic degree structure. Planned.
4. **Learned tabular generators** (CTGAN/TVAE, diffusion, copulas) trained on real data: higher marginal fidelity but need real source data and DP-grade privacy review. A 2026 benchmark reports tabular generators can match marginals and pairwise correlations while destroying within-entity burst and multi-account structure [verified, arXiv 2604.13125]; so fidelity on marginals is not evidence of AML utility.
5. **LLM-assisted narratives** for SAR text and analyst notes: diversity high, but risks include leaking memorised real text, provenance, and label drift. Mitigation: render text from typed claims, LLM only paraphrases, labels stay on claims.
6. **Privacy-preserving synthesis** (DP-SGD, PATE, marginal-based DP such as AIM/MST): ε of 3–10 is the commonly reported working range in finance [secondary, weak]. Not needed for from-scratch simulation (no source records); required if a variant is ever derived from real bank data.

## 3. Evaluation (three axes plus structure)
- **Fidelity:** marginals (KS, quantiles), correlations, and for AML **graph/behavioural structure** (degree distribution, burstiness, motif counts). Reported in `quality_report.json` as plausibility diagnostics only; no real reference distribution is available to this project.
- **Utility:** train-on-synthetic/test-on-real (TSTR) is the dominant protocol in the finance literature [verified, systematic review arXiv 2510.26076]. Without real data we instead report (a) transparent rule baselines per typology with decoy false-alert rate and (b) oracle-vs-label agreement for seeded faults.
- **Privacy:** distance-to-closest-record and membership inference matter for models trained on real data. For a from-scratch simulator the controlled evidence is: no source records, reserved identifier ranges (invalid IBAN `XX00SYNT…`, `@example.invalid`, 555-01xx), and an automated scan in the quality report. Name overlap with real people can occur by chance (syllable-composed names).
- **Label quality:** independent oracle recomputing claims from raw tables; human-reviewed subset planned.

## 4. Known weaknesses of this design (be explicit)
- Typologies are clean; rule baselines reach 96–100% recall, so v0.1 is closer to a regression test than a hard benchmark. Evasion levels are on the roadmap.
- Illicit prevalence is enriched (several %), unlike real life (~0.1%). Documented, as AMLworld does with HI/LI variants.
- Single currency, simple customer behaviour, no seasonality, no real geography.
- Narratives are grammar-based.

## 5. ABM libraries (pointer)
Mesa 3 (Python), Agents.jl (Julia), MASON (Java), NetLogo, Repast are the mainstream open-source options [verified exist via search; none was verified as used for AML data generation in that search]. The ABM digital-twin thread owns the deep review; integration rules are in `ABM_CONTRACT.md`. Public-data calibration policy: `PUBLIC_DATA.md`.
