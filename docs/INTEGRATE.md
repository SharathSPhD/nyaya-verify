# From your data to a verified decision

[QUICKSTART.md](QUICKSTART.md) shows the verifier running on ready-made cases. This page is for your own data: build a
case, tell your agent the rules, check what it says.

```
your record ──nyaya case──▶ case ──▶ your agent (+ nyaya contract) ──▶ argument ──▶ verify ──▶ act / repair / person
```

## 1. Write a record

A record is what you know: who the decision is about, what happened, and what you searched. The platform computes the
facts from it. Start from `examples/{screening,aml,fraud}/record.json`.

| Field | Meaning |
|---|---|
| `id`, `domain`, `decision_time` | your reference; `screening`, `aml` or `fraud`; ISO time of the decision |
| `entities` | `{id, kind, attributes}`. The one decided about, and for screening one `list_entry` per hit |
| `meta.subject`, `meta.predicate` | the entity id, and the question: `identity` (screening), `suspicion` (AML), `fraud` |
| `searches` | `{id, pratiyogin, subject, sources, variants_checked, window_from, window_to}`: what was looked for, where, over what period. Without it the agent may not say "nothing found" |
| `risk_tier` | `standard` or `high` |

Attributes each domain reads:

| Domain | Entity attributes |
|---|---|
| screening, customer | `name`, `dob`, `nationality`, `id_number`, `media_hits`, `other_list_hits` |
| screening, list entry | `name`, `dob`, `nationality`, `id_number`, `aliases` |
| AML, account | `opened`, `country`, `declared_monthly_income`, `transactions` (`ts`, `amount`, `type` = `cash_in`, `cash_out`, `wire_in` or `wire_out`, `counterparty`), `sof_documented`, `media_hits`, `prior_sars` |
| fraud, account | `opened`, `country`, `known_devices`, `known_payees`, `avg_payment`, `event` (`ts`, `device_id`, `payee`, `amount`, `geo` = [lat, lon], `customer_confirmed`, `three_ds_passed`), `last_login` (`ts`, `geo`), `last_password_reset`, `media_hits` |

```bash
nyaya case examples/aml/record.json --out case.json
```

Anything it cannot compute is printed as `left out: ...`. **Read those lines.** An empty list (`"media_hits": []`) says
you looked and found nothing; a missing or `null` field says nobody looked, and no fact is produced.

A screening record with several list entries gives one case per entry (`case-<entry>.json`). Each hit is decided on its
own: facts are about the customer, so two entries in one case mix their names and dates and neither can be decided.

## 2. Give your agent the rules

```bash
nyaya contract aml > contract.json      # decisions, every rule with its conditions, what "absent" requires
nyaya schema --out schemas              # tool.openai.json / tool.anthropic.json: the submit_argument tool
```

In Python: `from nyaya_verify.intake import build_cases, contract`, and `contract(nyaya.pack("aml"), case.decision_time)`.
Put the contract in the system prompt, the case in the user message, and offer the `submit_argument` tool.
`examples/connect_agent.py` is that prompt and the repair loop in full; use its instructions as your starting point.

Do not send your agent anything in the record that an analyst would not see (scenario labels, outcomes of earlier
checks, internal ids that encode the answer).

## 3. Connect a model and verify

Any server with the OpenAI chat-completions API and tool calling (vLLM, Ollama, LiteLLM, a hosted model):

```bash
python examples/connect_agent.py aml --url http://localhost:8000/v1 --model MODEL --record my_record.json --audit audit.jsonl
```

It exits 0 when the decision verified and 1 when it should go to a person. To verify output you produced elsewhere:

```bash
nyaya check --domain aml --case case.json --output agent_output.json --adapter openai-tools
```

or the SDK, REST or MCP routes in [QUICKSTART.md](QUICKSTART.md).

## What verified means

The decision is consistent with the rules and the evidence in the case, and the agent's reasons are complete and true to
that evidence. It does not mean the record is right: the facts are only as good as the data you put in. Some decisions
still need a person to approve them even when verified ([HUMAN_APPROVAL.md](HUMAN_APPROVAL.md)).
