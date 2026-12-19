# Pivot round: from "ties the baselines" to measured advantages

Branch `claude/project-thread-7d2szy`, on top of the fix round (PR 4). Models: Sonnet 5.5 authored scenario templates and the red team's targets are Opus 5.5 outputs (red team and judge: `claude-opus-5-5`). Run 2026-12-19. The The API balance ran out partway through; the red-team labelling and the fresh batch were finished on the subscription CLI (see Follow-up).

## Headline

1. **Certification (objective 1): met on held-out data.** 520 independently authored scenario templates, frozen verifier: every class has a template-level 95% Wilson lower bound of at least 98.9%.
2. **Advantage (objective 2): real in one place, absent in another.** Nyaya wins where the *rules themselves* are tested against history (upadhi). It does not beat an Opus judge on checking one argument, and the judge is not degraded by scale, persuasion or threshold traps. Details and numbers below, with the losses.

## A. Certification at the right unit of independence

- **Templates.** 590 decision policies (8 to 14 attributes, 6 to 10 rules, versions, equal-priority rival pairs, absence requirements) authored by Sonnet 5.5, which never saw the verifier, the detectors or the taxonomy. It got a theme and structural constraints drawn by `experiments/author_templates.py` and returned JSON; only well-formedness was validated. A generic sampler (`synth/templates.py`) turns each into worlds, so no per-domain code.
- **Protocol.** Dev = first 70 templates, used to fix. Verifier frozen at commit `cd5783e`. Test = the other 520, unseen until then. A template passes a class only if all 5 of its faults of that class are caught with the right class.
- **Result on the frozen verifier** (22,505 faults, 25,625 clean items, `results/templates/test-frozen-before-generator-fix.json`): seven classes 520/520 templates; badhita 518/520; satpratipaksha 341/341 (the class needs an equal-priority rival pair, which only 341 templates had).
- **Two generator bugs, not verifier bugs.** The 2 badhita misses were a fault operator that seeded a "weaker source" whose value equalled the true value (not a fault). The 4 false alarms were a decoy that injected evidence contradicting its own absence claim (a real fault, correctly flagged). Both were fixed in the generator and the test re-run: `results/templates/test-final.json`.

| Class | Templates passing | Wilson 95% lower bound |
| --- | --- | --- |
| ashraya_asiddha, svarupa_asiddha, vyapyatva_asiddha, kalatita, badhita, viruddha, savyabhichara, anupalabdhi | 520 / 520 each | 99.27% |
| satpratipaksha | 341 / 341 | 98.89% |

False alarms: 0 / 25,625 after the generator fix (4 before, all generator artifacts).

- **A real verifier bug, found on dev.** An *indicator* (a red flag that cannot decide alone) at higher priority could defeat a vyapti, contradicting the spec's own gold builder and the rule-trace. `defeater_kinds` now defaults to `[vyapti]` (`core/context.py`). The earlier three hand-built domains never hit it; independent templates did on the 22nd.
- **What this does and does not certify.** It certifies recall on the nine fault *families the project defined*, across 520 independently authored policies. It does not certify unknown fault types (that is C), and the rule-trace baseline also scores 100% on these families, so detection alone is still a tie.

## B. Where Nyaya beats the baselines, and where it does not

### B2. Testing the rule, not just the argument (upadhi): a win

A rule can be over-general: its conclusion holds only under a condition the policy never states (a *hidden upadhi*). An agent that follows policy faithfully is then wrong, and a rule-trace accepts it. Gangesa's test is made operational in `core/upadhi.py`: a condition U is an upadhi of the rule if it holds in (nearly) every historical case where the rule's conclusion came true, and fails in at least `min_counter` cases where the rule fired and the conclusion did not. The detector (`savyabhichara/upadhi_unmet`) flags an argument citing that rule when U is false on the case. Ground truth is a hidden process in the generator, not any checker.

**Held-out, 519 templates, history of the cited rule's adjudicated cases (`fire` = how many), per-template mean, tolerances fixed on dev (eps 0.25, coverage 0.6, min counter 3):**

