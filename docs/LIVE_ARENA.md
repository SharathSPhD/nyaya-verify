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
