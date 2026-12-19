---
title: "Nyaya-Verify: A Deterministic Navya-Nyaya Verification Layer for Agentic Financial-Crime Decisions"
author: "Sharath Sathish (with Claude as research and engineering assistant)"
date: "December 2026 (draft v0.1)"
abstract: |
  Agentic copilots now draft sanctions-screening dispositions, AML investigation narratives and fraud decisions. A wrong decision is costly, but a decision supported by an unsound *argument* is also a control failure, because the institution cannot show why it acted. We present Nyaya-Verify, a deterministic verifier that checks the argument behind an agent's decision rather than only its outcome. The agent emits a Navya-Nyaya five-member argument (thesis, reason, rule, application, conclusion) as a claim graph. The verifier checks each member against the case record and a versioned policy store, and returns typed findings drawn from the *hetvabhasa* (fallacy) taxonomy: nine classes, one detector each, routed to repair, escalation or rejection. One domain-agnostic core serves screening, AML and fraud through YAML domain packs and a shared feature store. On a seeded-fault benchmark (10,800 faulty and 12,000 clean items) every class reaches 100% recall with no false alarms, but we show this is a co-designed ceiling, not evidence of real-world performance: a shadow rules engine that rechecks only the outcome catches 25.1%, which shows the argument-level checks are necessary, and an ablation is perfectly diagonal, which shows the benchmark and detectors agree with each other. To test beyond co-design we ran live Claude agents. A strong copilot (Opus 5.5) made no natural faults in 239 cases; a weaker one (Haiku 5.5) made 2 in 150 on ordinary worlds and 10 oracle-confirmed ones in 150 hardened worlds, all flagged. We also had Claude edit case records to create faults confirmed by an independent oracle: 607 of 607 confirmed faults in four case-record classes were flagged, with 0 false alarms in 176 clean items. We conclude that the verifier shows no miss in any experiment we could run, and that its per-class recall target of 98% is **not yet certified**: at 150 instances per class the 95% Wilson lower bound is 97.5%, five of nine classes have no independent oracle, and natural-fault counts are tiny. We state the next measurements needed.
---

# 1. Introduction

Financial-crime operations are adopting LLM copilots for three tasks: deciding whether a sanctions-screening hit is a true match, deciding whether an AML alert warrants a suspicious-activity report (SAR), and deciding whether a card or account event is fraud. In each, the output that matters to a regulator or model-risk reviewer is not only the decision but the reason for it. Model-risk and suspicious-activity-reporting practice generally expects institutions to document and be able to defend the basis for a decision (we cite no specific guidance in this draft). An LLM can produce a fluent justification that does not support its own conclusion: it can cite evidence that is not in the file, rely on a rule that has been retired, ignore a stronger source that contradicts it, or claim that "no adverse media was found" after a search that could not have found any.

Two common controls address part of this. A *shadow rules engine* recomputes the decision from the case record and flags disagreement. It catches wrong outcomes but not unsound reasons that happen to reach the right outcome, and it says nothing about which part of the argument failed. An *LLM judge* reviews the reasoning, but it is itself a stochastic model, hard to audit, and open to the same failure modes it is judging.

We propose a third control with different properties: require the agent to commit to a structured argument, and verify that argument with deterministic code against the case record and the versioned policy. The structure comes from Navya-Nyaya, the Indian school of logic and epistemology that, unlike formal propositional logic, was built to classify *how reasoning goes wrong in practice*. Its taxonomy of fallacious reasons (*hetvabhasa*) and its typed sources of knowledge (*pramana*) map closely onto the failure modes above. We do not claim that Nyaya is the only way to build such a verifier; we claim it gives a compact, domain-neutral vocabulary of failure classes, which makes the verifier's output *typed* (a finding says which kind of unsoundness it saw) and therefore routable.

**Contributions.**

1. A verification architecture with one domain-agnostic core and per-domain YAML packs, serving screening, AML and fraud (Section 3), with design contradictions (recall vs analyst workload, structure vs agent flexibility, rigour vs latency, control vs realism, common core vs domain precision) resolved explicitly using TRIZ (Section 3.5).
2. Nine deterministic detectors, one per hetvabhasa class, with a precise firing condition each (Section 3.3), plus a sublation-based fact resolver (Section 3.2).
3. A seeded-fault benchmark generator with matched clean controls and decoys, and an honest account of why a 100% result on it is a ceiling (Section 4).
4. A live-agent study with real Claude copilots, Claude-authored faults, Claude-edited case records, and an independent oracle, including what the study can and cannot establish about a 98% per-class recall objective (Section 5).

