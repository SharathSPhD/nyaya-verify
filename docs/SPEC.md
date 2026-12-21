> Historical design record. Recall and false-alarm figures mentioned here come from private research runs and are not reproduced or verifiable from this repository.

# nyaya-verify: specification v0.1

Status: draft for review. Direction chosen by the user on 2026-12-18: **common core across
screening, AML and fraud**. Objectives set by the user on 2026-12-18: per-class recall 98%; false-alarm ceiling 5% (assumed, to confirm). End goal: paper and library. Agent under test: real Claude agent via API.

## 1. Purpose

A domain-agnostic verifier that checks the *argument* behind an agentic AI decision in
financial crime. The agent emits a Nyaya five-member argument (a claim graph). The verifier
checks each member against the case record and a versioned policy store (vyapti store),
and returns typed findings using the hetvabhasa taxonomy, plus a routed verdict.

Non-goals for v0.1: training models; real-time authorisation-path fraud scoring; free-text
claim extraction (an adapter port exists, a rule-based stub ships).

## 2. Design principles

- **Spec-driven**: every requirement has an ID (REQ-x). Tests cite the IDs they cover.
- **TDD**: tests are written before implementation for each REQ.
- **Config-driven**: domains, rules, thresholds, routing, generator rates, objectives and
  statistical settings live in YAML. Code holds no domain constants.
- **Hexagonal / SOLID**: the core knows only Nyaya logic. Domains plug in as packs
  (YAML + optional world generator class) through a registry. Detectors are strategies
  registered by name (open/closed). Ports for LLM agents and claim extractors.
- **Determinism**: same config + seed gives byte-identical datasets and reports.
- **Sublation, never deletion** (badha): conflicting evidence is ranked, not dropped, and
  every sublation is recorded in the finding trail.

## 3. Domain model (REQ-M)

- **REQ-M1 Evidence**: `id, subject, pramana ∈ {pratyaksha, anumana, upamana, shabda},
  source, facts{attr: value}, observed_at, valid_from?, valid_to?`.
- **REQ-M2 Case**: `id, domain, decision_time, entities[], evidence[], searches[]`.
  A `SearchRecord` is `id, pratiyogin (what was searched for), subject, sources[],
  variants_checked, window_from, window_to`.
- **REQ-M3 Rule (vyapti)**: `id, version, kind ∈ {vyapti, indicator}, priority (int),
  effective_from, effective_to?, conclusion{predicate, value}, when{all:[conditions]}`.
  A condition is `{attr, op ∈ {eq, ne, gt, ge, lt, le, in}, value}`.
  `vyapti` = invariable rule; `indicator` = statistical red flag that may not decide alone.
- **REQ-M4 Argument**: `case_id, pratijna{subject, predicate, value}, hetu[{id, subject,
  attr, value, evidence_refs[]}], udaharana[{rule_id, version}], nigamana{decision},
  rebuttals[{rule_id, reason}], absence_claims[{pratiyogin, subject, search_ref}],
  narrative (free text, not verified in v0.1)`.
- **REQ-M5 Domain pack**: `name, predicates{predicate: [value_a, value_b]} (binary
  opposition), decisions{predicate: {value: decision}}, pramana_precedence[],
  rules[], absence_requirements{pratiyogin: {sources[], min_variants, window_days}}`.

## 4. Fact resolution with sublation (REQ-F)

- **REQ-F1** The record value of `(subject, attr)` is taken from the evidence with the highest
  pramana precedence (pack order), ties broken by latest `observed_at`, then by evidence id, so
  the record never depends on list order.
- **REQ-F4** Evidence of equal pramana and equal `observed_at` that disagrees makes the fact
  *contested*. The record keeps the lowest-id value deterministically; the trace lists the
  contested fact; a hetu that relies on it raises `svarupa_asiddha/tied_evidence` (unestablished).
- **REQ-F2** Lower-ranked conflicting values are kept as *sublated* facts with a pointer to
  the sublating evidence.
- **REQ-F3** Evidence not valid at `decision_time` (outside `valid_from..valid_to`, or
  observed after `decision_time`) is excluded from the record and kept as *mistimed*.

## 5. Detectors (REQ-D)

Each detector returns zero or more `Finding{hetvabhasa, subtype, member, message, refs}`.