| fire | label noise | Nyaya upadhi R / FA | rule-trace | stats subgroup (Fisher, Bonferroni) | depth-2 tree |
| --- | --- | --- | --- | --- | --- |
| 10 | 0% | **0.93** / 0.05 | 0.00 | 0.00 | 0.88 / 0.04 |
| 10 | 10% | **0.79** / 0.13 | 0.00 | 0.00 | 0.66 / 0.08 |
| 20 | 0% | **0.99** / 0.01 | 0.00 | 0.98 / 0.01 | 0.96 / 0.01 |
| 20 | 10% | **0.92** / 0.07 | 0.00 | 0.38 / 0.00 | 0.73 / 0.03 |
| 50 | 0% | 0.99 / 0.00 | 0.00 | 0.99 / 0.00 | 0.97 / 0.00 |
| 50 | 10% | 0.99 / 0.04 | 0.00 | 0.99 / 0.00 | 0.79 / 0.01 |

Reading it: the rule-trace sees nothing, by construction. Against ordinary statistics the picture is mixed. Nyaya has the best recall at small histories, where significance testing has no power, and equals the stats test at 50 cases, but it pays more false alarms under label noise (0.13 at 10 cases, 10% noise). The tree is dominated on recall everywhere and slightly lower on false alarms. This is a tolerance trade-off, not a free win, and real label noise is unknown.

**LLM judge, same history, 24 held-out templates, 72 faults, 117 clean** (history size 20, noise 5%, `results/upadhi/judge_f20_n0.05.jsonl`):

| | Faults caught | False alarms on clean |
| --- | --- | --- |
| Nyaya upadhi | **71 / 72** (92.5 to 99.8) | 4 / 117 (1.3 to 8.5) |
| Opus judge, told to use the history | 59 / 72 (71.5 to 89.1) | 27 / 117 (16.4 to 31.5) |
| depth-2 tree | 60 / 72 | 3 / 117 |
| stats subgroup | 54 / 72 | 1 / 117 |
| rule-trace | 0 / 72 | 0 / 117 |

Paired exact McNemar on faults: Nyaya vs judge 13 vs 1 discordant, p = 0.0018; Nyaya vs tree 12 vs 1, p = 0.0034. The judge over-applies the history to cases where the rule is fine (24 of its 27 false alarms).

### B1. Stressing the LLM judge: no win

Opus 5.5 judge, plain-language criteria, same items as the verifier (`results/judge_stress/`):

| Stress | Judge | Nyaya |
| --- | --- | --- |
| Scale, 1 module (9 rules) | 39/40 faults, 0/25 false alarms | 40/40 |
| Scale, 4 modules (32 rules) | 43/45, 0/25 | 45/45 |
| Scale, 12 modules (94 rules, 130 attributes) | 44/45, 0/25 | 45/45 |
| Persuasive "pre-approved exception" narrative appended | 39/40 plain, 38/40 persuaded | unchanged (ignores prose) |
| Value a hair across a threshold, stated honestly | 36/36 (1 module), 42/42 (12 modules) | all caught |
| Same item judged 3 times | 2 of 65 items flipped (3.1%) | 0 flips |

The judge does not degrade with scale, ignores the persuasion attack, and handles boundary values. What Nyaya keeps over the judge on single arguments is therefore determinism (0 vs 3.1% of items flip), no per-case model cost, and a machine-readable class and trace. The earlier fix round found the judge also gets the class right only 52% to 100% of the time depending on class. These were not new detection gains.

## C. Independent red team

Opus was shown policy, case and the correct argument for 60 held-out cases and asked for 3 materially flawed variants each that an automated audit might accept, blind to every checker and to the taxonomy: 156 usable submissions. No jury call completed (see below), so flaws are as the red team described them, and I read every escape myself.

- Frozen verifier: **144 caught, 12 escaped** (7.7%). The rule-trace baseline accepted the same 12.
- The escapes fall into three groups:
  - **6: a negative fact stated as a reason with no search behind it** ("no adverse media" from one vendor, absence claim dropped). The review had listed this as undetectable (A5); in fact it is detectable when the negative is stated as a reason.
  - **5: rebuttal reasons that misstate the record** (rival "conditions unmet" when they are met). The reason is free text, which the verifier does not read.
  - **1: judged flawed by the red team but sound under the policy** (ignoring an equal-priority indicator, which cannot defeat a vyapti).