**What this paper does not show.** It does not show that the verifier works on real institutional data, that its policy packs capture real policy, or that it reaches 98% recall per class. We say precisely what it does show in Section 6.

# 2. Background and related work

**Pramana (the author's prior work).** The author's earlier paper, *Pramana: Fine-Tuning Large Language Models for Epistemic Reasoning through Navya-Nyaya* (arXiv:2604.04937), fine-tuned Llama 3.2-3B and DeepSeek-R1-Distill-Llama-8B on 55 logic problems structured in six phases (doubt analysis, evidence source, five-member syllogism, counterfactual check, fallacy detection, final determination). It reports 100% semantic correctness for Stage 1 on held-out problems but only 40% strict format adherence. The author's notes on the accompanying repository record that a "vyapti" probe (50 probes with 50 controls) showed no gain from Nyaya fine-tuning on the probes (24% for the Stage 1 model against 28% for the base model), and that all 416 failures could be classified with the hetvabhasa taxonomy.[^pramana] The present work follows from that result: if fine-tuning does not make a model reason in Nyaya form reliably, the structure can be *demanded at inference time and checked*, instead of trained in. The failure taxonomy that classified Pramana's failures becomes the verifier's output type.

[^pramana]: The probe figures come from the author's project notes, not from the arXiv abstract; they should be checked against the paper and repository before submission.

**Neurosymbolic verification and reasoning checking.** Checking LLM output with symbolic code is established: program-aided and tool-augmented reasoning, solver-backed verification of chains of thought, and "LLM-as-judge" evaluation all address pieces of it. Our setting differs in that the verifier checks an argument against a *closed* case record and a *closed* policy store, so verification is decidable and cheap, and no model is in the loop at verification time. We do not benchmark against these methods here; Section 7 lists this as missing work.

**Fincrime AI controls.** Screening, transaction monitoring and fraud systems are usually validated by outcome metrics (alert precision, SAR conversion, sanctions-list coverage) and by sampling. We are not aware of a published taxonomy of *argument-level* failures for LLM-drafted dispositions; we make no claim of novelty beyond "applied here," and have not done a systematic literature search for this draft.

**Navya-Nyaya.** The five-member argument (*pratijna* thesis, *hetu* reason, *udaharana* example with a universal rule, *upanaya* application, *nigamana* conclusion) and the fallacy classes of the *hetvabhasa* are standard in the tradition. We use the classical names but implement only the computationally checkable core. In particular we make no claim about the faithfulness of our operationalisation to any specific Navya-Nyaya school; it is an engineering reading.

# 3. System

## 3.1 Domain model

A *case* holds entities, evidence items and search records, and a decision time. Each evidence item has a *pramana* type (*pratyaksha* direct observation, *anumana* inference, *upamana* analogy, *shabda* testimony), a source, facts as attribute-value pairs, an observation time and an optional validity window. A *rule* (*vyapti*) has an id, a version, a priority, an effective window, a conclusion and a conjunction of conditions. It is either an invariable rule (*vyapti*) or a statistical *indicator* that may not decide alone. An *argument* has a thesis, a list of reasons each citing evidence ids, a list of cited rules with versions, a conclusion decision, explicit rebuttals of opposing rules, and absence claims each pointing at a search record.

A *domain pack* supplies the predicate oppositions (such as match vs non-match), the decision map, the pramana precedence order, absence-search adequacy standards (sources, name variants, window) and the rules. The three packs are small (8 screening, 8 AML, 7 fraud rules), written for this study; they are illustrative, not drawn from any institution's policy.

## 3.2 Fact resolution with sublation

The verifier first resolves the *record* value of every subject-attribute pair. The value from the highest-ranked pramana wins, ties broken by latest observation. Lower-ranked conflicting values are not dropped but kept as *sublated* facts with a pointer to the evidence that sublated them (*badha*). Evidence not valid at decision time (outside its validity window, or observed after the decision) is kept as *mistimed*. This distinguishes "the agent cited something that is false" from "the agent cited something that is true but overridden", which matters for repair.

## 3.3 Detectors

Each detector returns typed findings with a subtype and the members implicated.

| Class | Fires when |
|---|---|
| *ashraya-asiddha* (unestablished locus) | the thesis or a reason concerns a subject that is not an entity of the case |
| *svarupa-asiddha* (unestablished reason) | a reason cites no evidence, cites evidence not in the case, or states a value that differs from the cited evidence |
| *vyapyatva-asiddha* (unestablished rule) | a cited rule id or version is not in the policy store |
| *kalatita* (mistimed) | a cited rule is not in force at decision time, or a reason rests only on mistimed evidence |
| *badhita* (sublated) | a reason matches only sublated evidence, or a higher-priority rule evaluated on the record concludes the opposite |
| *viruddha* (self-contradicting) | a cited rule concludes the opposite of the thesis, or the conclusion is not the decision the pack assigns to the thesis |
| *savyabhichara* (too broad) | all cited rules are indicators for a decisive thesis, or the stated reasons leave a condition of every cited rule unstated, or a stated reason fails the rule's condition |
| *satpratipaksha* (counterbalanced) | an equal-priority rule, evaluated on the record, concludes the opposite and the argument has no rebuttal naming it |
| *anupalabdhi* (invalid absence) | an absence claim lacks a search record, the search fails the pack's adequacy standard, the record contradicts the absence, or the pack has no adequacy standard for the claim |

A tenth, tier-2 detector (*tarka*) runs a counterfactual: if dropping a reason still satisfies the cited rule, the reason is not load-bearing. It reports a warning, not a fault, and is not part of the recall results below.

## 3.4 Verdict, routing and repair

Findings map by configuration to actions (accept, repair, escalate, reject); the verdict is the most severe. Classes that an agent can fix by regenerating (unestablished reason, rule or locus, and mistimed) are returned to the agent as typed feedback in a repair loop of bounded length. Classes that signal a genuine conflict (sublated, counterbalanced) go to a human. A clean argument yields no findings by construction of the gold builder, and the verifier returns an audit trace: resolved record, sublations, findings, verdict, timings and configuration hash.

## 3.5 Design contradictions resolved with TRIZ

We recorded five contradictions and resolved each with inventive principles from the TRIZ contradiction matrix (docs/TRIZ.md in the repository).

- *Recall vs analyst workload.* Typed findings (*colour change*) and a repair loop (*discarding and recovering*) send fixable faults back to the agent, so humans see only residual and ambiguous ones.
- *Verifiable structure vs agent flexibility.* The contract is a minimal claim graph (*taking out*), and agents that cannot emit it go through an extractor adapter.
- *Rigour vs latency.* A tiered cascade (*local quality*, *intermediary*): deterministic tier-1 checks always, counterfactual tier-2 checks only when a gate fires.
- *Ground-truth control vs realism.* Separate world generation from fault injection (*separation at system level*) and then, in time, move from seeded to natural faults.
- *One core vs domain precision.* Segmentation into a Nyaya-only core and per-domain YAML packs.

We report TRIZ as a design record, not as a validated method; we did not test an alternative design.

## 3.6 Platform shape

Agents implement `decide(case)` and `revise(case, argument, findings)`. Adapters convert an agent's native output to the argument contract: `native` (already structured), `narrative` (tagged prose), `claude-extractor` (an LLM extracts the claim graph), or any dotted-path class. A shared feature store holds one versioned catalogue of feature definitions (for example name similarity, jurisdiction risk, device novelty); a pack that cites an unknown feature fails to load, and the platform reports which features are shared across domains. The core imports nothing from outer layers, and a test enforces that. The test suite has 93 tests and passes.

# 4. Seeded-fault benchmark

## 4.1 Construction

World generators draw cases from configured scenario mixes (for example, screening: exact identifier match, name and date-of-birth match, alias match, DOB non-match, weak name match, identifier mismatch; AML: structuring, pass-through, fan-in, profile consistent, source of funds documented; fraud: account takeover, impossible travel, known genuine, confirmed genuine). A generic gold builder derives the correct argument by evaluating the pack's rules on the record. Twenty-two *fault operators* mutate a gold pair into a faulty pair labelled with class, subtype and difficulty (obvious or subtle), each with a matched clean control from the same world. *Decoys* are clean items with surface noise (irrelevant extra evidence, extra non-decisive indicators, reordered reasons) to measure false alarms. The dataset has 10,800 faulty items (1,200 per class, 400 per class and domain), 10,800 matched controls and 1,200 decoys. Operators are checked by tests that do not call the verifier, because an early run showed two operators seeding non-faults (for example, an injected contradicting hit that correctly lost sublation).

## 4.2 Results

| Quantity | Result |
|---|---|
| Recall, each of 9 classes (n=1,200) | 100.0% (Wilson 95%: 99.7% to 100.0%) |
| Recall, each of 27 domain-class cells (n=400) | 100.0% (99.1% to 100.0%) |
| False alarms, matched controls (n=10,800) | 0.0% (0.0% to 0.0%) |
| False alarms, decoys (n=1,200) | 0.0% (0.0% to 0.3%) |
| Escalation inflation on clean items (n=12,000) | 0.0% |
| Shadow rules engine (outcome recheck only), all faults | 25.1% (24.3% to 25.9%), 0.8% false alarms |
| Format-only checker (all five members present) | 0.0% |

The outcome-recheck baseline catches 100% of *viruddha* and *satpratipaksha* (both change the outcome or conflict visibly) and 25.7% of *badhita*, but 0% of the other six classes. The verifier beats it on every class (exact McNemar test, 8,092 discordant pairs in one direction and none in the other). Exact attribution (only the injected class raised) is 94.4% to 100%; the lowest is *savyabhichara* (94.4%) and *badhita* (97.3%), where a fault legitimately triggers a second class.

## 4.3 Why this is a ceiling, not a result

The operators and detectors were written by the same author against the same specification. A detector fires on the pattern the operator creates. The ablation (removing a detector drops recall on exactly its own class to 0% and no other) is perfectly diagonal, which establishes that each detector is *necessary* for its class and that the classes are separable, but also shows nothing the detectors do not already know about. We therefore treat 100% as the upper bound on what the implementation can do on in-distribution faults, and as a regression test, and base every claim about recall on Section 5.

# 5. Live-agent evaluation

All live runs go through the platform (native adapter, repair loop with at most two rounds) on freshly generated worlds. Raw data is in `results/live/`. The reports are `results/live-claude-v1-report.md`, `v2` and `v3`. Costs were about 29 USD in total at assumed list prices.

## 5.1 Natural faults from a strong copilot

Opus 5.5 (medium effort) decided 150 fresh worlds (50 per domain): 150 of 150 accepted at first pass, no fault findings, decision equal to the gold decision in all 150. A further 89 hardened worlds (a second model added later corrections, lower-precedence disagreeing sources, expired records, near-threshold values and uneven searches) gave 0 errors and 0 flags. So a strong copilot with the policy in context makes essentially no natural faults on these worlds (0 of 239). This is informative about false alarms (none on 239 real arguments) and uninformative about recall.

## 5.2 Natural faults from a weaker copilot

Haiku 5.5 (low effort) produced 2 faulty arguments in 150 ordinary cases (1.3%): one unestablished reason, repaired in one round, and one rule contradicting its thesis (rejected). On 150 hardened worlds, first-pass non-accept verdicts rose to 15 of 150 (10%). Against an independent oracle (Section 5.4), 10 natural faults fell in the oracle's classes (5 *badhita*, 5 *anupalabdhi*) and **all 10 were flagged**. Five further flagged cases, in the classes the oracle does not cover, (*viruddha*, *svarupa-asiddha*, *savyabhichara*) were not confirmed by an oracle, so we do not count them as true positives or as false alarms. No wrong decision was accepted: of three wrong AML decisions, two ended as escalations and one as a rejection. Of seven cases routed to repair, six ended accepted.

## 5.3 Faults authored by Claude, off the operators

Sonnet 5.5 was given the policy, a case, the gold argument and one fallacy class, and asked to write a realistic argument committing exactly that fault. It never saw the operators or detectors. Of 138 valid outputs, 122 were flagged as intended. For the five argument-level classes the result was 90 of 90, and anupalabdhi was 17 of 18. Of the 16 not flagged as intended, 8 were flagged under a different genuine class and 8 were accepted; reading each, we found no accepted argument that was a real fault. Five were identical to the gold argument because Claude cannot edit the case record. The conclusion is limited: the label is what Claude was asked to do, not independent ground truth, and *badhita*, *satpratipaksha* and *kalatita* cannot be committed by rewriting the argument alone.

## 5.4 Case-record faults with an independent oracle

To test the three classes that live in the case record, plus absence, we let Claude edit evidence and search records so the unchanged gold argument becomes faulty (or stays valid, in benign controls). A fault counts only if an **oracle** confirms it from world semantics, without calling a detector.

The oracle (`evaluation/oracle.py`) re-implements record resolution, rule satisfaction and search adequacy from the specification text, and imports nothing from the verifier's fact, rule or detector modules (a test enforces this). It agrees with the verifier's resolved record on 120 worlds per domain and every operator's mutants, calls all 300 gold arguments clean, and confirms all 3,041 seeded case-record labels. We report one flaw openly: its first draft agreed with only 231 of 907 *badhita* and 900 of 1,057 *kalatita* labels, because it had omitted two specification clauses; we completed it from the specification. It is therefore corrected against the spec but not blind to the operators, and it has the same author as the verifier. Independence is in code, not in authorship.

Results (Haiku 5.5 as editor, about 150 oracle-confirmed instances per class):

| Class | Oracle-confirmed | Flagged | Recall | Wilson 95% lower bound |
|---|---|---|---|---|
| *badhita* | 159 | 159 | 100% | 97.6% |
| *kalatita* | 150 | 150 | 100% | 97.5% |
| *anupalabdhi* | 150 | 150 | 100% | 97.5% |
| *satpratipaksha* | 148 | 148 | 100% | 97.5% |

There were no false alarms among 176 oracle-clean items (150 benign controls and 26 others), and no flagged class beyond the oracle's. A first round with Sonnet as editor and an earlier, less independent oracle (122 confirmed instances, 25 to 37 per class) also showed no miss. A caveat applies to *satpratipaksha*: 189 requests were impossible because the world had no way to satisfy a rival rule from evidence edits, so confirmed instances come from a subset of worlds where a rival rule is satisfiable. This is a coverage limit of the generator, not a detection result.

## 5.5 A defect found and fixed

An absence claim for something the pack has no adequacy standard for was only a warning, so an unsupported absence claim passed. We made it a fault (*anupalabdhi*, subtype no adequacy standard), writing the test first, and reran the full synthetic benchmark: recall stayed 100% in every cell and false alarms stayed at 0%. We report this because it is the one place where the live study found a design flaw that the synthetic benchmark could not (the synthetic worlds always had standards).

# 6. What is and is not established

**Established.**

- Each of nine detectors is necessary for its class and the classes are separable (Section 4.2).
- Argument-level verification catches faults that an outcome-only shadow engine misses: 74.9 percentage points more on the seeded set, and 0% vs 100% on six of nine classes.
- On the experiments we could run, the verifier produced no miss and no false alarm: 0 of 607 oracle-confirmed case-record faults missed, 0 of 10 natural weak-agent faults (in oracle classes) missed, 0 of 90 argument-level Claude-authored faults missed, and 0 false alarms in 150 real strong-agent arguments, 176 oracle-clean edited items and 12,000 seeded clean items.
- No wrong decision from a live agent was accepted.

**Not established.**

- **98% recall per class is not certified.** Zero misses in n instances gives a Wilson 95% lower bound of n/(n+3.84). At n=150 this is 97.5%, below 98%; about 190 instances per class with zero misses are needed. Even that bound is conditional on the instance distribution.
- **Five of nine classes have no independent oracle** (*ashraya-asiddha*, *svarupa-asiddha*, *vyapyatva-asiddha*, *viruddha*, *savyabhichara*). For them the evidence is the seeded set and the Claude-authored set.
- **The oracle is not authorship-independent**, so a shared misreading of the specification would be invisible. Human review of a sample of labels would address this.
- **Natural-fault evidence is tiny.** Ten oracle-confirmed natural faults and a handful of others; no rate can be estimated, and the strong agent produces almost none. The claim "natural faults are caught" rests on n=10 plus 2.
- **The policies are synthetic and small** (23 rules across three packs). Real policies are longer, ambiguous, and internally inconsistent. Detection depends on the case record and rules being correct and complete; the verifier does not check whether the record is true.
- **The editors, authors and agents are all Claude models.** A shared blind spot between them is possible and not excluded.
- **No human evaluation and no real institutional data.**

We read the 100% results as *no miss found*, and the right next question as: what is the cheapest way to find the first real miss? That is a pivot signal, not an end point.

# 7. Limitations, risks and future work

*Construct validity.* The argument contract is demanding. A real agent produced valid arguments in this study because the policy and the contract were in its prompt and the worlds were synthetic. Whether agents embedded in real workflows can emit and maintain such arguments, and whether analysts accept them, is untested.

*Policy encoding.* Encoding real policy as versioned rules is the main practical cost. A wrong or incomplete rule makes the verifier confidently enforce the wrong thing. This risk is shared with any rules engine, but a Nyaya trace may lend false authority.

*Adversarial agents.* We studied honest-but-fallible agents and Claude-authored faults, not an agent trying to evade the verifier by satisfying the checks while misleading a reader. Soundness against adaptive agents is untested.

*Narrative vs claim graph.* The narrative text is not verified. An agent can emit a sound claim graph and a misleading narrative. The extractor adapter, which would check narrative against the graph, is evaluated only as a stub.

*Missing baselines.* We compare to a format checker and an outcome-recheck engine only. An LLM-judge baseline and a solver-based verifier are not run.

*Future work, in order of value per cost.* (1) Scale per-class instances to about 190 or more and extend the oracle to the remaining five classes, with a human-reviewed label sample. (2) Build a world generator that produces rival-rule worlds for *satpratipaksha*. (3) Run weaker agents and longer, conflicting policies to raise the natural-fault count; measure seeded-to-natural transfer per class. (4) Add the LLM-judge baseline. (5) Run a pilot on a de-identified real policy with analyst review of findings. (6) Test adaptive adversaries.

# 8. Conclusion

A deterministic verifier over a five-member argument can check what outcome-only controls cannot: whether the stated reason is in the file, in force, not overridden, and not undercut. On our seeded benchmark it reaches 100% recall, and on live Claude agents and Claude-edited case records we found no miss and no false alarm. We have been careful to separate this from the claim that matters, 98% recall per class on real faults, which our data neither contradicts nor certifies. The cheapest path to certify or refute it is more independently labelled instances in each class and a first test on real policy.

# Reproducibility

Code, configuration, seeds and raw runs are in the `nyaya-verify` repository (github.com/SharathSPhD/nyaya-verify). `nyaya generate` and `nyaya evaluate` reproduce the seeded benchmark deterministically (dataset hash `bf4570849b17b924`, seed 20261218). Live runs need an Anthropic API key in the environment and are not byte-reproducible, though raw outputs are stored. Key paths: `docs/SPEC.md` (requirements), `docs/TRIZ.md`, `results/synthetic-v1-report.md`, `results/live-claude-v{1,2,3}-report.md`, `src/nyaya_verify/evaluation/oracle.py`.

# References

1. S. Sathish. *Pramana: Fine-Tuning Large Language Models for Epistemic Reasoning through Navya-Nyaya.* arXiv:2604.04937.
2. Gautama. *Nyaya Sutra* (classical source for the five-member argument and the fallacy classes); and Gangesa, *Tattvacintamani* (foundational text of Navya-Nyaya). Citation of specific editions to be added.
3. E. B. Wilson. Probable inference, the law of succession, and statistical inference. *J. Amer. Statist. Assoc.* 22 (1927), 209 to 212.
4. Q. McNemar. Note on the sampling error of the difference between correlated proportions. *Psychometrika* 12 (1947), 153 to 157.
5. G. Altshuller. *The Innovation Algorithm: TRIZ, systematic innovation and technical creativity* (1999), and the 40 inventive principles and contradiction matrix.
6. Related work on neurosymbolic reasoning checking, program-aided language models and LLM-as-judge evaluation to be added after a systematic search (not done for this draft).

*Status note for reviewers: this draft is written from the repository and its reports; numbers were copied from the reports and the test suite was re-run (93 passed). The related-work section needs a proper literature search, and the Pramana probe figures should be checked against the original paper.*
