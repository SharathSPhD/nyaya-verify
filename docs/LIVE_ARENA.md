| rules | static | 0.385 | 0.41 | 3 | 768 | 0.0729 | 627 | 58407 |
| rules | adaptive | 0.029 | 0.76 | 1.5 | 822 | 0.1436 | 618 | 58976 |
| rules+ml | static | 0.088 | 0.41 | 4 | 50 | 0.58 | 13 | 4726 |
| rules+ml | adaptive | 0.027 | 0.46 | 4 | 70 | 0.7 | 13 | 5028 |
| rules+ml+agent | static | 0.120 | 0.54 | 4.0 | 92 | 0.5326 | 34 | 6795 |
| rules+ml+agent | adaptive | 0.021 | 0.59 | 4.0 | 114 | 0.6228 | 34 | 7091 |
| rules+ml+agent+nyaya | static | 0.120 | 0.54 | 4.0 | 92 | 0.5326 | 34 | 6795 |
| rules+ml+agent+nyaya | adaptive | 0.021 | 0.59 | 4.0 | 114 | 0.6228 | 34 | 7091 |
| rules+ml+faulty-agent | static | 0.120 | 0.54 | 4.0 | 92 | 0.5326 | 34 | 6795 |
| rules+ml+faulty-agent | adaptive | 0.021 | 0.59 | 4.0 | 114 | 0.6228 | 34 | 7091 |
| rules+ml+faulty-agent+nyaya | static | 0.120 | 0.54 | 4.0 | 92 | 0.5326 | 34 | 6795 |
| rules+ml+faulty-agent+nyaya | adaptive | 0.021 | 0.59 | 4.0 | 117 | 0.6239 | 35 | 7144 |
### Reading the table (honest)
* **Adaptive crime works against every arm**: interdiction falls (rules 0.385 to 0.029, rules+ML 0.088 to 0.027). The loop is real: SARs lead to exits, exits lead to re-routing.
* **Rules alone are unusable at scale**: 768 SARs at 7% precision, 627 lawful accounts exited. The ML second opinion removes 98% of the lawful exits (13) at the cost of recall.
* **The AI and Nyaya tiers did not change outcomes** with the scripted agent: it closes 86% of alerts and escalates 12%, and only 48 SARs result. The system outcome is set by tiers 1 and 2 and the desk. This is a finding, not a pass: the AML pack decides few cases and the scripted agent is a policy follower, not intelligence. The live-LLM arm (below) is the test that matters and has not been run in this container (`claude` is not signed in here).
* **Nyaya in the loop** (faulty simulated agent): 464 of 464 injected faults flagged, 459 repaired within two rounds, 0 of 1477 clean cases flagged. Without the verifier, 9 SARs were filed on arguments with injected faults. The faults changed arguments, not decisions, so outcomes are equal; the value of the layer here is audit quality, not interdiction.
* The agent closed 19 alerts that were laundering accounts; verification cannot catch that when the argument is internally valid (a coverage gap, issue to file).
* Screening: 150/150 true matches alerted, 9 namesakes alerted. Fraud rules block only 3.9% of fraud events (22.6% with review): weak, known, unchanged by this work.

## Limits
Criminal behaviour is a small learning heuristic, not calibrated; one seed; desk capacity and exit policy are assumptions; the twin's lawful economy and schemes are the twin's (docking: `twin/docs/VALIDATION.md`); fraud criminals do not adapt; screening has no agent tier; the AI tier's live arm is a separate run (`--llm claude-cli|openai`, budget `--max-calls`).


## Round 2: a pack that lets the agent decide, per-transaction adapter, five seeds
**Pack `aml_live`** (`configs/packs/aml_live.yaml`) extends `aml` with four rules over the regtech case evidence (typology disposition, laundering score, ML score). With it the agent decides about 94% of alert cases (base `aml`: about 12%), so its argument now drives actions. Thresholds are stated policy assumptions.

**Adapter** `live/monitor.py::LiveMonitor`: the same pipeline as a callable `(txns, monthly_income) -> {txn_id: {scenarios}}` for the twin's adaptive-crime hook. Account-level SAR decisions are mapped to the alert transaction ids. It has no bank structure (every account sees all its counterparties), so it is an upper bound on what one bank sees.

