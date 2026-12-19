# Integrating agent frameworks

All adapters turn the framework's native output into the same versioned `Argument`. The agent's side
is a single tool, `submit_argument` (schema from `nyaya schema`, or `adapters.frameworks.openai_tool()` /
`anthropic_tool()`).

| Stack | Adapter | Native shape |
|---|---|---|
| Plain JSON / any HTTP agent | `json` | JSON string, dict, or a ```json fenced block |
| OpenAI-style (Chat Completions, Responses, Azure, vLLM, LiteLLM) | `openai-tools` | `tool_calls[].function.arguments`, full response, or message list |
| Claude Messages API, Claude Agent SDK | `anthropic-tools` | content blocks `{type: tool_use, name: submit_argument, input}` |
| LangGraph | `langgraph` | state dict with `argument` (or last tool-call message) |
| Prose-only agents | `narrative`, `claude-extractor` | tagged lines / free text via an LLM extractor |
| Anything else | `pkg.module:Class` | implement `to_argument(output, case) -> Argument` |

## LangGraph

```python
from nyaya_verify.integrations.langgraph import verification_node, route_after_verification
g.add_node("verify", verification_node(nyaya, "aml"))        # no langgraph import needed in nyaya
g.add_conditional_edges("verify", route_after_verification,
    {"accept": "act", "repair": "agent", "escalate": "human", "reject": "human"})
```
The node writes `verdict`, `feedback` (feed it into the agent's next prompt), `verification`, and
counts `repairs`; after `max_repairs` a repairable fault is escalated.

## Claude Agent SDK / Messages API

```python
resp = client.messages.create(..., tools=[anthropic_tool()])
v = nyaya.verify("screening", case, resp.model_dump(), adapter="anthropic-tools")
```

## Routing and repair hooks

* `Nyaya(config={"routing": {"badhita": "reject"}})` changes what each fault class does.
* `nyaya.on_verification(fn)` is called after every verification (push to Kafka, a case queue, SIEM).
* `nyaya.run(domain, case, decide, revise)` / `@nyaya.guard` implement decide, verify, repair, escalate.

## Versioning

Documents carry `schema_version` (currently `1.0`). The platform accepts any `1.x`; a major bump is
the only breaking change. The reader is tolerant: unknown optional fields are ignored.

## Proof arms (proof-carrying decisions)

`Nyaya(config={"proof_arms": ["rule-trace", "pkg.mod:LeanArm"]})`. An arm implements
`check(case, argument, pack) -> ProofResult(valid, checker, version, certificate, detail)`
(`core/proof.py`). `valid=True` with a certificate passes and the certificate digest is written to the
audit record (and shown in the markdown report); `valid=None` (cannot decide) raises `unproven`
(default route: escalate); `valid=False` raises `proof_invalid` (default route: reject). Both routes
are overridable under `routing`. `Verification.proofs` returns the certificates. `rule-trace` is the
built-in reference arm; research arms (Nyaya derivation, antt Lean) plug in by name or dotted path.

Batched or async arms: give the arm `prefetch(list[(case, argument, pack)])` and use `Nyaya.verify_many(domain,
items)`: the arm is warmed once with the whole batch (one judge call or one solver job), then `check` reads its
cache. Arm instances live as long as the verifier, so they may hold state.