| REQ | Detector | Fires when |
|---|---|---|
| D1 | ashraya-asiddha | pratijna subject or a hetu subject is not an entity of the case |
| D2 | svarupa-asiddha | a hetu cites no evidence, cites evidence not in the case, or its value differs from the cited evidence's value; a rebuttal carries a typed `ground` (`lower_priority`, `conditions_unmet`, `not_in_force`) that the record does not support (`rebuttal_ground_false`); with `rebuttal_requires_ground` a free-text-only rebuttal is `untyped_rebuttal` |
| D3 | vyapyatva-asiddha | a cited rule id or version is not in the store |
| D4 | kalatita | a cited rule is not in force at decision_time, or a hetu relies only on mistimed evidence (REQ-F3) |
| D5 | badhita | a hetu value matches only sublated evidence (REQ-F2); or a rule of higher priority than every *effective* cited supporting rule (in force and holding on the record; 0 if none), evaluated on the record, concludes the opposite of the pratijna |
| D6 | viruddha | a cited rule concludes the opposite of the pratijna; or the nigamana decision is not the pack's decision for the pratijna |
| D7 | savyabhichara | no cited rule concludes the thesis and the decision is not the escalation decision (`no_supporting_rule`; includes empty arguments); a cited supporting vyapti does not hold on the record (`cited_rule_unsatisfied`, covers decoy citations); all cited rules are indicators (no vyapti) for a decisive thesis; or the hetu set leaves some condition of every cited vyapti unstated (reason too broad); or a stated hetu fails the cited rule's condition |
| D8 | satpratipaksha | a rule of equal priority to the strongest *effective* cited supporting rule, evaluated on the record, concludes the opposite and the decision is not the escalation decision. Under `rebuttal_policy: strict` (default) a rebuttal never clears it, because no free-text reason can defeat a rule of equal priority; `name_only` is the legacy policy, kept to reproduce review B2 |
| D9 | anupalabdhi | an absence claim lacks a search record, or the search does not meet the pack's adequacy requirement (sources, variants, window); or a hetu states an absence (`attr` in `absence_requirements`, value false) with no absence claim (`negative_without_search`) |
| D11 | upadhi (tier 3) | history of past adjudicated cases is supplied; the cited vyapti's concomitance holds in history only where a hidden condition U holds (U pervades the sadhya, does not pervade the hetu, explains most failures), and U is false on this case: `savyabhichara/upadhi_unmet` (warning if U is unknown). Tolerances `upadhi_eps`, `upadhi_min_counter`, `upadhi_coverage` in config |
| D10 | tarka (tier 2) | counterfactual: dropping a hetu still satisfies the cited rule (non-load-bearing reason). Reported as a warning, not a fault |

- **REQ-D11** Detectors are registered by name and enabled, ordered and tiered by config.
- **REQ-D12** A clean gold argument yields zero fault findings (no false alarms by construction).

## 6. Verdict and routing (REQ-V)

- **REQ-V1** Verdict ∈ {accept, repair, escalate, reject}. No findings → accept.
- **REQ-V2** Each hetvabhasa class maps to an action in config; the verdict is the most
  severe action across findings (accept < repair < escalate < reject).
- **REQ-V3** Tier-2 detectors run only if a gate fires: tier-1 found nothing *and* the case risk
  tier is in the configured set, or the config forces tier 2 (TRIZ C3).
- **REQ-V4** The verifier returns a trace: resolved record, sublations, findings, verdict,
  detector timings, config hash. This is the audit record.

## 7. Synthetic data with seeded faults (REQ-S)

- **REQ-S1** Per-domain world generators produce cases from config distributions and a seed.
  Screening derives name similarity from generated names with transliteration, word-order,
  typo and honorific variants (Jaro-Winkler), not from a sampled number.
- **REQ-S2** A generic gold builder derives the correct argument by evaluating the pack's rules
  on the record: pick the thesis from the highest-priority satisfied vyapti, cite it, state its
  conditions as hetu bound to record evidence, add rebuttals for lower-or-equal opposing rules
  that are defeated, add absence claims with adequate searches. Cases with an unresolved
  equal-priority conflict get decision `escalate` (gold).
- **REQ-S3** Fault operators, one or more per class, mutate a gold (case, argument) pair into a
  faulty pair labelled with class, subtype and difficulty ∈ {obvious, subtle}. Operators are
  generic across domains. Rates come from config.
- **REQ-S4** Every faulty item has a matched clean control (same world, gold argument).
- **REQ-S5** Decoys: clean items with surface noise (irrelevant extra evidence, extra
  non-decisive indicators cited alongside a vyapti, reordered hetu) to measure false alarms.
- **REQ-S6** Datasets are JSONL with a manifest (config hash, seed, counts per class).

