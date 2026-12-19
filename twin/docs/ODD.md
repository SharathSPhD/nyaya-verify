# ODD protocol: fintwin lawful economy and crime layers

Format: Grimm et al. ODD (Overview, Design concepts, Details). Describes what the model is, including what it is not.

## 1. Overview
**Purpose.** Generate labelled, governance-safe synthetic AML, fraud and screening data whose lawful background shows realistic marginal and network statistics, and whose crime scenarios carry exact ground truth for benchmarking verifiers. It is a data generator for testing, not a predictive model of a real economy.

**Entities.** Jurisdictions (209, from World Bank snapshot), banks, persons, businesses, criminal organisations, accounts, a ledger. State is static attributes (income, sector, employer, contacts, account, bank) plus a transaction list. There are no balances: flows only.

**Scales.** Daily ticks, 120 to 180 days, 600 to 60,000 persons, single currency (EUR).

**Process overview.** Build world, run lawful daily behaviour, then inject crime scenarios, decoys, screening alerts and card-fraud episodes, then gate the release (integrity, identifier scan, oracle, calibration).

## 2. Design concepts (and honest limits)
- **Basic principle.** Agents act from fixed rates and distributions conditioned on country statistics (income from GDP per capita and Gini, cash use from account ownership, remittances from remittance dependence).
- **Emergence.** Limited. Degree heavy tails and payday peaks emerge from preferential attachment and schedules. Crime does **not** emerge: laundering is scripted episode injection (`typologies.py`), each scheme drawn from a parameterised template, labelled at creation. There is no learning, no adaptation, no detection feedback.
- **Adaptation / objectives / learning / prediction.** None. Evasion level (low, medium, high) is a parameter of the organisation, not a response to anything.
- **Interaction.** Indirect only: payers choose payees (employers, landlords, bills, contacts). No agent reacts to another's actions.
- **Stochasticity.** All draws from seeded `random.Random` streams; same seed gives identical output.
- **Observation.** The ledger, scheme labels, alerts, fraud episodes and a quality report.

## 3. Details
**Initialisation.** `build_world`: persons per country proportional to the square root of population; income lognormal, median from GDP per capita, sigma from Gini; businesses by sector with Pareto-capped revenue; accounts and banks; employers (55 percent of persons), contacts (2 to 6 plus 8 percent cross-border).

**Lawful submodels (per month unless stated).** Payroll (days 24 to 27), rent (days 0 to 4, 30 percent of persons rent from the 10 percent who are landlords), 1 to 3 bills to large local businesses, P2P transfers (1.4 per person), cash withdrawals (1.2 + 2.5 x financial exclusion), informal cash deposits, migrant remittances, weekly cash-business deposits, supplier payments (2.0 per business), import/export wires (0.6). Event times for the stochastic streams come from a **bursty cluster process with weekday weights** (`timing.py`, added after stylised-fact tests failed for the plain Poisson version).

**Crime submodels.** Ten laundering typologies, seven lawful look-alike decoys, card-fraud episodes, screening true matches and namesakes. Each scenario writes ground truth.

**Input data.** World Bank indicators (209 countries) and OFAC SDN aggregates (no individual names). See `docs/RESEARCH.md`, `dataset/docs/PUBLIC_DATA.md`.

## 4. Implementations
- `fintwin` (custom, stdlib only): production engine, runs 60k agents in about a minute.
- `validation/mesa_twin.py` (Mesa 3.5, independent re-implementation of the lawful layer from this document): reference for docking. See `docs/VALIDATION.md`.

## 5. Stage D additions
Balances: person accounts hold balances; intents settle in time order (`settlement.py`), so shortfalls change what is executed (returns, retries, scaled or declined payments). Adaptive crime (opt-in): criminal orgs choose typology and style per epoch by epsilon-greedy learning on whether the monitor alerted their previous scheme (`adaptation.py`). See VALIDATION.md Stage D for limits.