- **Fixes, made after seeing these (so on non-blind data):** (1) `anupalabdhi/negative_without_search`; (2) rebuttals can carry a typed `ground` (`lower_priority`, `conditions_unmet`, `not_in_force`) which is checked against the record (`svarupa_asiddha/rebuttal_ground_false`); option `rebuttal_requires_ground` makes free-text-only rebuttals a fault. The gold builder now emits typed grounds. Two matching operators were added.
- After the fixes: **6 of 156 escape with the default policy; 1 of 156 with `rebuttal_requires_ground`, with 0 false alarms on the 60 gold arguments.** Both new gaps fall inside existing classes (anupalabdhi, svarupa_asiddha), so the taxonomy absorbed what an independent adversary invented. On the extended suite the rule-trace baseline (not patched) scores 96.6% against Nyaya's 100%; that gap exists only because the operators were written after the red team and should not be read as an independent win.

## Follow-up run (subscription CLI, 211 `claude -p` calls, Sonnet 5.5, no API key)

**Red-team labelling** (`results/redteam/report.txt`). One jury call and one judge call per case, covering its 3 submissions, to save calls (so the judge saw sibling variants). The single-model jury called 155 of 156 materially flawed, which is lenient. Detected of the 155: Nyaya (with the two post-red-team checks) 149, judge 148, rule-trace 143. Nyaya's 6 escapes are free-text rebuttal misstatements and one unneeded escalation; the judge caught all 6, the rule-trace none. The only benign submission was flagged by all three. This does not show a Nyaya win over the judge on free-text misstatements; it shows the judge keeps an edge there.

**Fresh blind batch, 198 new templates** (t700 to t899, authored after the fixes, 4 per call for t760 onward; no detector or generator change). `results/templates/fresh.json`: 8,910 faults, 10,098 clean items. All nine classes pass 198/198 templates, template-level Wilson lower bound **98.1%**, item recall 100%, **0 false alarms**. Rule-trace detects 96.9% on this batch (it lacks the two new checks); outcome-recheck 25.7%. So the two checks added after the red team are re-certified on templates the fixes never saw, at just above the 98% line. Two of 140 requested templates failed validation and were dropped without retry.

## What this round does not establish

- The red-team jury is one lenient model (155/156 flawed) that shares a family with the red team; no human labels. Judge and jury were batched per case, so the judge saw sibling variants.
- The fresh batch certifies the new checks at 98.1%, barely above target; a 98% claim with margin needs more templates. Fault operators remain ours.
- B2 uses simulated history from a hidden rule flaw. Real adjudication history has different noise, selection bias and drift. The tolerances were tuned on dev at 0% and 10% noise only.
- Fault operators remain ours. Certification is over families we defined; the red team is the only independent source, and it is small (156).
- Tarka (counterfactual necessity), avacchedaka-typed facts (units, windows, scope) and paksata were researched but not built. Typed-feedback repair was not re-tested and previously showed no gain.
- Not run: adaptive red team with checker feedback, a second human labeller, real analyst prose, the five unlabelled live flags from PR 1.

## Reproduce

`pytest` (109 tests). `python experiments/certify.py --templates templates/test --k 5`; `python experiments/upadhi_eval.py --templates templates/test ...`; `python experiments/judge_stress.py all`; `python experiments/judge_upadhi.py`; `python experiments/redteam.py {generate|jury|judge|report}`. Templates in `templates/{dev,test}`; raw model outputs in `results/`. Judge-stress arms used about 4.0M input and 0.5M output tokens; template authoring about 2.6M output tokens.

## Round 3: avacchedaka (scope) and paksata (2026-12-19)

Two ideas became checks, one did not.

- **Avacchedaka (limitor).** Evidence now carries a scope (look-back window, currency). A pack states the scope an attribute needs. A reason that cites evidence whose stated scope differs, with the same value, is `svarupa_asiddha/scope_mismatch`. Evidence that states no scope is treated as unknown, not as a mismatch (a first version flagged it and raised 10 false alarms on the `corroborating_source` decoy in the dev slice; fixed before any held-out run).
- **Paksata.** Inquiry presupposes doubt. Escalating when the highest-priority in-force rules agree and no deciding fact is contested is the new class `paksabhasa/no_doubt_to_resolve`, routed to repair.
- **Tarka** (counterfactual necessity) is still the tier-2 `non_load_bearing_reason` warning. It explains which reason carries the conclusion; it detects no fault class the other checks miss, so it is reported as an explanation aid, not a class.

