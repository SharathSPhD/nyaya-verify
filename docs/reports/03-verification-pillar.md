# Pillar 3 report: Verification layer (Navya-Nyaya and competing arms)

Status as of 2026-12-19, `main` at 7aa02cc. Numbers are copied from the result files named beside them. Companion reports: [Data](01-data-pillar.md), [Platform](02-platform-pillar.md), [Open issues](04-open-issues-and-roadmap.md). The paper (`paper/main.tex`) and the explainer carry the same evidence in narrative form.

## 1. What is verified, and what is not

The verifier checks an **argument** an agent emits as a claim graph: a thesis, a decision, reasons (hetu) tied to evidence ids, the policy rules relied on (vyapti, with versions), rebuttals of rival rules, and absence claims backed by a search record. It checks the argument against the **case record and the policy pack**. It does **not** check that the case record is true (a fabricated record passes: review A4), does not detect an omitted absence claim unless the decision depends on a negative stated as a reason, and does not verify extraction from free prose beyond the studies in section 5.

## 2. Architecture

One domain-agnostic core (`core/`), three packs (screening, AML, fraud as YAML, `configs/packs/`), plus rule sets for graph typologies. Components:

- **Fact resolution by sublation (badha):** evidence for the same fact is resolved by pramana strength, then recency, then evidence id (total order; ties are reported as contested facts, not decided by list order).
- **Detectors** keyed to the hetvabhasa classes (fallacies of the reason): ashraya_asiddha (subject absent), svarupa_asiddha (reason not in the file, stale, fabricated, scope mismatch, tied evidence, false rebuttal ground), vyapyatva_asiddha (rule does not entail), kalatita (rule not in force), badhita (defeated by a stronger rule or contradicting evidence), viruddha (reasons prove the opposite), savyabhichara (no supporting rule, unsatisfied citation, upadhi unmet), satpratipaksha (unresolved equal-priority rival), anupalabdhi (absence claimed without an adequate search, negative with no search, no adequacy standard), paksabhasa (escalating when no doubt exists).
- **Routing:** accept | repair (typed, answer-free feedback) | escalate | reject, with a bounded repair loop.
- **Rule audit by upadhi (`core/upadhi.py`):** Gangesa's test made operational: a condition that holds in nearly all historical cases where the rule's conclusion held and fails in at least `min_counter` cases where the rule fired and the conclusion did not.
- **Proof-arm slot:** an optional second checker (antt kernel) whose pass yields a certificate; refusal rejects; error escalates.
- **Design method:** spec-driven (`docs/SPEC.md`), config-driven, TDD (over 100 tests), five design contradictions resolved with TRIZ (`docs/TRIZ.md`). Dependency direction is enforced by `tests/test_architecture.py`.

## 3. How the evidence evolved (read in this order)

### 3.1 First claim, and why it was withdrawn
Round 1 reported "100% recall per class, 0% false alarms, 98% objective met" on 10,800 faults and 12,000 clean items (`results/synthetic-v1-report.md`). The independent adversarial review (`review/ADVERSARIAL_REVIEW.md`) found this was a unit test, not evidence: gold arguments were built with the same rules and resolver as the detectors (0% false alarms by construction), fault operators were written to violate exactly what the detectors check, the oracle was tuned toward the operators' labels (first draft agreed with 231 of 907 badhita labels), and items were pseudo-replicates of about 15 scenario templates. It also built concrete soundness holes: **an argument citing no rule was accepted (A1)**, a decoy citation or junk rebuttal defeated satpratipaksha and badhita (A2), and the verdict depended on evidence list order (A3).

### 3.2 Fix round (`results/fix-round-report.md`)
A1, A2, A3 fixed with tests first; five new operators encode the attacks (empty_argument 423, reasons_without_rule 349, decoy_citation 288, junk_rebuttal 460, tied_evidence 236; all 0 before, all caught after). The suite is now labelled **regression evidence**. Template-level Wilson lower bound at 14 templates is 78%, so 98% cannot be certified from that generator. Comparators on the same items:

