# fintwin: agent-based digital twin of the financial world

A standalone app (stdlib Python, no dependencies) that simulates a socio-geo-economic financial world and produces labelled **AML, fraud and sanctions-screening data**, with a REST API and a map frontend. The Nyaya platform consumes it as a dataset connector (`nyaya_verify.datasets` entry point `fintwin`).

```bash
pip install -e ../dataset -e .            # finsynth supplies the quality gate and oracle
fintwin serve --port 8800                 # frontend at http://localhost:8800/, API under /v1
fintwin generate --size small --out out/  # finsynth-schema release; fails if the quality gate fails
fintwin refresh                           # re-pull World Bank and OFAC aggregates (open-data enrichment)
```

## What is simulated
- **World:** 209 jurisdictions from World Bank statistics (GDP per capita, population, Gini, account ownership, internet use, remittances, trade, credit) plus OFAC list density, giving a modelled exposure tier and trade hubs; banks per jurisdiction.
- **Agents:** persons (income lognormal with the country's Gini), businesses (sector, cash share, heavy-tailed size), employers, landlords, migrants who remit, and criminal organisations with a sophistication level.
- **Lawful economy:** payroll, rent, bills, peer transfers, cash, remittances, supplier and trade payments, card spending.
- **Crime:** 10 AML typologies (`structuring`, `smurfing_fan_in`, `fan_out_layering`, `cycle`, `rapid_pass_through`, `trade_over_invoicing`, `shell_layering`, `mule_app_scam`, `sanctions_evasion`, `cash_commingling`), 7 benign look-alike decoys, card fraud (testing, account takeover, impossible travel) with legitimate travel and large-purchase decoys, and screening true matches against namesakes.
- **Ground truth:** every laundering transaction belongs to a scheme with a typology; decoys are `benign_lookalike` schemes.

## Output and gate
A release follows `dataset/docs/SCHEMA.md` plus `source=abm-twin`, `geo/jurisdictions.csv`, `graph/ownership.csv`, origin/destination country per transaction. `write_release` runs finsynth's integrity checks, identifier scan and oracle and **rejects** a release with any violation. `quality_report.json` also carries 10 calibration checks against open statistics (income Gini and level, Benford, prevalence, cash use vs financial exclusion, degree tail, typology signatures, reserved identifiers, no accidental list match). `twin/releases/v0.1-tiny` is checked in and CI rebuilds it.

## API (`/v1`, optional `X-API-Key` via `FINTWIN_API_KEY`)
`GET world, jurisdictions, flows[?illicit=1], timeline, schemes[?typology=&kind=], schemes/{id}, vet, governance, runs, release/manifest, release/files/{path}`; `POST runs {size: tiny|small|medium, seed}`. Add `?run=<id>`; default is the latest.

## Platform use
```python
from nyaya_verify.connectors.fintwin import FintwinDataset, vet
ds = FintwinDataset(url="http://localhost:8800")      # pulls the release over the API
for lc in ds.cases("aml"): ...                        # LabeledCase with gold and typology
vet(ds)                                               # per-typology coverage by the built-in packs
```

## Docs
`docs/RESEARCH.md` (ABM libraries, how ABM is used for compliance data, what is new vs finsynth), `docs/GOVERNANCE.md` (GDPR, EU AI Act, NIST, banking), `docs/ROADMAP.md`. Code MIT; data CC BY 4.0 (owner to confirm, as for finsynth).
