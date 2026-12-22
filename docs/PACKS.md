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

## Opt-in packs

A server offers three packs: `aml`, `fraud` and `screening`. The caller names the pack in each request, so every other
built-in pack is off until the operator enables it, either as its own domain or in place of a default:

```bash
nyaya serve --pack screening=my_screening.yaml              # your pack (or a built-in name) replaces the default
nyaya serve --pack screening_exact_date=screening_exact_date   # adds one: callers may then choose either
```

In Python: `Nyaya().register("screening", "my_screening.yaml")`. Prefer replacing: with both offered, the caller picks,
and `per_domain` approval pairs apply only to the domain name you list.

## Screening: the default pack or `screening_strict`

**Know this before you choose.** Since 2026-12-22 the default `screening` pack confirms a match only on an exactly equal date of birth. Under the earlier default, 230 of 8,009 synthetic alerts were decided wrongly (167 with noisy customer dates), almost all of them namesakes born within a year of a listed person and called a match. `screening_strict` brought that to 1 (13 noisy), but sent 4,856 (3,895 noisy) more alerts to a person: 70% of all alerts, because it will not clear an identical name on a different date of birth. Synthetic data, one generator: (private research report, not part of this repository).

Switch with `--pack screening=screening_strict` (serve, mcp), or `Nyaya().register("screening", "screening_strict")`.