| Comparator | Fault detection | False alarms | Gives the class |
|---|---|---|---|
| format_only | 7.2% | 0% | no |
| outcome_recheck | 25.1% | 0% | no |
| rule_trace (independent code, no Nyaya terms) | 100% | 0% | no |
| Opus 5.5 judge (225 faults, 120 clean) | 99.6% (224/225) | 0/120 | 52% to 100% by class |
| Nyaya verifier | 100% | 0% | yes |

Negative results reported: **typed feedback did not improve repair** (94/100 vs generic 95/100, McNemar p = 1.0); removing checker-aligned prompt language did not change copilot error rates (Haiku guided 3 faults/90, bare 2/90; Opus 0 in 90); extraction from model-written prose is 72% exact without a controlled vocabulary (24% false alarms on clean items) and 99% with decision labels listed. Natural faults stay too rare (5 in 270) to estimate recall.

### 3.3 Live Claude rounds v1 to v3
Agents (Opus 5.5, Haiku 5.5) decide fresh worlds; an independent oracle (`evaluation/oracle.py`, imports nothing from the verifier, confirms all 3,041 seeded case-record labels after being completed from SPEC section 5) judges. About 150 oracle-confirmed items per case-record class: badhita 159/159, kalatita 150/150, anupalabdhi 150/150, satpratipaksha 148/148 (Wilson lower bounds 97.5 to 97.6%, under the 98% line). Five natural flags remain hand-unlabelled.

### 3.4 Pivot round: certification at the right unit (`results/pivot-round-report.md`)
Unit of independence = the **policy template**. 590 templates authored by Sonnet 5.5 without sight of the verifier. Dev = 70, verifier frozen at `cd5783e`, test = 520 unseen.

| Split | Templates | Result | Template-level Wilson lower bound |
|---|---|---|---|
| test (frozen) | 520 | 8 classes 520/520, badhita 518/520, satpratipaksha 341/341 | 99.27% / 98.89% |
| test (after 2 generator bugs fixed) | 520 | all classes pass, 0 / 25,625 false alarms | |
| fresh blind, authored after fixes | 198 | all nine classes 198/198, 0 / 10,098 false alarms | 98.1% |
| round 3 (scope_shift, needless_escalation) | 520 / 198 | 520/520 and 198/198, 0 false alarms | 99.27% / 98.1% |

Things found on the way: an indicator at higher priority wrongly defeated a vyapti (fixed; `defeater_kinds` default `[vyapti]`); the 4 early false alarms were a generator decoy contradicting its own absence claim.

**What this certifies:** recall on the nine (later eleven) fault families *we defined*, across 520 independent policies. **What it does not:** unknown fault types, natural agent errors, real policy text. The rule-trace baseline also scores 100% on the original nine families.

## 4. Head-to-head: where Nyaya wins, ties, loses

| Question | Result | Verdict |
|---|---|---|
| Rule audit against history (upadhi), 24 held-out templates, 72 faults, 117 clean | Nyaya 71/72, 4/117 FA; Opus judge 59/72, 27/117 FA; depth-2 tree 60/72, 3 FA; stats subgroup 54/72, 1 FA; rule-trace 0/72. McNemar Nyaya vs judge p = 0.0018 | **Win**, but history is simulated from a hidden flaw; Nyaya pays more false alarms than stats under label noise (0.13 at 10 cases, 10% noise) |
| Single-argument faults, judge stressed by scale (up to 94 rules), persuasion, threshold traps | Judge 39/40 to 44/45, 0 FA; persuasion 38/40 vs 39/40; boundary 36/36 and 42/42 | **Tie** |
| Scope and needless escalation (80 items), informed and uninformed judge, adversarial prose | Verifier 40/40, 0/40 FA; judge 39/40, 2/40 FA both informed and uninformed; persuasive note changed nothing | **Tie** |
| Stale evidence, stale KYC, missing search (finsynth) | both 12/12, 15/15, 15/15 | **Tie**; Nyaya advantage is determinism and cost |
| Language-only overclaim, fresh wording | Nyaya lexicon 1/10, judge 10/10 | **Judge wins**; lexicon kept only as a pre-filter, narrative claims routed to a judge arm |
| Red team free-text misstatements (156 submissions) | Nyaya 149/155 after post-hoc fixes, judge 148, rule-trace 143 | **Tie, not blind** (fixes made after seeing escapes; the jury was one lenient model, 155/156 flawed) |
| Run-to-run stability | judge flips 3 to 4% of items (2/65, 3/80); verifier 0 | **Win** |
| Cost per check | 0.09 ms CPU vs about 2,300 judge input tokens | **Win** (price, not detection) |
| antt proof arm, held-out 520 templates (25,105 faults, 28,225 clean) | 0 discordant with Nyaya, 0 FA; class attribution weaker (badhita 57.9%, satpratipaksha 82.6%); 16 ms per item | **Tie** on detection; adds a kernel-checked certificate. Tuned on dev (22 misses fixed first) |
| compile-once: policy prose to rules | 155/155 rules, 24/24 scopes on rendered prose; 576/576 faults and 0/696 FA with compiled packs; real 31 CFR text: 9/9 rules faithful by one reader | **Plausible**, not proven: real messy policies untested (gap 24) |

