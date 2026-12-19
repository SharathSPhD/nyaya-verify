# AnTT proof-checking arm vs Nyaya

Branch `claude/project-thread-900ggz`. antt = `anthropics/rattle/antt` (build `nightly-2026-08-15`, x86-64, 6 min on 4 cores). No paid API; no model calls except the 40-item pilot (B).

## What antt is
A proof assistant for cubical type theory, written in Rust, with its own Agda-like language. It is built around Lean, not on it: the standard library follows Lean's core, large parts of Mathlib are ported or translated, tactic names follow Lean's, and its slower second kernel is translated to Lean (Charon, Aeneas) where a consistency theorem is proved (unpublished). Programs in antt import nothing from Lean.

## Design (A)
`src/nyaya_verify/formal/antt/Nyaya.antt` is a fixed checker written in antt: record resolution (pramana, recency, id tie-break), rule satisfaction, priority conflicts, search adequacy, avacchedaka limiters, typed rebuttal grounds, paksata. One audit function per fault family. A compiler (`encode.py`, `emit.py`) only serialises a case and an argument into data and emits one theorem per audit: `thm_<class> : c_<class> C A ≡ true`, proved by `refl`. The kernel accepts a theorem exactly when it evaluates to true, so a refused theorem is a refuted claim. It plugs into the platform as a `ProofArm` (`nyaya_verify.formal.proof:AnttProofArm`): a pass returns a certificate (digest of the checked statement, kernel build id, theorems accepted), a refusal rejects, an antt error returns no verdict and escalates. Config in `configs/formal.yaml` (`ANTT_BIN`, `ANTT_LIB`). Tests: `tests/test_formal_arm.py` (14; the 9 that need the kernel skip when antt is not configured, so CI is unaffected).

## Results
Same generated items for every arm. Held-out: 520 templates, frozen before the arm was written; 25,105 faults, 28,225 clean items and decoys.

| Class | Nyaya | rule-trace | antt arm | antt names the class |
| --- | --- | --- | --- | --- |
| ashraya_asiddha | 100% | 100% | 100% | 100% |
| svarupa_asiddha | 100% | 93.4% | 100% | 100% |
| vyapyatva_asiddha | 100% | 100% | 100% | 100% |
| kalatita | 100% | 100% | 100% | 100% |
| badhita | 100% | 100% | 100% | 57.9% |
| viruddha | 100% | 100% | 100% | 100% |
| savyabhichara | 100% | 100% | 100% | 100% |
| satpratipaksha | 100% | 100% | 100% | 82.6% |
| anupalabdhi | 100% | 75.2% | 100% | 100% |
| paksabhasa | 100% | 0% | 100% | 100% |
| False alarms | 0 / 28,225 | 0 | 0 | |

Nyaya vs antt: 0 discordant faults. Cost: 16 ms per item (4 threads, cold cache, 820 s for 53,330 items). Raw: `results/formal/test.json`, `results/formal/dev.json`.

**Honest reading.**
1. This is a tie on detection, not a win. The antt checker encodes the same fault families as Nyaya, so agreement is expected; what antt adds is a kernel-checked certificate and a checker whose semantics are a small readable program, not a gain in recall. The rule-trace gaps it closes (scope limiters, typed rebuttal grounds, unsearched negatives, needless escalation) exist because those audits were encoded, not because proofs are stronger.
2. It was tuned on dev. The first dev run missed 22 faults (`scope_shift`, `false_rebuttal_ground`); I encoded those audits and re-ran. The held-out test was run once, after.
3. Class attribution is weaker than Nyaya's. Audits are not isolated (a stronger rival also trips the svarupa or satpratipaksha theorem), so naming the class is right 58% of the time for badhita. Detection is unaffected.

### Rule audit against history (upadhi)
Same studies as the pivot round, 40 held-out templates, strict reading of a rule as a universal statement (one counterexample refutes it):

| history, noise | Nyaya upadhi R / FA | antt strict R / FA |
| --- | --- | --- |
| 10 cases, 0% | 0.96 / 0.07 | 1.00 / 0.66 |
| 10 cases, 10% | 0.84 / 0.15 | 1.00 / 0.86 |
| 20 cases, 0% | 0.97 / 0.01 | 1.00 / 0.66 |
| 20 cases, 10% | 0.91 / 0.08 | 1.00 / 0.95 |

A proof checker cannot be tolerant of label noise, and it condemns the rule, not the case, so it flags every use of a rule that has any counterexample. Nyaya's hidden-condition test localises the failure to cases where the condition fails. This is where the arms differ, and Nyaya wins.

### Pilot (B): can Claude write the statement?
Claude (Sonnet 5.5) wrote the data terms for 40 items (24 faults, 16 clean, 4 templates); the checker and theorems stayed fixed. 29 of 40 type-checked; all 29 gave exactly the deterministic encoder's verdict, 0 false alarms on 12 clean. The other 11 were refused by the kernel (a parenthesis slip and constructor misuse), so they fail closed with no verdict. Caveats: n = 40, one run; `claude -p` was not signed in (this container and the Spark's OAuth had expired), so four subagents of this session did the writing, each given only a prompt file. Raw: `results/formal/pilot_raw.json`, `pilot_scored.json`.

## Not done
- The Spark (aarch64) was not used: antt is tested on x86-64 only, and it is not signed in for `claude -p`. Heavy runs here took 14 minutes.
- antt-core, the second kernel recheck, was not run.
- Nyaya's own latency per item was not measured side by side.

## Reproduce
```
cd antt && cargo build --release -p antt
export ANTT_BIN=$PWD/target/release/antt ANTT_LIB=$PWD/lib
python experiments/formal_arm.py --templates templates/test --limit 520 --out results/formal/test.json
python experiments/formal_upadhi.py --templates templates/test --limit 40 --out results/formal/upadhi.json
python experiments/formal_pilot.py score
```
