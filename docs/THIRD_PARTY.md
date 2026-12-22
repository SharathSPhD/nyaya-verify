# Third-party register (public core)

Not legal advice. Licences were read from package metadata on 2026-12-20, not from the licence texts, except where marked. CI (`scripts/governance_check.py licences`) fails if a GPL, AGPL, SSPL, BUSL or non-commercial licence enters the installed tree.

| Package | Where | Licence |
|---|---|---|
| pydantic, pyyaml | required | MIT |
| anthropic | extra `llm` | Apache-2.0 |
| cryptography | extra `audit` | Apache-2.0 OR BSD-3-Clause |
| pyjwt[crypto] | extra `approvals` | MIT |
| Caddy | container image pulled by `docker compose` | Apache-2.0 |
| langgraph, openai-agents, claude-agent-sdk | extra `agents` | MIT |
| numpy, scikit-learn, mapie | extra `fusion` | BSD-3-Clause |
| z3-solver | extra `fusion` | MIT |
| mcp, autogen-agentchat / autogen-ext, hermes-agent | CI integration environments | MIT |
| crewai, crewai-tools | CI integration environment | MIT per its repository (PyPI metadata is empty; verify before bundling) |
| pytest, ruff, build, hatchling | development | MIT |

The wheel has two required dependencies, both MIT. Integration frameworks are optional and not bundled.

## External services
The Claude API (Anthropic commercial terms and usage policy) is used only in optional adapters. Send no real customer data to an external API without the deployer's own data-processing terms. Check the provider's terms before reusing model output to train another model.

## Data and models
The repository ships no datasets, model weights or trained artefacts. Example cases are synthetic. Any dataset or model a deployer connects through the plugin entry points is licensed by its own terms; record it in the deployer's register.

## Algorithms
The verifier is original code built on Navya-Nyaya logic, typed arguments, validity-windowed policy rules and a hash-chained audit log. No patent freedom-to-operate search has been done; none can be inferred from this document. Counsel should review before any commercial sale.
