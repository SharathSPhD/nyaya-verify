# Contract between finsynth and the ABM digital twin

Goal: one data pillar. The ABM twin (separate thread/app) is a *producer* of finsynth-schema data; finsynth remains the schema, oracle, quality gates and release packaging owner.

1. The twin must emit the tables in `SCHEMA.md` (accounts, transactions with `label`/`scheme_id`/`typology`/`decoy_type`, `schemes.jsonl`, screening and fraud tables) so `finsynth.quality`, `finsynth.oracle` and `agent_outputs` generation run unchanged.
2. Add a `source` column (`finsynth-sim` | `abm-twin`) when merged; the twin's records carry its model version and seed in `MANIFEST.json`.
3. Ground truth: every laundering transaction belongs to a scheme with a typology; decoys use `benign_lookalike`.
4. Compliance: no real data; reserved identifiers (`XX00SYNT…`, `@example.invalid`, `+1-555-01xx`); calibration inputs only from `PUBLIC_DATA.md` with compatible licences.
5. Vetting: a twin release is accepted when `quality_report.json` shows zero integrity violations and zero oracle disagreements, and the rule-baseline report is included.
6. Feedback loop: verifier miss/false-alarm lists go back as GitHub issues labelled `gap`; the twin or finsynth adds the missing behaviour or typology.
