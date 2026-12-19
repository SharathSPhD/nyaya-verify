# Verification and validation of the twin

Scope: why the twin was checked, what was found, what is still not shown. Numbers are in `twin/results/*.json` and reproduce with `twin/validation/`. Review issues 76, 77 and 93 drove this; the project rule is that custom replacements are validated against established tools and that results are reported honestly.

## What was done
1. **Second implementation in Mesa 3.5.** `validation/mesa_twin.py`: `mesa.Agent` subclasses stepped once per day by `model.agents.shuffle_do("step")`, with a `DataCollector` and rates as parameters. Behaviour code is written from `docs/ODD.md` with **its own samplers and timing process** (numpy `Generator`, vectorised event process), not imports from fintwin. What it still shares with the custom engine: the **population** from `build_world` (so docking compares behaviour, not demographics), the numeric values in the ODD (rates, weekday weights) and the same author. It is a second implementation, not an independent model.
2. **Docking** (Axtell et al. 1996), 20 seeds at 8,000 persons and 150 days (`validation/dock.py`).
   - Counts per payment format and in total: equivalent within plus or minus 5 percent (TOST, p < 0.001; wire ratio 0.993, 95 percent CI 0.967 to 1.019). The 5 percent is a stated tolerance, not derived from variance.
   - Distributions: the noise floor is the KS distance between **same-population replicates** (engine rng only); the cross-engine distance is compared with it per seed by a one-sided Wilcoxon test. No format or degree distribution is distinguishable from the floor (p = 0.18 to 0.76).
   - Scalars (Benford MAD, volume Gini, degree p99/median, cash-vs-exclusion): equivalence tests at stated tolerances (0.001, 0.01, 5 percent, 0.05), all equivalent. Mesa is about 4 times slower (5.6 s against 1.4 s at 8,000 persons).
3. **Global sensitivity** (Sobol via SALib, 2,560 runs through the Mesa model, `validation/sensitivity.py`): transaction count and cash share are driven by the P2P rate (ST about 0.49) and base cash rate (ST about 0.39); degree concentration by the P2P rate (ST 0.82). Benford indices are noise-dominated and not interpretable at this size.
4. **Stylised facts** (`validation/stylised.py`).

## What validation found
- **A real bug.** Weekly cash-business deposits could be dated after the simulation horizon. Fixed.
- **Flat timing in both engines.** Burstiness B was -0.04 (Poisson) and weekday volume flat. `timing.py` now supplies a bursty, weekday-weighted process (B = 0.10, weekday CV = 0.20). **These two checks are tuned**: they failed, the process was fitted until they passed, and their thresholds (B > 0.05, CV > 0.05) are qualitative and not verified against a reference (neither public AML set shows either effect). They are labelled `tuned_stylised_fact` in the release, are not evidence of realism, and do not gate acceptance.
- **Calibration checks recovered the generator's own parameters.** Income Gini, income-vs-GDP, cash-vs-exclusion and typology signatures are labelled `parameter_recovery` (field `kind`) and are not evidence of fit.
- **Tail comparison with public data: my first reading was wrong, and the check changed.** Against SAML-D and PaySim (below) I first concluded the twin's degree tail was too light and its amount tail too heavy. Two parts of that were artefacts. (a) The references are very sparse (mean degree 1.4 to 2.0, median 1); the twin is dense (mean 11.5). p99/median compares different densities. At matched density (edges thinned until mean degree is about 2) the twin's p99 degree is 11 to 14 against 14 (PaySim) and 33 (SAML-D): inside the envelope, at its lower edge. (b) Pooling countries mixes income scales and inflates the amount tail. Per country, the twin's Hill exponent was 2.1 (references 2.5 to 3.0), a real excess driven by the Pareto tail of business revenue, which I reduced (shape 1.3 to 2.4, cap 60 to 40 times median); it is now about 2.4. Both comparisons are now release-gate checks (`degree_tail_vs_reference`, `amount_tail_vs_reference`, kind `external_reference`): a release is rejected if either leaves its envelope. The envelopes (p99 degree 10 to 45, per-country Hill 2.2 to 3.5) are bands around two public simulations, not truth.