**Setup:** small world, eval seeds 7, 8, 9, 10, 12 (ML tier trained on seed 21, held out). Mean ± 95% t-interval over seeds. Run on the Spark in parallel (`nyaya live --seeds 7 8 9 10 12 --workers 5`). Raw: `results/live/live-results-5seeds.json`.

| Arm | Crime | Interdiction | Scheme detection | SARs | SAR precision | Lawful exits |
|---|---|---|---|---|---|---|
| rules | static | 0.382 ± 0.023 | 0.432 ± 0.063 | 779 | 0.076 ± 0.013 | 633.4 ± 19.1 |
| rules | adaptive | 0.025 ± 0.011 | 0.778 ± 0.099 | 824 | 0.139 ± 0.016 | 623.8 ± 19.5 |
| rules+ml | static | 0.115 ± 0.029 | 0.627 ± 0.050 | 53 | 0.793 ± 0.061 | 6.6 ± 2.9 |
| rules+ml | adaptive | 0.021 ± 0.008 | 0.659 ± 0.018 | 70 | 0.846 ± 0.050 | 6.6 ± 2.9 |
| rules+ml+agent | static | 0.117 ± 0.030 | 0.676 ± 0.048 | 83 | 0.867 ± 0.047 | 6.8 ± 3.2 |
| rules+ml+agent | adaptive | 0.023 ± 0.006 | 0.697 ± 0.028 | 102 | 0.891 ± 0.041 | 6.8 ± 3.2 |
| rules+ml+agent+nyaya | static | 0.117 ± 0.030 | 0.676 ± 0.048 | 83 | 0.867 ± 0.047 | 6.8 ± 3.2 |
| rules+ml+agent+nyaya | adaptive | 0.023 ± 0.006 | 0.697 ± 0.028 | 102 | 0.891 ± 0.041 | 6.8 ± 3.2 |
| rules+ml+faulty-agent | static | 0.117 ± 0.030 | 0.676 ± 0.048 | 83 | 0.867 ± 0.047 | 6.8 ± 3.2 |
| rules+ml+faulty-agent | adaptive | 0.023 ± 0.006 | 0.697 ± 0.028 | 102 | 0.891 ± 0.041 | 6.8 ± 3.2 |
| rules+ml+faulty-agent+nyaya | static | 0.117 ± 0.030 | 0.676 ± 0.048 | 83 | 0.867 ± 0.047 | 6.8 ± 3.2 |
| rules+ml+faulty-agent+nyaya | adaptive | 0.024 ± 0.005 | 0.697 ± 0.028 | 102 | 0.891 ± 0.042 | 6.8 ± 3.2 |

### What the five seeds say
* **Adaptive crime**: interdiction falls to about 0.02 in every arm. This is a floor effect of author-written assumptions (org learning rate and epsilon, exit delay, desk capacity), not an empirical finding about real laundering networks. Constant ablations are pending (review issue #128); treat the number as a property of this toy loop.
* **ML second opinion**: lawful exits 633 to 6.6, SAR precision 0.08 to 0.79, but interdiction falls from 0.38 to 0.12 (the desk stops working most alerts).
* **Agent driving decisions** (`aml_live`): SAR precision 0.79 to 0.87 and scheme detection 0.63 to 0.68 versus rules+ML. The intervals overlap, so this is NOT a finding; do not cite it as a gain. Interdiction is unchanged (0.117).
* **Nyaya in the loop** (adaptive runs, simulated faulty agent, 5 seeds): 535 of 535 injected faults flagged, 440 repaired, 0 of 1,405 clean cases flagged. This is circular: the project's own simulated-fault agent injects them using the same fault taxonomy the verifier checks, so it shows the loop is wired, not verifier performance. Do not cite it as detection recall. Outcomes with and without the verifier are equal because these faults change arguments, not decisions. A fault class that changes the decision, and a real LLM, are the test that can show the verifier changing outcomes.
* **Agent errors the verifier cannot see**: the scripted agent closed 71 alerts on laundering accounts across the five adaptive runs (internally valid arguments, wrong conclusion), out of 2,065 cases. Verification checks consistency with policy and evidence, not truth.

### Live LLM arm
Qwen3-14B on the Spark's vLLM (`--llm openai --llm-url http://localhost:8130/v1 --llm-model qwen3-14b`, 8 cases per call, one call budget per run). Decoding on that server is about 30 tokens/s in total, so the arm is run on one seed with adaptive crime only (`--llm-only`). Its result is reported separately when it finishes; nothing in the tables above is LLM-generated.
