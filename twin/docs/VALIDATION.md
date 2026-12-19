# Verification and validation of the twin

Why this exists: the first twin shipped with a custom engine and a calibration report that mostly recovered its own parameters, with no comparison against an established ABM library (review issues 76 and 77, and the project rule that custom replacements must be validated against established tools). This document records what was done and found. Numbers are in `twin/results/*.json`, reproducible with the scripts in `twin/validation/`.

## What was done
1. **Second implementation in Mesa 3.5** (not fully independent: it shares the population from `build_world`, `fintwin.model.lognormal` and the `timing.py` event process, and has the same author and spec). `validation/mesa_twin.py`: `mesa.Agent` subclasses (persons, businesses) stepped once per day by `model.agents.shuffle_do("step")`, with a `DataCollector` and rates as parameters. Behaviour code written separately from `docs/ODD.md` with different random streams. Agreement on timing, weekday and amount shape therefore holds partly by construction and is **not** evidence from docking.
2. **Docking** (Axtell et al. 1996), 20 seeds at 8,000 persons and 150 days (`validation/dock.py`). Counts per payment format: equivalent within plus or minus 5 percent, a stated tolerance not derived from variance (TOST p < 0.001 for ACH, wire, cash deposit, cash withdrawal, total; wire ratio 0.998, 95 percent CI 0.978 to 1.019). Distributions: the noise floor is now the KS distance between **same-population replicates** (engine rng only), compared per seed with the cross-engine distance by a one-sided Wilcoxon test. Amount distributions are indistinguishable from the floor (p 0.22 to 0.73 for the four formats); out-degree p = 0.053 and in-degree p = 0.049 (cross-engine distance 0.0091 against a floor of 0.0079, a detectable but tiny excess). Scalars (Benford MAD, volume Gini, degree p99/median, cash-vs-exclusion) are tested with equivalence tests at stated tolerances (0.001, 0.01, 5 percent, 0.05), all equivalent; the volume Gini difference of 0.003 is also detectable by a paired t-test. Mesa is about 3 times slower (4.6 s against 1.5 s at 8,000 persons).
3. **Global sensitivity** (Sobol via SALib, Saltelli design, 2,560 runs through the Mesa model, `validation/sensitivity.py`). Transaction count and cash share are driven by P2P rate (ST about 0.49) and base cash rate (ST about 0.39); cash exclusion contributes about 0.1; employment, rent, informal and remittance parameters matter little for volume. Degree concentration is almost entirely P2P rate (ST 0.82). Benford MAD indices are noise-dominated (ST above 1) at this size and should not be interpreted.
4. **Stylised facts** (`validation/stylised.py`, now also check ids `burstiness` and `weekday_effect` in the release gate).

## What validation found
- **A real bug in the custom engine.** Docking showed 2 percent fewer cash deposits in Mesa. Cause: weekly cash-business deposits could be dated after the simulation horizon (94 of about 98,000 transactions in one run). Fixed.
- **Two stylised-fact failures in both engines** (they were failing, then `timing.py` was tuned until they passed, so they are now in-sample, not out-of-sample evidence; the burstiness threshold B > 0.05 is low and its literature basis is unverified here). Inter-event burstiness was B = -0.04 (a Poisson process; real human activity has B above 0) and weekday volume was flat (CV 0.01). Both engines agreed on this, so docking alone could not have caught it. Fixed with `timing.py` (cluster process plus weekday weights): B = 0.10, weekday CV = 0.20, both engines.
- **Calibration was mostly parameter recovery.** Income Gini, income-vs-GDP, cash-vs-exclusion and typology signatures check the generator against inputs it was given. They are now labelled `parameter_recovery` in each check (`kind` field) and the frontend shows the label. Independent checks: Benford, degree tail, burstiness, weekday effect; prevalence is a target range.

## What this does not show (open)
- Docking shows two implementations of the **same model** agree. It validates the implementation, not the model's fit to reality.
- **No comparison to real transaction data.** PaySim, SAML-D and AMLworld marginals were not available in this environment (access and licences), so amount and inter-event distributions are not tested against real data. The burstiness and weekday thresholds are qualitative.
- **Crime is scripted.** Laundering typologies are injected from templates; evasion levels are parameters. Findings such as rule recall by evasion level reflect the chosen distributions. Papers and reports must say so.
- Both engines are non-interactive: no balances, no adaptation, no feedback from detection.

## Verdict on the library question
Mesa reproduces the custom engine's lawful layer to within plus or minus 5 percent on counts and to a small, in places detectable excess over replicate noise on distributions, at 3 times the cost. It would add dependencies and little else for this layer, so the custom engine stays as the production generator and Mesa stays as the standing reference, run in CI (`tests/test_mesa_docking.py`, extra `fintwin[validation]`). The open scientific gap is not the engine but emergence: making crime adaptive and interacting, which Mesa would host naturally (see ROADMAP).
Mesa reproduces the custom engine's lawful layer to within sampling noise at 3 times the cost. It would add dependencies and little else for this layer, so the custom engine stays as the production generator and Mesa stays as the standing reference, run in CI (`tests/test_mesa_docking.py`, extra `fintwin[validation]`). The open scientific gap is not the engine but emergence: making crime adaptive and interacting, which Mesa would host naturally (see ROADMAP).

## Addendum: comparison with public AML datasets (`validation/real_compare.py`, `results/real-compare.json`)
Reference files, downloaded from HuggingFace mirrors and kept local, never committed: SAML-D (LordNR/AMLGraphX-SAML-D, 3M lawful rows used) and PaySim (theman10/paysim, 6.35M lawful rows). **Neither is real bank data**: SAML-D is a simulation built with AML-expert input, PaySim is a simulation derived from one real mobile-money log. Treat them as external references, not ground truth.

| Fact | SAML-D | PaySim | fintwin medium |
|---|---|---|---|
| Weekday CV | 0.03 (flat) | 0.41 | 0.19 |
| Burstiness B | -0.02 (Poisson-like) | not computable (one-shot senders) | 0.08 |
| Amount log-sigma | 1.41 | 1.81 | 1.81 |
| Amount tail, Hill exponent (top 5%) | 3.0 | 2.5 | 1.9 |
| Degree p99/median | 27 | 14 | 5.5 |
| Degree tail, Hill exponent | 1.5 | 1.9 | 2.8 |
| Benford MAD | 0.027 | 0.015 | 0.002 |

Reading: (1) SAML-D has no weekday effect and no burstiness, so it cannot validate those two stylised facts; our thresholds rest on the literature, not on these files. (2) **Real gaps found**: the twin's counterparty-degree distribution is much lighter-tailed than both references (p99/median 5.5 against 14 to 27), and its amount tail is heavier (1.9 against 2.5 to 3.0, driven by Pareto business sizes). The twin is also more Benford-conforming than either reference, which is a sign of an over-clean lognormal. (3) Amount levels are not comparable (different currencies, definitions, mixes). These gaps are on the ROADMAP; the release gate's `degree_tail` threshold (p99/median at least 4) is too lenient against these references and should be tightened once the generator is fixed.