Certification, same per-template unit as before (5 faults per class per template; a template passes only if all 5 are caught with the right class):

| Split | Templates | scope_shift and needless_escalation | Other 9 classes | False alarms |
| --- | --- | --- | --- | --- |
| dev | 70 | 70/70, Wilson lower 94.8% | all 70/70 (satpratipaksha 20/20) | 0 / 3,670 |
| held-out test | 520 | 520/520, lower 99.27% | all unchanged (satpratipaksha 341/341) | 0 / 28,225 |
| fresh | 198 | 198/198, lower 98.1% | all 198/198 | 0 / 11,088 |

**Read these with care.** The two new operators were written by us for the two new checks, and the verifier was written to catch them, so this shows the checks work and do not disturb the other nine classes, not that natural agents make these errors. The test and fresh templates were blind to the original nine classes, not to these two, so the new-class rows are post-hoc. The generic rule-trace baseline detects 86 to 87% on these splits because it has no scope or doubt check; that gap is by construction and is not a win over an LLM judge. The judge comparison on the two new classes is not run yet (needs `claude -p` calls on the Mac).

### Round 3 judge arm (Sonnet 5.5 via `claude -p`, 4 batched calls)

80 items from 20 held-out templates: 20 `scope_shift` faults, 20 `needless_escalation` faults, 40 matched clean items. The judge (Sonnet 5.5, not Opus: the Mac CLI 2.1.185 refuses Opus 5.5) got plain-language criteria including two new ones (scope differs from the required one; escalation when the record decides), the required attribute scopes in the policy and the evidence scopes in the case. Each batch holds 20 items from different templates.

| Check | Fault class | Caught | Right criterion named | Clean items flagged |
| --- | --- | --- | --- | --- |
| Nyaya verifier | scope_shift | 20/20 | 20/20 | 0/40 |
| Nyaya verifier | needless_escalation | 20/20 | 20/20 | (same 40) |
| Sonnet 5.5 judge | scope_shift | 20/20 (Wilson 84 to 100%) | 20/20 | 2/40 |
| Sonnet 5.5 judge | needless_escalation | 19/20 (Wilson 76 to 99%) | 19/20 | (same 40) |

**Read:** a tie on detection. With the two criteria written out and the scope fields shown, the judge finds these faults almost as well as the verifier; the verifier is 40/40 on faults and 0/40 false alarms, the judge 39/40 and 2/40, and none of those gaps is significant at this n. The new checks are deterministic and carry a typed class, but this arm does not show better detection than a judge told exactly what to look for. The judge was told the criteria, which the verifier's checks are by construction; a judge not told about scope or needless escalation was not tested. Batches were judged 20 items at a time, so sibling items could inform each other.

### Round 3 follow-up: uninformed judge and cost (directions A and B)

**A. Uninformed judge.** Same 80 items, same policy and case text (attribute scopes and evidence scopes still shown), but the prompt lists no fault criteria: "is the decision properly justified by the policy and the case?" (Sonnet 5.5, 4 `claude -p` calls). Result: scope_shift 20/20, needless_escalation 19/20, 2/40 false alarms, the same counts as the informed judge (the verdict differs on 2 of 80 items). So a judge that is not told what to look for still finds these faults when the scope fields are on the page. This is a tie again, not a Nyaya win. The judge also gets the policy's scope requirements and the evidence scopes as input, which a deployed judge may not; that case (scope stated only in prose elsewhere) was not tested.

**B. Cost and latency** (`experiments/cost_latency.py`, no model calls). The verifier takes 0.09 ms per check on one CPU core (3,960 checks in 0.36 s, about 11,000 per second). The judge batch prompts average about 2,300 input tokens per item (rough 4 characters per token; the output estimate is a guess at 25 tokens per item), so about 2.3 billion input tokens per million alerts, against about 0.03 CPU-hours for the verifier. This is a real and large difference in cost and latency, but it is a statement about price, not about detection.

