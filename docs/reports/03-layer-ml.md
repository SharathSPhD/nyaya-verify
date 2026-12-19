# Layer 3 report: Machine learning

Status as of 2026-12-19. This layer scores alerts with learned models on top of the software layer's features. **Results are judged against their own labels, with PR-AUC and alert-budget precision as the primary measures. They are not compared with the rule layer (report 02) or with the verifier (report 05).**

## 1. Models (`regtech/ml.py`, `regtech/train.py`; PRs 45, 58, 63)
One model per module: depth-1 gradient-boosted trees (stdlib), logistic, robust anomaly; optional LightGBM; saved as JSON; combined with the rule score (`max` or `mean`). Any external model plugs in through `MLTier.score(row)`. Heavy training belongs on the Spark (large releases, LightGBM, XGBoost).

## 2. SAML-D, leakage-free time-split protocol (PR 101; issue 79)
9.5M rows; train 50% / validation 20% / test 30% by time; test positive rate 0.53%; threshold chosen on validation F1 and frozen.

| Model | Precision | Recall | PR-AUC | Note |
|---|---|---|---|---|
| GBT (stdlib) | 9.7% | 62.4% | 0.070 | alert budget 5%: precision 8.2%, recall 76.9% |
| LightGBM | 31.8% | 43.2% | 0.287 | base rate 0.0053; precision at 0.5% flagged 34.4%, recall 32.3% |

**Superseded:** the whole-period figures (LightGBM recall 99.98%, precision 27.5%, AUC 0.955) were not time-split and implied a very low threshold; do not cite them.

## 3. PaySim
6.36M rows, 8,213 fraud (0.13%). LightGBM P 99.84%, R 99.51%, AUC 0.9998. PaySim contains a balance-update artefact (drain and destination-delta features dominate), so this is read as a property of the simulator, not of fraud detection.

## 4. finsynth and fintwin
- finsynth held-out (seed 11, 2,000 AML rows): GBT AUC 0.961, precision 0.874, recall 0.899.
- Cross-simulator transfer: models trained on finsynth seed 7 and applied to the twin. On the twin, benign look-alikes are alerted at about 95%: the models learned finsynth's decoy shapes, not what makes behaviour benign. Screening transfers well (precision about 89%), consistent with date of birth dominating the label in both simulators.
- Reviewer caveat (issue 79): finsynth and the twin are same-author, so cross-evaluation is not fully independent.

## 5. What this layer does not show
Calibration of scores, drift, fairness slicing (synthetic demographics are not modelled), and performance on real institutional data. PR-AUC on a 0.5% base rate is the honest number; AUC alone is misleading here.

## 6. Reproduce
`nyaya regtech --out models/regtech --kind lightgbm`; `python scripts/regtech_external.py`.
