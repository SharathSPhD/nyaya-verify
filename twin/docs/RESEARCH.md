# Research notes: agent-based modelling for synthetic compliance data

Status of claims: **(checked)** = confirmed by a web search on 2026-12-19; **(background)** = from prior knowledge, not re-verified here. Verify before citing.

## 1. ABM libraries and what we took from them
| Tool | What it is | Fit for the twin |
|---|---|---|
| [Mesa 3](https://zenodo.org/records/14059185) (checked) | Python ABM framework; 3.0 added automatic agent tracking and `AgentSet` (filter, group, activate). Mesa 3.4.0 (Dec 2025) needs Python 3.12+; Mesa 4 is in pre-release. [Mesa-Geo](https://pypi.org/project/mesa-geo) adds GIS agents (checked) | Best general choice for a visual research model. Validated against, not used in the core: an independent Mesa 3.5 re-implementation docks with the custom lawful layer within sampling noise and runs about 3x slower (VALIDATION.md); the custom engine stays for dependency-free, reproducible 10^5-agent runs |
| AgentPy (background) | Python ABM for experiments and sensitivity analysis | Same trade-off as Mesa; its experiment-sweep design is the model for our planned parameter sweeps |
| [Repast4Py](https://github.com/Repast/repast4py) (checked) | Distributed Python ABM on MPI/HPC, part of the Repast suite | The scale-out path if the Spark box is not enough (10^7 agents) |
| MASON, NetLogo (background) | JVM ABM toolkits; [one benchmark](https://juliadynamics.github.io/Agents.jl/v5.0/comparison) (checked, authored by a competitor) finds MASON and Mesa 5x to 250x and NetLogo 7x to 26x slower than Agents.jl | Competitor-authored benchmark, not our workload: measured Mesa/custom here is 3x, not 5x to 250x (VALIDATION.md) |
| [ABIDES](https://arxiv.org/abs/1904.12066) (checked) | Discrete-event market simulator with an exchange agent and many trading agents, built for strategy testing | A market-microstructure tool; useful later for market-abuse (spoofing, layering) typologies, not for payments |
| [AMLSim](https://github.com/IBM/AMLSim) (checked) | IBM multi-agent simulator: NetworkX graph from a degree distribution plus PaySim transaction series, with planted laundering patterns | The closest ancestor. A review found it concentrates on layering and needs heavy tuning (checked, secondary) |
| [AMLworld / AMLgen](https://arxiv.org/abs/2306.16424) (checked) | NeurIPS 2023 multi-agent generator with criminal agents and ground-truth labels, calibrated on real transactions | The standard open benchmark generator; share-alike licence so we benchmark against it, never bundle it |
| [AMLNet](https://arxiv.org/pdf/2509.11595) (checked) | 2025 knowledge-based multi-agent generator, ~1.09M transactions, ~0.16% positive, rules aligned to AUSTRAC | Source of our prevalence band |
| [AMLgentex](https://arxiv.org/pdf/2506.13989) (checked, title only) | Recent AML data-generation toolkit | Compare when we add parameter sweeps |
| PaySim, BankSim (background) | Mobile-money and bank-payment simulators | Early ABM for fraud-style data |

**Decision:** a small deterministic in-house engine (stdlib only) with the same agent vocabulary as Mesa, so a Mesa or Repast4Py port is mechanical. What we add over the AML-only generators is the **socio-geo-economic layer** (country structure from open statistics drives incomes, cash usage, remittance corridors, hubs and criminal location) and **three domains from one population** (AML, fraud, sanctions screening).

## 2. How ABM is used for synthetic compliance data
1. **Rare-event augmentation.** Fraud and AML are rare in real data; respondents to the FCA's synthetic-data call named them key use cases for exactly this reason, and the FCA ran an AML synthetic-data project with the Alan Turing Institute (checked). ABM lets the labeller know the truth because the criminal agent *is* the label.
2. **Behavioural baseline plus injected typologies.** Lawful agents (payroll, rent, bills, remittances, cash businesses) produce the baseline; criminal organisations run typology scripts parameterised by sophistication. Ground truth is a scheme record per episode.
3. **Hard negatives.** Benign look-alikes (payroll fan-out, rent fan-in, charity fan-in, seasonal cash peaks, genuine trade) share surface structure with typologies, which is what separates a benchmark from a toy.
4. **Calibration to open aggregates**, never copying records (Benford, Gini, income level, prevalence).
5. **Closed-loop vetting**: run detectors and agents on the output, mine misses and false alarms, and feed them back as new behaviour. This is our three-pillar loop.

## 3. What the twin adds beyond finsynth (for the data thread)
Same schema and quality gate; new behaviour:
- **Typologies:** `shell_layering`, `mule_app_scam`, `sanctions_evasion` (front companies in transshipment hubs controlled by a watchlist entry, with a hidden-control ownership graph), `cash_commingling`. finsynth's six are also produced.
- **Decoys:** `charity_fan_in`, `seasonal_cash_peak`, `genuine_trade_payment` in addition to finsynth's four.
- **Structure:** 209 jurisdictions with real country attributes, banks per jurisdiction, employers/landlords/merchants with heavy-tailed degree, remittance corridors, a criminal-organisation layer with sophistication, ownership/UBO edges (`graph/ownership.csv`), per-transaction origin and destination country, `geo/jurisdictions.csv`.
- **Fraud:** geo-consistent travel (impossible vs legitimate), card testing, account takeover, using real country coordinates.
- **Screening:** watchlist mix follows OFAC aggregates; common-name collisions arise organically.

## 4. Limits (honest)
Single currency and no balances (flows only); one account per agent; no merchants' goods-price data, so over-invoicing is label-only; no demographic attributes; typology scripts are generic and **rule baselines reach near-perfect recall on clean instances** (see the vetting report), so difficulty comes from sophistication and decoys, not from the typologies themselves.
