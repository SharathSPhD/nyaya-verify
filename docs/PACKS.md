# Authoring domain packs

A pack is YAML: predicates (binary), decisions, pramana precedence, absence standards, and versioned
rules (`vyapti` = decisive, `indicator` = red flag, never decisive). Start from a scaffold:
`nyaya pack new kyb --out packs/kyb.yaml`.

## Compile once from policy prose

`nyaya pack compile policy.txt --name kyb --out packs/kyb.yaml` sends the policy to `claude -p`
(your subscription; override with `--llm-cmd`; `--dry-run` prints the prompt), then lints the result.
The LLM is used once, at authoring time. The frozen YAML is reviewed like code and the verifier never
calls a model. Real-policy fidelity was measured in `results/pivot-round-report.md`.

## Lint (blocks CI)

`nyaya pack lint pack.yaml [--features configs/features.yaml]` errors on: non-binary predicates,
unmapped decisions, rules concluding unknown values, duplicate versions, inverted validity windows,
empty rules, features missing from the catalogue. Warns on overlapping versions, version gaps, and
outcomes with no decisive rule.

## Regression-test a pack

`nyaya pack test pack.yaml --examples pack.examples.yaml` where examples is a list of
`{name, case, argument, expect: {verdict, faults?}}`. Record real analyst-approved cases and known-bad
arguments; every policy change then runs against them.

## Run it

`Nyaya().register("kyb", "packs/kyb.yaml")`, or `nyaya serve --pack kyb=packs/kyb.yaml`.

## Requiring RegTech evidence (opt-in)

A pack can demand that high-risk theses rest on the software layer (`src/nyaya_verify/regtech`).
It is off by default, so built-in packs and certified results are unchanged.

```yaml
regtech_evidence:
  required: {high: [regtech.aml]}      # sources that must be present for the thesis subject
  max_age_days: 30                     # older evidence is stale
  conflicts:                           # theses the software layer already contradicts
    - {source: regtech.aml, fact: rt_aml_disposition, equals: alert,
       predicate: suspicion, value: not_suspicious}
```

Findings: `svarupa_asiddha/required_evidence_missing` (repair: the agent calls the regtech tool and
resubmits), `kalatita/required_evidence_stale` (repair), `satpratipaksha/conflicts_with_regtech`
(escalate). An unknown risk tier is treated as `high`. Detector: `core/detectors/regtech.py`.

Shipped overlay: `aml_regtech` (`configs/packs/aml_regtech.yaml`) extends `aml` with the policy above
(`extends: <pack>` in a pack file takes the base pack and replaces the top-level keys given). Validated
on 40 generated cases: with RegTech evidence attached its verdicts equal the plain `aml` pack's (0 changes);
without it every high-risk case is sent back for repair; standard-tier cases are unaffected.
Use it with `Verifier(load_builtin("aml_regtech"))`; the plain `aml` pack stays the default.
