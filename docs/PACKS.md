# Authoring domain packs

A pack is YAML: predicates (binary), decisions, pramana precedence, absence standards, and versioned
rules (`vyapti` = decisive, `indicator` = red flag, never decisive). Start from a scaffold:
`nyaya pack new kyb --out packs/kyb.yaml`.

## Compile once from policy prose

`nyaya pack compile policy.txt --name kyb --out packs/kyb.yaml` sends the policy to `claude -p`
(your subscription; override with `--llm-cmd`; `--dry-run` prints the prompt), then lints the result.
The LLM is used once, at authoring time. The frozen YAML is reviewed like code and the verifier never
calls a model. Real-policy fidelity was measured in (private research report, not part of this repository).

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