## What this does not show
- Docking shows two implementations of the same model agree. It does not show the model fits real banks.
- **No real bank data.** SAML-D and PaySim are themselves simulations (PaySim derived from one real mobile-money log). Matching them shows consistency with two other generators, not with reality.
- **Crime is scripted.** Laundering typologies are injected from templates and evasion levels are parameters, so rule recall by evasion level reflects the chosen distributions. Both engines are non-interactive: no balances, adaptation or detection feedback.
- The ecosystem layer (`docs/COVERAGE.md`) is derived deterministically from the ledger, not an agent process; it has format, arithmetic and consistency checks, not a realism check against real message flows.

## Verdict
For the lawful layer, a second Mesa implementation with its own samplers matches the custom engine within the stated tolerances on counts and within replicate noise on distributions, at about four times the cost. Mesa adds dependencies and no capability this layer needs, so the custom engine stays the production generator and Mesa is the standing reference, run in CI (`tests/test_mesa_docking.py`, extra `fintwin[validation]`). That claim is limited to the lawful layer. The open scientific gap is emergence in the crime layer (see ROADMAP), which Mesa would host naturally.

## Public AML datasets: comparison data (`validation/real_compare.py`, `results/real-compare.json`)
References, downloaded locally and never committed: SAML-D (LordNR/AMLGraphX-SAML-D, 3M lawful rows) and PaySim (theman10/paysim, 6.35M lawful rows). Both are simulations.

| Fact | SAML-D | PaySim | fintwin medium |
|---|---|---|---|
| Weekday CV | 0.03 | 0.41 | 0.19 |
| Burstiness B | -0.02 | not computable | 0.08 |
| Amount log-sigma | 1.41 | 1.81 | 1.81 |
| Mean / median / p99 degree (3M-row sample) | 2.0 / 1 / 33 | 1.4 / 1 / 14 | 11.5 / 9 / 57 (14 at matched density) |
| Amount tail, Hill (pooled; per-country for the twin) | 3.0 | 2.5 | 1.9 pooled; 2.1 to 2.4 per country |
| Benford MAD | 0.027 | 0.015 | 0.002 |

The twin is more Benford-conforming than either reference, a sign of an over-clean lognormal. Amount levels are not comparable (currencies, definitions).


## Stage B addendum: direct debit and card purchases
The baseline gained two flows (direct-debit bills with mandates, card purchases at local merchants). The Mesa model was extended in the same way and re-docked at 20 seeds and 8,000 persons: all seven count tests (ACH, DD, wire, card_purchase, cash deposit, cash withdrawal, total) are equivalent within the stated tolerance, and every amount and degree KS distance is indistinguishable from the replicate noise floor. Both flows use illustrative parameters (45% of bill relationships on direct debit, 4 card purchases per cardholder-month), so they are labelled assumptions, not calibrated facts.

## Stage C addendum: balances and adaptive crime
Statements are checked for reconciliation (opening plus entries equals closing, per statement, after parsing the generated camt.053 or MT940), and a returned direct debit must not appear as a booked entry. Rates (about 3% debit returns, 0.5% chargebacks, 9% of accounts overdrawn at some point, mostly shell and mule accounts) are consequences of illustrative opening balances, not calibrated to a real bank. The adaptive model (20 seeds, `results/adaptive-crime.json`): learning organisations concentrate on the lowest-detection pattern (78% long dwell), abandon it after the monitor adds a targeted rule (4%), and are caught less often overall than random-strategy controls (24.8% vs 36.0%). Detection probabilities are assumptions, so this demonstrates the mechanism only.

## Stage D: balances constrain behaviour, crime adapts to the regtech monitor

**Settlement (`settlement.py`).** Person accounts now have opening balances; payment intents are settled in time order against the balance. Insufficient funds: direct debits are returned (AM04), ACH retried once after 3 days, wires/cards/cash withdrawals are scaled (≥20% of intent) or declined. Returns come from declined attempts, not from a post-hoc replay. Businesses, shells and crime accounts are unconstrained (stated simplification). Mesa applies the same `settle` function to its own generated intents. Docking, 20 seeds, 8,000 persons: all count tests TOST-equivalent (ratios 0.997 to 1.015), amount/degree KS indistinguishable from the replicate floor, decline rate custom 0.0182 vs Mesa 0.0186. The settle rule itself is shared code, so this validates the generators feeding it, not the settlement rule (property tests in `test_settlement.py` cover the rule).

