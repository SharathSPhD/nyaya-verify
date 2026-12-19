# Layer reports

Detailed, source-linked status reports organised by the five layers of the process map (`docs/PROCESS_MAP.md`), in data-flow order, using the same names as the paper section "Layers below the verifier". Each layer is judged on its own labels and measures; **layers are not set against each other** (for example graph rules versus LightGBM, or rules versus Nyaya). The competing verification arms (Nyaya, the antt proof arm, the LLM judge, the rule-trace baseline) appear only in layer 5 and are compared only with each other. Every number names its result file; circular or generator-internal results are labelled. Updated with the paper (`paper/main.tex`) and the explainer at each milestone.

1. [Data](01-layer-data.md): finsynth, fintwin, templates, external reference datasets, governance
2. [Software and rules](02-layer-software-rules.md): fuzzy matching, rule scenarios, graph-pattern rules
3. [ML](03-layer-ml.md): GBT and LightGBM tiers, time-split protocol
4. [Agents](04-layer-llm-agents.md): framework integrations, live-model runs, agent decision quality
5. [AI verification layer](05-layer-verification.md): Nyaya, antt, LLM judge, rule-trace; taxonomy-blind test
- [Platform](06-platform.md): cross-cutting product (API, MCP, plugins, audit, performance)
- [Open issues and roadmap by layer](07-open-issues-by-layer.md)
