# Open issues, review findings and roadmap, by layer

Status as of 2026-12-19. Source of truth is the GitHub issue list (labels `review` and `gap`); this page groups them by layer (data, software and rules, ML, LLM agents, AI verification) plus the cross-cutting platform. Layers are reported separately and are not compared with each other. Reports: [README](README.md).

## Standing rules that shape the work
- No mocks, stubs or shortcuts that make work look like it meets goals; prefer established methods and validate any custom replacement against them, reporting negatives. Scripted or simulated agents are always labelled as such.
- A negative result triggers research, TRIZ and a pivot, never a stop.
- Every stage is checked by an independent adversarial reviewer (issues labelled `review`).
- Model calls are minimal and batched (`claude -p` on the subscription, no paid API).
- Merging is automatic on green CI; the Spark folder follows `main`.

## Open review issues (independent reviewer, all open)
| # | Sev | Layer | Finding | Required to close |
|---|---|---|---|---|
| 74 | critical | Software and rules, Data | Graph-rule results use gold `scheme_id` to isolate schemes | PR 92 reworded claims and measured unlabelled-ledger detection (account recall 0.93, precision 0.56, typology mostly wrong). Open: better scheme discovery; account-level test vs an established graph baseline |
| 75 | high | Software and rules | "Held-out" graph runs share the generator and were patched on their own misses | PRs 91 and 92 label results pre-fix vs development and "unseen, not independent". Open: SAML-D or AMLworld account-level run with rules frozen in a commit first |
| 76 | high | Data | Twin calibration 10/10 is largely tautological | PRs 88 and 90 relabelled parameter-recovery checks and compared with SAML-D and PaySim. Open: degree tail 3 to 5 times too light, Benford too clean, burstiness and weekday in-sample, gate `degree_tail >= 4` too loose |
| 77 | high | Data | Custom ABM not validated against Mesa; laundering is scripted injection | Mesa docking, Sobol sensitivity and ODD done (PR 88). Open: crime still scripted; Mesa model shares code with the engine; emergent criminal agents needed |
| 78 | high | Verification, Data | Fault recall is by construction (structured-field perturbations, shared phrase list) | Taxonomy-blind test run (113 narratives): judge 62/62, Nyaya typed claims 36/62, 0/51 false alarms each, with same-family and requested-flaw caveats. Open: human-written or human-labelled narratives, a judge from another model family, extraction independent of judging, all 150 cases; red-team escapes (12/156) stay a headline |
| 79 | medium | ML | ML tier trained on finsynth, evaluated on twin, same author; SAML-D leakage unchecked | PR 101 replaced the whole-period SAML-D numbers with a leakage-free time-split protocol (LightGBM PR-AUC 0.287, P 31.8%, R 43.2%; earlier 99.98% recall superseded). Open: finsynth-to-twin cross-evaluation is still same-author |
| 80 | closed | LLM agents | Framework integrations driven by scripts | closed by PR 85: LangGraph, OpenAI Agents, AutoGen live (9 runs, 0 bypass). Follow-ups: adversarial prompts, Hermes and CrewAI with an LLM |
| 93 | medium | Software and rules, ML, Data | Review of PRs 86, 88, 90, 91: SAML-D no longer blind; evidence trusted by source label; Mesa model shares code; loose degree-tail gate; `large` not seed-comparable | freeze rules in a commit before any SAML-D run; provenance for evidence; tighten gate; PR-AUC and alert-budget precision |
| 81 | n/a | all | xfail reproductions of the review findings | each xfail flips to pass as its issue is fixed |

## Open gap issues (platform finds, research fixes)
24 compile-once misreads exceptions and cross-references on messy text; 27 language-only overclaim invisible (judge arm planned); 30 AML pack cannot justify 200/250 finsynth cases; 31 claim-level AML faults not checkable; 32 fraud undecidable on 103/120; 33 wrong_scope and alias/initial names; 47 graph-pattern typologies and unused ownership graph.

## Work plan by layer
**Data**
1. Mesa docking done (custom engine kept as generator, Mesa as CI reference). Next: heavier-tailed degree distribution, emergent adaptive criminal agents, tighten the release gate.
2. Natural-fault set: LLM-written faults by agents not shown the taxonomy; human-labelled subset with a second labeller.
3. Messy policy documents (LLM re-authored) and analyst free text without THESIS/DECISION markers.
4. Evasion levels in finsynth; calibration against held-back statistics; open-data refresh job.

**Software and rules**
1. Improve 74: scheme discovery from the raw ledger, then a frozen-rules SAML-D or AMLworld account-level test; over-invoicing needs a price benchmark.

**ML**
1. Improve recall at a fixed alert budget on the time-split SAML-D protocol; report PR-AUC; same-author cross-evaluation (finsynth to twin) stays a caveat.

**LLM agents and platform**
1. Close coverage gaps 30, 31, 32, 47 with features that read raw transactions, payee and reset data, ownership.
2. Done for three frameworks (small sample); next adversarial and larger runs, Hermes and CrewAI with an LLM; keep labelling scripted runs.
3. Leakage-safe ML evaluation done for SAML-D (79); improve recall at fixed alert budget; ASGI front end and gRPC only on demand.

**Verification**
1. Improve 74: scheme discovery from the raw ledger (pivot facts, time-respecting paths with amount continuity), then a frozen-rules SAML-D or AMLworld account-level test.
2. Judge arm for narrative-only claims behind the proof slot, measure verifier-first routing cost (the blind test shows the judge is needed for faults outside the taxonomy).
3. Adaptive red team with checker feedback; second human labeller; real analyst prose; real adjudication history for upadhi.
4. Compile real policy text at scale and run it through the verifier.

## Feedback loop
Platform runs cases and files `gap` issues; the research thread fixes them through head-to-head arms (Nyaya, antt, judge, rule-trace); the data layer adds the behaviours that expose weaknesses; the adversarial reviewer files `review` issues against every layer; reports, paper and explainer are updated at each milestone.
