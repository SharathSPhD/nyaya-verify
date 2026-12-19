# Verification and validation of the twin

Why this exists: the first twin shipped with a custom engine and a calibration report that mostly recovered its own parameters, with no comparison against an established ABM library (review issues 76 and 77, and the project rule that custom replacements must be validated against established tools). This document records what was done and found. Numbers are in `twin/results/*.json`, reproducible with the scripts in `twin/validation/`.

## What was done
1. **Independent re-implementation in Mesa 3.5.** `validation/mesa_twin.py`: `mesa.Agent` subclasses (persons, businesses) stepped once per day by `model.agents.shuffle_do("step")`, with a `DataCollector` and rates as parameters. Same population (from `build_world`), behaviour written separately from `docs/ODD.md`, different random streams.
2. **Docking** (Axtell et al. 1996), 20 seeds at 8,000 persons and 150 days (`validation/dock.py`). Counts per payment format: equivalent within plus or minus 5 percent (TOST, p < 0.001 for ACH, wire, cash deposit, cash withdrawal and total; wire ratio 0.998, 95 percent CI 0.978 to 1.019). Amount distributions per format, out- and in-degree distributions: paired KS distance inside the within-engine noise floor. Benford MAD, degree p99/median, cash-vs-exclusion correlation, day-of-month profile (Pearson 0.999): no significant difference. Volume Gini differs by 0.003 absolute (p = 0.005): statistically detectable, practically negligible. Mesa is about 3 times slower (4.6 s against 1.5 s at 8,000 persons).
3. **Global sensitivity** (Sobol via SALib, Saltelli design, 2,560 runs through the Mesa model, `validation/sensitivity.py`). Transaction count and cash share are driven by P2P rate (ST about 0.49) and base cash rate (ST about 0.39); cash exclusion contributes about 0.1; employment, rent, informal and remittance parameters matter little for volume. Degree concentration is almost entirely P2P rate (ST 0.82). Benford MAD indices are noise-dominated (ST above 1) at this size and should not be interpreted.
4. **Out-of-sample stylised facts** (`validation/stylised.py`, now also check ids `burstiness` and `weekday_effect` in the release gate).

## What validation found
- **A real bug in the custom engine.** Docking showed 2 percent fewer cash deposits in Mesa. Cause: weekly cash-business deposits could be dated after the simulation horizon (94 of about 98,000 transactions in one run). Fixed.
- **Two stylised-fact failures in both engines.** Inter-event burstiness was B = -0.04 (a Poisson process; real human activity has B above 0) and weekday volume was flat (CV 0.01). Both engines agreed on this, so docking alone could not have caught it. Fixed with `timing.py` (cluster process plus weekday weights): B = 0.10, weekday CV = 0.20, both engines.
- **Calibration was mostly parameter recovery.** Income Gini, income-vs-GDP, cash-vs-exclusion and typology signatures check the generator against inputs it was given. They are now labelled `parameter_recovery` in each check (`kind` field) and the frontend shows the label. Independent checks: Benford, degree tail, burstiness, weekday effect; prevalence is a target range.

## What this does not show (open)
- Docking shows two implementations of the **same model** agree. It validates the implementation, not the model's fit to reality.
- **No comparison to real transaction data.** PaySim, SAML-D and AMLworld marginals were not available in this environment (access and licences), so amount and inter-event distributions are not tested against real data. The burstiness and weekday thresholds are qualitative.
- **Crime is scripted.** Laundering typologies are injected from templates; evasion levels are parameters. Findings such as rule recall by evasion level reflect the chosen distributions. Papers and reports must say so.
- Both engines are non-interactive: no balances, no adaptation, no feedback from detection.

## Verdict on the library question
Mesa reproduces the custom engine's lawful layer to within sampling noise at 3 times the cost. It would add dependencies and little else for this layer, so the custom engine stays as the production generator and Mesa stays as the standing reference, run in CI (`tests/test_mesa_docking.py`, extra `fintwin[validation]`). The open scientific gap is not the engine but emergence: making crime adaptive and interacting, which Mesa would host naturally (see ROADMAP).
