# Public data register and policy

Rule: **calibrate with, never copy in, unless the licence is compatible with CC BY 4.0 and the data hold no personal data.** Every source used must appear here with licence, what was taken, and date.

| Source | Licence (status) | Use in finsynth | Status |
|---|---|---|---|
| GeoNames countryInfo | CC BY 4.0 [verified via search; file fetched 2026-12-19] | Country population, currency: weights the customer country mix (sqrt-population) | **Used** (`src/finsynth/data/countries.json`, refresh with `scripts/fetch_calibration.py`) |
| World Bank Open Data | CC BY 4.0 for open datasets, per-indicator check on each refresh [verified via search] | ABM twin: 8 indicators for 209 countries (GDP per capita, population, Gini, account ownership, internet use, remittances, trade, credit), fetched 2026-12-19, snapshot `twin/data/snapshots/worldbank.json`; finsynth does not use it yet | **Used by the ABM twin** (aggregates only) |
| Eurostat | CC BY 4.0 / Decision 2011/833/EU, sources disagree [check] | Planned: household income deciles, payment-method mix | Planned |
| FATF high-risk and increased-monitoring lists, typology reports | Publications; reuse terms not checked | Typology design only; red flags paraphrased, nothing copied | Reference only |
| **OpenSanctions** | **CC BY-NC 4.0, commercial and internal compliance use needs a licence** [verified] | **Must not be redistributed inside this CC BY dataset.** The watchlist is fully synthetic instead. May be used locally, never committed, to measure real name-variant statistics (aggregate only) if the owner holds a licence | **Excluded from release** |
| OFAC SDN / EU consolidated list | Government publications; terms not verified here [check] | finsynth: not used. ABM twin: **aggregates only** (entries per country/programme/type); no names stored or released; watchlist synthetic | Aggregates only |
| IBM AMLworld | CDLA-Sharing-1.0 [verified via secondary sources] | Share-alike: do not merge into this dataset. Use as an external benchmark the verifier is also run on | External benchmark |
| SAML-D | CC BY-NC-SA 4.0 [verified] | Non-commercial: external benchmark only, locally | External benchmark |
| PaySim, BankSim, Elliptic, IEEE-CIS | Terms to check | External benchmarks, not redistributed | Pending |

## How enrichment may proceed
1. **Aggregate calibration** (counts, shares, quantiles) from compatible-licence sources: allowed, record it above with `retrieved` date.
2. **External benchmark runs** (verifier on AMLworld/SAML-D transactions) by the platform thread: results may be published, data may not be bundled.
3. **Record-level reuse**: only CC0/CC BY-compatible data with no personal data; legal check first.
