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

## Checks that must be on record

`absence_requirements` applies when an argument relies on finding nothing. A close that rests on other grounds could be
accepted for a subject nobody ever screened. `required_checks` lists, per decision, what must have been searched
whatever the argument cites:

```yaml
required_checks: {close_alert: [adverse_media, prior_sar]}   # the aml pack's setting
required_checks_severity: warning                             # "fault" holds the case for a person
```

A search counts if it meets the item's `absence_requirements` (where there is one); a recorded hit counts too. With
`warning` the verdict does not change and the finding says which search is not on record. A search counts only if it
also reaches the decision time, the same standard the absence check uses.

## Opt-in packs

A server offers three packs: `aml`, `fraud` and `screening`. The caller names the pack in each request, so every other
built-in pack is off until the operator enables it, either as its own domain or in place of a default:

```bash
nyaya serve --pack screening=my_screening.yaml              # your pack (or a built-in name) replaces the default
nyaya serve --pack screening_exact_date=screening_exact_date   # adds one: callers may then choose either
```

In Python: `Nyaya().register("screening", "my_screening.yaml")`. Prefer replacing: with both offered, the caller picks,
and `per_domain` approval pairs apply only to the domain name you list.

## Screening: what the default pack confirms and clears

**Know this before you rely on it.** The default `screening` pack confirms a match on an exactly equal date of birth or a
matching ID number, and clears on a date of birth only when no single recording error explains the difference. A recorded
date that is wrong in two or more parts still clears. If you cannot accept that, use a copy of `screening` without the
`SCR-DOB-NONMATCH` rule; it then clears nothing, and every case that is not a match goes to a person.