## 8. Evaluation and statistics (REQ-E)

- **REQ-E1** Metrics: detection recall per class, class attribution accuracy, false-alarm
  rate on controls and decoys, escalation inflation on clean items, verdict confusion matrix.
- **REQ-E2** Wilson 95% CIs on every proportion; exact McNemar for paired verifier-vs-baseline
  comparisons; percentile bootstrap for differences; sample size per class from a target
  CI half-width.
- **REQ-E3** Baseline: a format-only checker (all five members present), mirroring Pramana's
  Tier 1. LLM-judge baseline via the agent port when an API is configured.
- **REQ-E4 Objectives and pivots.** Objectives come from config (user target: per-class recall
  point ≥ 0.98, with the Wilson lower bound reported; false-alarm point ≤ 0.05). For each
  objective the report states met / not met / inconclusive. A miss is **never** a stopping
  verdict: the report diagnoses where the misses sit (class confused with, difficulty, domain,
  operator) and names the lever to change (detector, generator operator, rule pack, or
  objective). An inconclusive result reports the sample size needed.
- **REQ-E5** Seeded-to-natural transfer (phase 2): natural faults from a real agent, labelled
  by a human sample, compared with seeded recall per class.

## 9. Interfaces (REQ-I)

- **REQ-I1** CLI: `nyaya generate`, `nyaya verify`, `nyaya evaluate`, `nyaya report`.
- **REQ-I2** Python API: `Verifier.from_config(path).verify(case, argument) -> Trace`.
- **REQ-I3** Ports: `AgentPort.decide(case) -> Argument` (simulated agent and an LLM adapter),
  `ExtractorPort.extract(narrative, case) -> Argument`.

## 10. Platform architecture (REQ-P), added 2026-12-18 at the user's direction

The verifier is a **platform**, not a library bolted onto one agent. Each domain (screening,
AML, fraud, and later others) brings its own agent or copilot. An adapter connects it to the
verifier, so agents plug in and out without core changes.

```
 domain agents / copilots          adapters                 verification platform
 ┌────────────────────┐   ┌──────────────────────┐   ┌─────────────────────────────────┐
 │ screening copilot  │──▶│ native-contract      │──▶│ DomainRegistry (packs, YAML)    │
 │ AML investigator   │──▶│ narrative-extractor  │──▶│ FeatureStore (shared catalogue) │
 │ fraud copilot      │──▶│ claude-copilot       │──▶│ DetectorRegistry (hetvabhasa)   │
 │ vendor agent (API) │──▶│ custom (entry point) │──▶│ Verifier + routing + repair loop│
 └────────────────────┘   └──────────────────────┘   │ Audit trace store, metrics      │
                                                      └─────────────────────────────────┘
```

- **REQ-P1 Feature store.** One catalogue of feature definitions shared by all domains:
  `name, version, entity_kind, dtype, pramana, transform, inputs, description, domains`.
  Transforms are registered functions (e.g. Jaro-Winkler name similarity, DOB gap, jurisdiction
  risk lookup, velocity counts, device novelty). Materialised values become Evidence items with
  `source = "fs:<feature>@<version>"`, so provenance and pramana typing are automatic.
- **REQ-P2 Reuse is checked.** A pack may only reference features in the catalogue. Loading a pack
  fails if a rule uses an unknown feature. The platform reports which features each domain uses and
  which are shared (e.g. `name_similarity` serves screening and AML counterparty checks;
  `high_risk_jurisdiction` serves AML and fraud).
- **REQ-P3 Domain registry.** Packs register by name from config; adding a domain is a YAML pack
  plus, optionally, a world generator. No core code changes.
- **REQ-P4 Agent port.** `DomainAgent.decide(case) -> AgentOutput` and
  `DomainAgent.revise(case, output, findings) -> AgentOutput`. AgentOutput is whatever the agent
  natively produces (contract JSON, free narrative, tool-call log).
- **REQ-P5 Adapter port.** `AgentAdapter.to_argument(output, case) -> Argument`. Built-ins:
  `native` (agent already emits the contract), `narrative` (extracts a claim graph from free text,
  rule-based stub plus LLM-backed option), `claude-copilot` (a Claude domain copilot prompted with
  the contract schema). Third-party adapters load by dotted path from config.
- **REQ-P6 Repair loop (TRIZ C1).** For verdict `repair`, the platform sends typed findings back
  through `revise` up to `max_repair_rounds` (config), then routes the residual verdict. Metrics
  count human escalations only on residuals.
