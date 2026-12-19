# Open issues, review findings and roadmap across the three pillars

Status as of 2026-12-19. Source of truth is the GitHub issue list (labels `review` and `gap`); this page groups them by pillar and orders the work. Reports: [Data](01-data-pillar.md), [Platform](02-platform-pillar.md), [Verification](03-verification-pillar.md).

## Standing rules that shape the work
- No mocks, stubs or shortcuts that make work look like it meets goals; prefer established methods and validate any custom replacement against them, reporting negatives. Scripted or simulated agents are always labelled as such.
- A negative result triggers research, TRIZ and a pivot, never a stop.
- Every stage is checked by an independent adversarial reviewer (issues labelled `review`).
- Model calls are minimal and batched (`claude -p` on the subscription, no paid API).
- Merging is automatic on green CI; the Spark folder follows `main`.

## Open review issues (independent reviewer, all open)
| # | Sev | Pillar | Finding | Required to close |
|---|---|---|---|---|
| 74 | critical | Verification, Data | Graph-rule results use gold `scheme_id` to isolate schemes | detect schemes from the unlabelled ledger; report account/transaction-level P/R vs an established graph baseline |
| 75 | high | Verification | "Held-out" graph runs share the generator and were patched on their own misses | a third unseen seed and an external benchmark (SAML-D, AMLworld) with rules frozen first |
| 76 | high | Data | Twin calibration 10/10 is largely tautological | calibration against statistics the generator does not load; stylised-fact tests (heavy tails, inter-event times, degree distribution) |
| 77 | high | Data | Custom ABM not validated against Mesa; laundering is scripted injection | Mesa 3 slice, docking (KS tests), sensitivity analysis, ODD; state plainly that schemes are scripted |
| 78 | high | Verification, Data | Fault recall is by construction (structured-field perturbations, shared phrase list) | LLM-written natural faults at scale, natural-language-only claims, red-team escapes (12/156) as headline |
| 79 | medium | Platform, Data | ML tier trained on finsynth, evaluated on twin, same author; SAML-D leakage unchecked | split by account and time; cross-author benchmark |
| 80 | closed | Platform | Framework integrations driven by scripts | closed by PR 85: LangGraph, OpenAI Agents, AutoGen live (9 runs, 0 bypass). Follow-ups: adversarial prompts, Hermes and CrewAI with an LLM |
| 81 | n/a | all | xfail reproductions of the review findings | each xfail flips to pass as its issue is fixed |

## Open gap issues (platform finds, research fixes)
24 compile-once misreads exceptions and cross-references on messy text; 27 language-only overclaim invisible (judge arm planned); 30 AML pack cannot justify 200/250 finsynth cases; 31 claim-level AML faults not checkable; 32 fraud undecidable on 103/120; 33 wrong_scope and alias/initial names; 47 graph-pattern typologies and unused ownership graph.

## Work plan by pillar
**Data**
1. Mesa docking of the twin (in progress in its own thread), then decide switch or justify with numbers.
2. Natural-fault set: LLM-written faults by agents not shown the taxonomy; human-labelled subset with a second labeller.
3. Messy policy documents (LLM re-authored) and analyst free text without THESIS/DECISION markers.
4. Evasion levels in finsynth; calibration against held-back statistics; open-data refresh job.

**Platform**
1. Close coverage gaps 30, 31, 32, 47 with features that read raw transactions, payee and reset data, ownership.
2. Done for three frameworks (small sample); next adversarial and larger runs, Hermes and CrewAI with an LLM; keep labelling scripted runs.
3. Leakage-safe ML evaluation (79); ASGI front end and gRPC only on demand.

**Verification**
1. Fix 74 first: scheme discovery from the raw ledger, then re-run all graph numbers and reword claims until done.
2. Judge arm for narrative-only claims behind the proof slot, measure verifier-first routing cost.
3. Adaptive red team with checker feedback; second human labeller; real analyst prose; real adjudication history for upadhi.
4. Compile real policy text at scale and run it through the verifier.

## Feedback loop
Platform runs cases and files `gap` issues; the research thread fixes them through head-to-head arms (Nyaya, antt, judge, rule-trace); the data pillar adds the behaviours that expose weaknesses; the adversarial reviewer files `review` issues against all three; reports, paper and explainer are updated at each milestone.
