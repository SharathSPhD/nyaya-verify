# Roadmap and feedback loop

Loop: the twin generates, the platform vets (`nyaya_verify.connectors.fintwin.vet`, `results/fintwin-vet.md`), misses and false alarms become `gap` issues, the research thread fixes the verifier or the twin gains the missing behaviour.

## Next, by value
1. **Evasion levels per typology** (sophistication already modulates structuring bands and hub use; expose as a benchmark axis) so recall can be reported against difficulty.
2. **More open enrichment, aggregate only:** Eurostat payment-method mix and household income deciles, World Bank/IMF payment-system data, FATF list status as an optional exposure input, GeoNames (already used by finsynth). Record each in `dataset/docs/PUBLIC_DATA.md`.
3. **Balances and liquidity** so cash-flow plausibility checks (source of funds vs balance) become possible.
4. **LLM-agent actors** (analyst, relationship manager, investigator) on Spark via batched `claude -p`, producing free-text case narratives flagged `narrative_source=llm`.
5. **Scale-out** to 10^6 agents on the Spark host; Repast4Py if a single node is not enough.
6. **Bias slicing** on synthetic demographic attributes (AI Act Art. 10 route) as a separate documented extension.
7. **Scheduled enrichment job:** `fintwin refresh` weekly, open a PR when snapshots change and calibration checks move.

## Held-out variants (done)
`fintwin generate --variants --seed N` adds graph-visible variants the rules were not tuned for: `cycle` with every hop split across two accounts (`variant: split_hops`) and `rapid_pass_through` with a ~30-day dwell (`variant: long_dwell`), only at medium/high evasion, recorded per scheme with its evasion level. Default output is unchanged. Use a different seed and `--laundering-per-1000` / `--decoys-per-laundering` for a different organisation and parameter draw.

## From the Mesa validation (issues 76, 77)
- Emergent, adaptive crime in Mesa: organisations that observe detections and change structuring band, dwell and hop count; balances with overdraft limits so liquidity constrains behaviour. Today crime is scripted.
- Test amounts and inter-event times against real public marginals (PaySim, SAML-D, AMLworld) once access allows; keep them external benchmarks only.
- Extend docking to the crime layer once it is agent-based.
- Tails are now gated against public-reference envelopes at matched conditions (VALIDATION.md); tighten the envelopes if a real bank-derived reference becomes available.
- Ecosystem gaps in docs/COVERAGE.md: under-invoicing and other TBML variants, pacs.009/camt flows, direct debit and cards in the AML ledger, SAR/CTR generation, APP scams.