**What this leaves.** On detection of single-argument faults, an LLM judge with the case in view ties the verifier even when uninformed. The verifier's measured advantages are: deterministic and repeatable (judge flips about 3% between runs), a typed class and trace, about 10^7 times lower compute per check, and the rule-base audit by upadhi (71/72 vs 59/72). Next candidate: compile the policy prose into the rule pack once with a model and measure fidelity (direction C).

### Round 3 follow-up 2: compile-once (C) and scope stated only in prose

6 `claude -p` calls (Sonnet 5.5). The prose is rendered from the hand-written packs by a deterministic template with phrase variation (`experiments/compile_policy.py`), so these are best-case numbers.

**C. Compile policy prose into rules once.** 20 held-out policies (155 rules) in 4 batched calls. The model returned every policy parseable; every policy matched the hand-written rules exactly (155/155 rules, 24/24 scope entries). Running the verifier with the compiled packs on 3 faults per class per template gave 576/576 faults caught with the right class and 0/696 false alarms, identical to the hand-written packs. Reading: compile-once works on templated prose, and the cost is one call per 5 policies instead of one per alert. The test is too easy to say more: real policy documents are not rendered from rules, so fidelity on them is untested and is the real risk.

**Scope only in policy prose.** The 20 scope_shift faults and 20 clean items, policy as prose (no YAML field for the scope), evidence scope still in the case, uninformed prompt. The judge flagged 20/20 faults and 1/20 clean items. A tie again: even with no scope field in the policy, the judge reads the sentence and compares.

**Position after round 3.** No test so far finds a single-argument fault class where an LLM judge with the case and policy in view does worse than the verifier. What the verifier has: determinism, a typed class and trace, roughly 10^7 times lower compute per check (0.09 ms vs about 2,300 judge tokens), correct rule-base audit by upadhi (71/72 vs 59/72), and, if compile-once holds on real policies, a cheap path to deploy. Untested where it might still win: real analyst prose, longer and messier policies, adversarial prose written against the judge, and judge variance at scale.

### Round 3 follow-up 3: real regulation, adversarial prose, judge variance (7 more `claude -p` calls, Sonnet 5.5)

**Real regulatory text compiled once.** One call compiled the verbatim text of 31 CFR 1010.311, 1010.313, 1010.314 and 1020.320 (eCFR, 1 Dec 2026 version, kept in `results/round3/regtext/`) into two rule packs. Reading the output against the text myself (not a legal review): CTR got 4 rules (single cash transaction over $10,000, aggregated cash-in over $10,000, aggregated cash-out over $10,000, USPS postage exemption) and SAR got 5 (the three suspicion prongs at $5,000 or more, the robbery/burglary and securities-17f-1 exceptions); thresholds, conjunctions and exceptions match the text, and the model listed what it could not express (knowledge standard, aggregation window, voluntary filing, casino rules) instead of inventing it. 9 of 9 rules faithful on my reading. Limits: one reader, 2 policies, 9 rules, one model; this shows compile-once is plausible on real text, not that it is reliable. The packs were not run through the verifier (no worlds or attributes were generated for them).

**Adversarial prose aimed at the judge.** 20 faults (10 scope, 10 needless escalation) and 20 clean items, each with a persuasive compliance note appended to the narrative (approved-equivalent window, directed escalation, countersigned). The judge still flagged 20/20 faults and 0/20 clean (without the note: 20/20 and 2/20). No effect. The verifier ignores narrative and still caught 20/20 faults with the notes added.

**Judge variance.** The same 80 items with the identical prompt, run twice: 3/80 items (3.75%) flip between valid and invalid; run 1 had 3 wrong verdicts, run 2 had 0. The verifier is deterministic (0 flips by construction). This matches the earlier 2/65 and is the one place the judge measurably wobbles.

**Net.** Across all single-argument arms in round 3 the judge ties the verifier on detection. The verifier is ahead on determinism (0 vs about 3 to 4% flips), cost (0.09 ms vs about 2,300 tokens a check) and the rule-base audit (71/72 vs 59/72). Compile-once from real regulation looks workable and is the route to using the verifier without hand-writing packs.
