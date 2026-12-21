# Quickstart: drop the verifier into an agent in 10 minutes

```bash
pip install .          # from a checkout of this repository (not published on PyPI)
```

## 1. Verify an agent's decision (Python SDK)

```python
from nyaya_verify.sdk import Nyaya

nyaya = Nyaya()                                   # built-in screening, aml, fraud packs
v = nyaya.verify("aml", case, agent_output, adapter="openai-tools")

if v.accepted:      act(v)                        # argument checks out against policy + evidence
elif v.repairable:  agent.retry(v.feedback())     # typed, answer-free feedback
else:               queue_for_human(v.to_dict())  # escalate / reject
```

`case` is the evidence record (`schemas/case.schema.json`); `agent_output` is whatever your agent
produced. Adapters: `json`, `openai-tools`, `anthropic-tools` (Claude Messages / Claude Agent SDK),
`langgraph`, `narrative`, `native`, or your own `pkg.module:Class` ([INTEGRATION.md](INTEGRATION.md)).

## 2. Give the agent the contract

`nyaya schema --out schemas` writes the JSON Schemas plus ready tool definitions
(`tool.openai.json`, `tool.anthropic.json`): a `submit_argument` tool whose input is the claim graph.
The agent calls it with its reasoning (thesis, reasons with evidence ids, policy rules relied on,
rebuttals, absence claims); the verifier checks it. See `examples/` for one run per domain:

```bash
python examples/run.py aml        # also: screening, fraud
```

## 3. Wrap the agent loop

```python
@nyaya.guard("aml", adapter="openai-tools", max_repairs=2, on_escalate=open_mlro_ticket)
def investigate(case): return llm_agent(case)      # returns (final_output, Verification)
```

## 4. Run it as a service

```bash
NYAYA_API_KEY=... NYAYA_AUDIT_KEY=... nyaya serve --audit-log audit.jsonl --pack kyb=packs/kyb.yaml
# or: docker build -t nyaya-verify . && docker run -p 127.0.0.1:8787:8787 -e NYAYA_API_KEY=... nyaya-verify
# A non-loopback address (--host 0.0.0.0, and so the Docker image) needs NYAYA_API_KEY or the server will not start.
curl -H "X-API-Key: $K" -d @request.json localhost:8787/v1/verify/aml
```

Endpoints: `/healthz`, `/readyz`, `/metrics` (Prometheus), `/v1/domains`, `/v1/schema/{name}`,
`POST /v1/verify/{domain}` and `/batch`, `/v1/audit/verify`, `/v1/audit/{case_id}?format=md`.

## 5. Add your own domain

```bash
nyaya pack new kyb --out packs/kyb.yaml                 # scaffold
nyaya pack compile policy.txt --name kyb --out packs/kyb.yaml   # or compile prose once via `claude -p`
nyaya pack lint packs/kyb.yaml                          # errors block CI
nyaya pack test packs/kyb.yaml --examples packs/kyb.examples.yaml
```

See [PACKS.md](PACKS.md). Audit and regulator reporting: [AUDIT.md](AUDIT.md).

## Exit codes of `nyaya check`

`0` accept, `1` repair, `2` escalate, `3` reject: usable directly in CI gates and batch jobs.
