# Quickstart: drop the verifier into an agent in 10 minutes

```bash
pip install .          # from a checkout of this repository (not published on PyPI)
```

Check the install in one command: it verifies a right and a wrong decision in screening, AML and fraud, writes the
audit log and the request files used below. Synthetic data, no model calls, no API key.

```bash
nyaya demo --out nyaya-demo
```

Connecting your own data and model end to end is [INTEGRATE.md](INTEGRATE.md). The pieces:

## 1. Verify an agent's decision (Python SDK)

```python
from nyaya_verify.sdk import Nyaya

nyaya = Nyaya()                                   # built-in screening, aml, fraud packs
v = nyaya.verify("aml", case, agent_output, adapter="openai-tools")

if v.accepted:      act(v)                        # argument checks out against policy + evidence
elif v.repairable:  agent.retry(v.feedback())     # typed, answer-free feedback
else:               queue_for_human(v.to_dict())  # escalate / reject
```

`case` is the evidence record (`schemas/case.schema.json`; `nyaya case` builds one from your data); `agent_output`
is whatever your agent produced. Adapters: `json`, `openai-tools`, `anthropic-tools` (Claude Messages / Claude Agent SDK),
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
# the Docker image listens on the network, so it needs role tokens and TLS: docker compose up (docs/SERVER_ACCESS.md)
# One process verifies one request at a time; --workers 4 forks four (POSIX; metrics are per process).
# A non-loopback address (--host 0.0.0.0) needs role-based access and a TLS proxy, or the server will not start.
curl -H "X-API-Key: $K" -d @nyaya-demo/aml.request.json localhost:8787/v1/verify/aml
```

Endpoints: `/healthz`, `/readyz`, `/metrics` (Prometheus), `/v1/domains`, `/v1/schema/{name}`,
`POST /v1/verify/{domain}` and `/batch`, `/v1/audit/verify`, `/v1/audit/{case_id}?format=md`.

## 5. Approve a high-impact action

An accepted `file_sar`, `block_and_report` or `clear` is ready for a person, not permission to act
([HUMAN_APPROVAL.md](HUMAN_APPROVAL.md)). A typed name is not enough: the reviewer signs a token. To try it locally:

```bash
pip install '.[approvals]'
nyaya approver keygen reviewer.key                      # the reviewer keeps this file
echo '{"local": {"public_keys": [{"key": "reviewer.key.pub", "subject": "r.haddad", "roles": ["approver"]}]}}' > approvers.json
export NYAYA_APPROVERS=approvers.json NYAYA_GATE_SECRET=$(python -c 'import secrets;print(secrets.token_hex(32))')
```

```python
from nyaya_verify.audit import AuditLog
from nyaya_verify.gate import ActionGate

gate = ActionGate(audit_log=AuditLog("approvals.jsonl"))
ticket = gate.issue(v, case)                            # v: the accepted verification from step 1
open("ticket.txt", "w").write(ticket)
token = input("run: nyaya approver token reviewer.key --subject r.haddad --ticket ticket.txt\ntoken: ")
approval = gate.approve(ticket, reason="checked the ledger", token=token)
gate.authorize(ticket, case.id, "file_sar", approval=approval, case=case)   # case: as your records hold it now
```

In production, point `NYAYA_APPROVERS` at the bank's identity provider instead.

## 6. Add your own domain

```bash
nyaya pack new kyb --out packs/kyb.yaml                 # scaffold
nyaya pack compile policy.txt --name kyb --out packs/kyb.yaml   # or compile prose once via `claude -p`
nyaya pack lint packs/kyb.yaml                          # errors block CI
nyaya pack test packs/kyb.yaml --examples packs/kyb.examples.yaml
```

See [PACKS.md](PACKS.md). Audit and regulator reporting: [AUDIT.md](AUDIT.md).

## Exit codes of `nyaya check`

`0` accept, `1` repair, `2` escalate, `3` reject: usable directly in CI gates and batch jobs.
