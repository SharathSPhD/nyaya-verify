# v0.2: policy documents and outcome histories

Built **from the 788 independent templates** the verification research thread authored (`templates/dev|test|fresh`), so no new `claude -p` calls were spent. Each template is a distinct policy and rule pack (own attributes, thresholds, priorities, vyaptis, decision vocabulary), the unit the verifier certifies over.

## Policy documents (`policies/`)
- `policies/<split>/<template>.txt`: a policy document rendered deterministically from the rule pack in one of three styles (numbered clauses with versions and withdrawal dates; narrative memo; terse bullets with bracketed precedence), with a data dictionary, decision table, equal-precedence escalation clause, negative-finding (absence) requirements, and shuffled distractor clauses.
- `policies/index.jsonl`: per template the style and the **gold** rule pack the text must compile to.
- Honest limit: text is grammar-rendered, so a regex can recover much of it. An LLM re-authoring pass (batched, within the 100-call cap) and text from real regulation are the next step for harder cases.

## Outcome histories (`outcomes/`)
- 200 historical cases per template: attribute values, date, `policy_outcome` (what the stated rules decide), `deciding_rule`, `actual_outcome` (what happened), 2% label noise.
- **Planted upadhi** (hidden condition under which a stated rule fails): half the templates; kept only when at least 10 outcomes deviate so the plant is learnable. `outcomes/index.jsonl` records the plant: rule, hidden attribute, trigger value, flipped conclusion. The policy text never mentions it. The other half are clean controls (a detector must not invent one).
- Reference semantics (dataset-defined): a rule applies if within its effective window and all conditions hold; the highest priority decides; equal-priority conflict gives ESCALATE; none gives NO_RULE.
- A transparent reference finder (attr=value explaining at least 90% of deviations at 90% precision) recovers 32 of 33 plants in `dev`, 357 of 383 across all splits: planted rules are findable by simple means, so a verifier that misses them is failing, not facing an impossible task.
- Checked in: `dev` only. Regenerate all (outcomes for all splits are about 80 MB): `finsynth --policies-only --templates ../templates --policy-splits dev,test,fresh --outcome-splits dev,test,fresh --out OUT`.