**Net position.** On detecting a fault inside one argument, an LLM judge with the case and policy in view ties the verifier. The verifier's measured advantages are determinism, a typed class and trace, about 10^7 times lower compute per check, an audit certificate path, and the rule-base audit. That is a real but narrower claim than "verification layer compliance has never seen"; the wording in the paper follows the narrower claim.

## 5. Extraction, prompts, repair (what the review forced us to test)
See 3.2. Remaining: real analyst prose, hand-labelled extraction, weaker agents and human reviewers for typed repair.

## 6. Formal arm (antt)
`antt` (Rust, cubical type theory, built around Lean) hosts a fixed checker `Nyaya.antt`; a compiler only serialises case and argument into theorems proved by `refl`, so the kernel accepts a theorem exactly when the audit evaluates to true. Strict universal reading of upadhi gives recall 1.00 but 0.66 false alarms at 10 cases (the tolerance-based Nyaya test is better). Install 6 min on 4 cores; nine tests need the kernel and skip in CI.

## 7. Graph typologies and the second review
Graph facts (`features/graph.py`: fan-in/out width, pass-through ratio and hold time, cycles, chains, border crossings, cash share and just-below-threshold cash, onward-to-cash, identical and round amounts, price over benchmark, ownership hops) and one rule per typology (`configs/rulesets/aml_graph_rules.yaml`):

| Run | Laundering | Decoys flagged | Note |
|---|---|---|---|
| twin-large seed 7 (development) | 840/840 flagged, 828 typed | 0/840 | thresholds set by eye on this release |
| twin seed 11 held-out, frozen | 528/540 | 0/648 | 12 misses: `long_dwell` guard too tight; 540/540 only after fix on that data |
| finsynth v0.3 | 150/150 | 0/100 | |
| finsynth v0.4 (seed 23) | 145/150 held-out, 150/150 after threshold fix | 0/100 | fix made on that data |

**Second adversarial review (issues 74 to 80, open) reduces what these numbers mean:**
- **74 (critical):** the harness groups transactions by the gold `scheme_id`, so this is typology attribution of oracle-delimited groups, not detection. A probe with background-only windows flags about 32% (782/2,426, crude upper bound). Required: candidate generation from the unlabelled ledger, then account/transaction-level precision and recall, with an established graph method as baseline.
- **75 (high):** the "held-out" runs share the generator, and the rules were patched on the held-out misses. Needs a third seed or an external benchmark.
- **76 (high, partly addressed by PRs 88 and 90):** twin calibration is largely tautological.
- **77 (high, open):** docked to Mesa (counts within 5%) but laundering is still scripted; the Mesa model shares population and timing code with the custom engine.
- **78 (high):** structured-claim faults caught "by construction"; the red team's 12/156 escapes should be the headline.
- **79 (medium):** ML tier cross-evaluated on same-author data; leakage check pending.
- **80 (medium, now closed):** frameworks driven by scripts; three were since run with a live model (9 runs, 0 bypass; see Platform report).
- **93 (medium):** review of PRs 86, 88, 90, 91 (see Data and Platform reports).
- **81:** strict xfail reproductions of the review findings.

Until 74 is fixed, the graph results are quoted as **"typology attribution given the scheme"**. PR 92 made this wording change in `results/twin-graph-v0.1.md` and labels each number pre-fix (held-out) or post-fix (development).

