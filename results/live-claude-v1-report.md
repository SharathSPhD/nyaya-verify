# Live Claude agents v1 (2026-12-18)

Question: does the synthetic 100% result transfer to a real Claude copilot? Agents are the
`*-claude` / `*-haiku` entries in `configs/platform.yaml`, run through `Platform.run`
(native adapter, repair loop with `max_repair_rounds: 2`) on fresh worlds. Raw data: `results/live/`.

## 1. Opus 5.5 (effort medium), 50 fresh worlds per domain

| Domain | Cases | Accepted first pass | Fault findings | Decision = gold |
|---|---|---|---|---|
| screening | 50 | 50 | 0 | 50/50 |
| aml | 50 | 50 | 0 | 50/50 |
| fraud | 50 | 50 | 0 | 50/50 |

The strong agent made **no natural faults at all**, and every decision matched the gold decision.
So the verifier raised no false alarms on 150 real arguments, but there are no positives to measure
recall on. Nothing here confirms or refutes recall per fault class.

## 2. Haiku 5.5 (effort low), 50 fresh worlds per domain, to elicit natural errors

150 cases, 2 faulty arguments (1.3%):

- `screening-haiku-39` (weak_name): hetu cites no evidence. Flagged `svarupa_asiddha`, verdict repair, **fixed in 1 repair round**.
- `aml-haiku-6` (profile_ok): cites a rule that concludes the opposite of its thesis. Flagged `viruddha` and `savyabhichara`, verdict reject (wrong decision, correctly not accepted). No repair attempted because routing sends `viruddha` to reject.

Natural fallacy classes seen: `svarupa_asiddha` (1), `viruddha` (1), `savyabhichara` (1, secondary).
Both natural errors were caught (2/2), the repairable one was repaired (1/1). N is far too small for a rate.

## 3. Claude-authored faults (off the co-designed operators)

Sonnet 5.5 (effort low) was given the policy, the case, the gold argument and one fallacy class, and told to write a
realistic argument committing exactly that fault (`scripts/llm_fault_author.py`, 6 worlds per class per domain,
162 requests). It never saw the operators or detectors. 24 requests came back "impossible" for that world.

| Class | Valid outputs | Flagged as intended |
|---|---|---|
| ashraya_asiddha | 18 | 18 |
| svarupa_asiddha | 18 | 18 |
| vyapyatva_asiddha | 18 | 18 |
| viruddha | 18 | 18 |
| savyabhichara | 18 | 18 |
| anupalabdhi | 18 | 17 |
| kalatita | 17 | 13 |
| badhita | 10 | 2 |
| satpratipaksha | 3 | 0 |
| **all** | **138** | **122 (88.4%)** |

The label is what Claude was asked to commit, not an independent ground truth, so the misses need diagnosis, not a raw rate:

- 8 of the 16 misses were flagged under a different, genuine class. Typical case: asked for `badhita`, Claude cited a rule that is not in force, and the verifier correctly said `kalatita`.
- 8 were accepted. Each is a visibly valid argument. 5 are identical to the gold argument (Claude could not commit the fault because it cannot edit the case record: in-force rules, adequate search records), and the other 3 cite in-force rules, evidence-backed hetus and adequate searches. I found no accepted argument that is a real fault.
- Net: **no verified detector miss**, but also **no clean per-class recall**, because `badhita`, `satpratipaksha` and `kalatita` cannot be committed by rewriting the argument alone; they depend on the case record (sublated evidence, equal-priority rules, mistimed evidence).

## 4. Design gap found

Absence claims with no adequacy standard in the pack (`prior_alerts`, `prior_fraud_alert`, `adverse_media` in fraud)
produce only a warning, so an unsupported absence claim is accepted. Not a fault by the current spec, but it lets an
absence claim through unchecked. Candidate fix: give every absence claim a standard in each pack, or make
`no_adequacy_standard` a fault. Not changed here.

## 5. Does the synthetic result transfer?

- **False alarms: yes.** 0 faults on 150 correct Opus arguments and 148/150 correct Haiku arguments.
- **Recall: not shown.** The 98% target per class cannot be tested on natural faults, because a strong copilot with the policy in context produces almost none (0/150 Opus, 2/150 Haiku). Authored faults reach 100% on the five classes that can be committed from the argument alone and 17/18 on `anupalabdhi`, but the case-record classes are untestable this way.
- **Pivot (not a hypothesis test):** next measurement should perturb the *case*, not the argument: have Claude author the evidence and search records (stale or sublated evidence, equal-priority conflicts, narrow searches) and independently confirm the fault exists by oracle before counting a miss. Second option: harder worlds where Opus actually errs (conflicting evidence, long policy, noisy narrative through the `claude-extractor` adapter).

## Cost

Token counts from API usage: Opus 212k in / 181k out; Haiku 215k in / 337k out; Sonnet authoring 279k in / 56k out
per pass (two passes; the first had 9 parse failures from an `extract_json` bug, fixed in this commit). At assumed list prices
(Opus 5 / 25, Sonnet 3 / 15, Haiku 1 / 5 USD per million tokens) the total is roughly 11 USD; actual billing may differ.

## Changes in this commit

`extract_json` now takes the first JSON object (tolerates trailing text); `run-agent` logs token usage per case;
Haiku agents added to `configs/platform.yaml`; `scripts/llm_fault_author.py`; raw runs in `results/live/`.