**Adaptive crime (`adaptation.py`, `--adaptive`, off by default).** Orgs act in epochs; each picks a typology from its portfolio and a style (sophistication 0.15/0.5/0.85) epsilon-greedy, with reward = scheme not alerted by the monitor (`nyaya_verify.regtech.aml.AMLMonitor` by default; any `monitor(txns, monthly_income) -> {txn_id: set(scenarios)}` can be injected through `build(cfg, monitor=...)`, which is the hook for bank decisions from the live-compliance work).

Findings, including negative ones:
- The style lever alone barely moves detection by the regtech rules (80% / 83% / 88% for low / medium / high sophistication). Adaptation is carried by typology displacement toward trade-based typologies (phantom shipment, multiple and under-invoicing), which the rules detect least (33% to 53%).
- A 45-day monitor lookback starved behaviour-change rules and under-detected; the monitor now sees full history.
- Mesa docking of the learning dynamics (`results/adaptive-dock.json`, medium world, 5 seeds, 30 Mesa replicates; Mesa uses detection probabilities measured on a static twin run, shares the learning constants, and does not model style): mean detection difference Mesa minus twin 0.038, TOST equivalent within ±0.10 (p 0.017). **But the magnitude differs**: the twin's detection falls 34 points from first to last epoch against 13 in Mesa. Equivalence at ±0.10 on the mean is therefore a weak claim. The likely cause is that alert probability in the twin depends on interactions (shared accounts, history) that Mesa's independent per-typology probabilities lack; this is not yet tested. Treat the twin's arms-race strength as an upper estimate until that is resolved.
- Crime is still scripted at the scheme-template level; only typology/style choice and timing slot are learned. Regulator-side adaptation is not in the ledger.

### Stage D review follow-up (PR 119 review)
- Settlement docking is circular for the rule itself (shared `settle`); added metamorphic tests instead: infinite balances execute every intent, declines are monotone in opening balance, closed-form single-account cases (`test_settlement.py`). Opening balance (3 months of income, 500 floor) and the 20% scale rule are assumptions, so the ~1.8% decline rate is a consequence of them, not a finding.
- Fixed a horizon bug of the same class as the earlier cash-deposit one: an ACH retry at day+3 could land after the last simulated day; it is now recorded as missed.
- Adaptive docking caveats: first-to-last epoch drop is fragile (5 seeds), the TOST treats seed-by-epoch cells as independent so p 0.017 is optimistic, and the ±0.10 margin is large against the effect. The 34 vs 13 point gap is unexplained; candidate causes are non-stationary detection in the twin (full-history monitor, reused accounts), the style lever (the twin learns an 8-point spread Mesa cannot), and noisy per-typology detection estimates. Planned decomposition: learning off (EPS=1) per-epoch slopes, split of the drop into mix shift versus within-typology change, and feeding the twin's per-epoch rates into Mesa. Until then the arms-race strength is an upper estimate.

## Stage E: crime adapts to the live bank pipeline (`--adaptive --monitor live [--per-bank]`)
The live-compliance thread's `LiveMonitor` (rules, trained ML tier, scripted agent, Nyaya accept) plugs into the adaptive loop through the monitor hook. Details: the ML tier is trained on a different seed of the same world size (never the world being generated); the pipeline reviews 30-day windows and flags are unioned; without the ML tier the scripted agent files no SARs at all (0 detection), so an untrained live monitor is not meaningful. `--per-bank` makes each bank see only transactions with one of its own customers (counterparty ids visible, as in a payment message) and run the monitor on that view with its own customers' incomes; a transaction is alerted if any bank that sees it alerts.
Small world, 4 epochs, first-to-last detection of schemes (single seeds, indicative only): regtech rules pooled 0.80 to 0.67 (seed 7); live pooled 0.70 to 0.33 (seed 7) and 0.89 to 0.00 (seed 11); live per-bank 0.60 to 0.33 (seed 7) and 0.56 to 0.00 (seed 11). Rules per bank equal rules pooled on seed 7 (account-level rules see the same account history either way). Reading: against the live pipeline, criminals find evasion faster than against rules; per-bank visibility lowers detection in the first epoch. These are one or two seeds with schemes in the tens per epoch, so no claim of significance; the scripted agent follows policy deterministically, so it is not an independent defender, and the arms-race strength carries the Stage D caveat (upper estimate).