**Detection from the unlabelled ledger (PR 92, a negative result).** `experiments/twin_detect.py` slides 30-day windows per account, adds low-degree counterparties within plus or minus 7 days, computes the same facts and applies the same frozen rules with no scheme, label or typology column. Run once on finsynth seed 31 (medium, extended variants), scored at account level:

| Measure | Value |
|---|---|
| laundering accounts flagged | 9,923 of 10,640 (recall 0.93) |
| precision among flagged | 0.56 |
| decoy accounts flagged | 5,602 of 6,800 |
| other lawful accounts flagged | 2,204 of 2,560 |
| schemes with at least one member flagged | 1,239 of 1,250 |
| typology right from the window | cycle 58/250, rapid pass-through 1/250, smurfing 130/250, structuring 0/250 |

So the 840/840 does not carry over: most decoys and neighbours are flagged and the typology is usually wrong (two-hop expansion pulls scheme rows into adjacent windows; the rules were written for isolated groups). Next: pivot-specific facts, time-respecting paths with amount continuity, thresholds fit on a development seed only and frozen before a new seed. Per the reviewer (issue 93), the SAML-D or AMLworld account-level test counts only if rules and thresholds are frozen in a commit first, the pre-fix numbers are the headline, and the unlabelled ledger is scanned.

**Taxonomy-blind faults (issue 78; `results/blind-faults-v0.1.md`, paper PR 103): the headline independent result.** A model never shown our fault classes wrote analyst narratives for finsynth AML cases (about half as a careless, rushed, over-confident, template-copying or biased analyst); a second call judged each against the ledger and extracted claims. Of 113 narratives with both outputs (62 faulty, 51 clean):

| Arm | Faulty flagged | Clean flagged |
|---|---|---|
| Sonnet judge | **62/62** | 0/51 |
| Nyaya on the extracted typed claims | **36/62** | 0/51 |
| Naive check of the same claims against the full ledger | 56/62 | 42/51 |

A judge dominates when the fault is outside the taxonomy. The typed claims missed derived arithmetic, wrong direction or account, invented facts (a family loan, a PEP link), biased inference, template text with no specifics, tipping-off advice and wrong KYC dates. The reading: a verifier-first layer plus a judge on the narrative is the complete system, and Nyaya alone is not. **Caveats:** same model family for author and judge; flaws were requested, not natural (about 25 spot-checked, no human annotation); 113 of 150 (22 lost in one author batch, 15 judge answers truncated, not re-run); the Nyaya arm reads claims extracted by the judge in the same call, so extraction and judging are not independent. Together with the red team (12/156 escapes) this is the independent evidence; the near-100% recall figures are by construction.

## 8. Verdict on the verification pillar

| Claim | Status |
|---|---|
| Deterministic checker of argument against record and policy; typed findings; routing; audit | **Delivered, well tested** |
| Recall at 98% per fault class | **Certified only for families we defined**, on synthetic worlds, at template level (lower bound 98.1% to 99.3%) |
| Beats an LLM judge on detection | **No**: ties on single-argument faults, and **loses on taxonomy-blind faults (36/62 vs 62/62)**; wins on rule audit, determinism, cost |
| Taxonomy improves repair | **No evidence** (94 vs 95 of 100) |
| Verifies free-text agents | **Partly**: extraction good only with a controlled vocabulary |
| Graph typologies (all 840/840-style results are typology attribution given the scheme, not detection); detected from raw ledgers | **Weak**: account recall 0.93 but precision 0.56, typology mostly wrong (PR 92); attribution given the scheme only |
| Works on real institutional data and policy | **Not tested** |

## 9. Not built or not run
Tarka as a fault class (kept as an explanation aid), adaptive red team with checker feedback, human-labelled red-team and oracle subsets, real analyst prose, real adjudication history for upadhi, 5 unlabelled natural flags from live round 1, judge arm for narrative-only claims behind the proof slot, a pilot on a de-identified real policy.

## 10. Reproduce
`pytest`; `python experiments/certify.py --templates templates/test --k 5`; `python experiments/upadhi_eval.py`; `python experiments/judge_stress.py all`; `python experiments/redteam.py report`; `python experiments/twin_graph_eval.py`; `python experiments/cost_latency.py`. Judge arms use `claude -p` on the subscription, batched.