- **REQ-P7 Platform facade.** `Platform.from_config(path)` builds everything;
  `Platform.verify(domain, case, output, adapter)` and `Platform.run(domain, agent, case)`.
  A stdlib JSON HTTP endpoint (`nyaya serve`) exposes `POST /verify/{domain}`.
- **REQ-P8 Isolation.** `core` imports nothing from `domains`, `platform`, `adapters` or `synth`.
  A test enforces the dependency direction.

## 11. Open items

False-alarm ceiling (assumed 5%). Live-run evidence: (private research report, not part of this repository) Open: independent oracle for the other five classes, `satpratipaksha` world generator, n of about 190 per class to certify 98%.

## 12. Pivot log

The percentages below are development figures, measured on faults made by the same generator the checks were built
against. They are not accuracy figures for real cases.

| Date | Signal | Diagnosis | Change |
| --- | --- | --- | --- |
| 2026-12-18 | Smoke run: badhita 87.5%, anupalabdhi 97.5% | Operators seeded non-faults: `contradicted_absence` injected a hit that correctly lost sublation; `narrow_search` re-drew its dropped source per element | Fixed operators; added verifier-independent validity tests (`tests/test_operators.py`) |
| 2026-12-18 | Full run: 100% on all 27 domain×class cells, 0% false alarms, diagonal ablation | Benchmark saturated; it is co-designed with the detectors | Next: real Claude copilot faults (natural error distribution) and harder operators (paraphrased narratives through the extractor, multi-fault items, near-miss decoys) |
| 2026-12-18 | Live Opus 5.5: 150/150 accepted, 0 natural faults; Haiku: 2/150 faulty, both flagged; Claude-authored faults 122/138 flagged as intended, no verified miss | Natural faults too rare to measure recall; case-record classes (badhita, satpratipaksha, kalatita) cannot be authored from the argument alone | Next: Claude-authored case perturbations with oracle-confirmed labels, harder worlds; fix unstandardised absence claims (warning only). See (private research report, not part of this repository) |
| 2026-12-18 | Case-record perturbation with oracle: 122/122 confirmed faults flagged, 0 false alarms; hardened worlds: Opus 0/89 errors | No miss found, but per-class n is 25-37 and natural faults stay near zero | Next: independent record-resolution oracle, scale to ~150 per class, weaker/longer-policy agents. See (private research report, not part of this repository) |
| 2026-12-19 | Absence claims without a standard passed (warning); oracle shared code with verifier; natural faults near zero for strong agent | Closed gap (fault now), independent oracle (matches 3,041 seeded labels), scaled to about 150 per class, Haiku on hardened worlds | Perturbation 607/607 flagged, 0 false alarms in 176; Haiku natural faults 10/10 flagged; lower bound 97.5% at n=150. See (private research report, not part of this repository) |
| 2026-12-19 | Adversarial review (PR 3): empty argument accepted, decoy citation hides rival, junk rebuttal passes, ties flip with list order | Detectors keyed off *cited* rules; priority bars used unsatisfied citations; rebuttal checked only the rule id; sort ties undefined | REQ-F1/F4 total order and contested facts; effective-rule priorities; `no_supporting_rule` on any unlicensed thesis; strict rebuttal policy; numeric tolerance in config; five adversarial operators (0% detected by the pre-fix verifier, 100% after). Rule-trace baseline, clustered intervals, live arms: (private research report, not part of this repository) |
| 2026-12-19 | Fix round: verifier ties rule-trace and Opus judge; typed repair no better; 98% not certifiable at 14 templates | At the level of one argument against given rules, Nyaya and a rule engine are the same machine | Round 2 ((private research report, not part of this repository)): (A) 590 LLM-authored templates, dev/test split, held-out certification; (B) vyapti audit by upadhi, judge stress; (C) blind red team. Dev slice exposed a real spec bug: an indicator could defeat a vyapti; `defeater_kinds` now defaults to vyapti only. Red team exposed two gaps: negative facts without a search, false rebuttal grounds |
| 2026-12-19 | Round 3: user asked for tarka, avacchedaka-typed facts, paksata | Scope of a fact and presupposed doubt were unchecked | `Evidence.scope`, `DomainPack.attr_scopes`, `scope_mismatch`; class `paksabhasa/no_doubt_to_resolve`; operators `scope_shift`, `needless_escalation`; tarka stays a warning. Dev, held-out and fresh all 100% per template, 0 false alarms; post-hoc, see (private research report, not part of this repository) |
