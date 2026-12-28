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
| screening, customer | `name`, `dob`, `nationality`, `id_number`, `id_type`, `media_hits`, `other_list_hits` |
| screening, list entry | `name`, `dob`, `nationality`, `id_number`, `id_type`, `aliases` |
| AML, account | `opened`, `country`, `declared_monthly_income`, `transactions` (`ts`, `amount`, `type` = `cash_in`, `cash_out`, `wire_in` or `wire_out`, `counterparty`), `sof_documented`, `media_hits`, `prior_sars` |
| fraud, account | `opened`, `country`, `known_devices`, `known_payees`, `avg_payment`, `event` (`ts`, `device_id`, `payee`, `amount`, `geo` = [lat, lon], `customer_confirmed`, `three_ds_passed`), `last_login` (`ts`, `geo`), `last_password_reset`, `media_hits` |

```bash
nyaya case examples/aml/record.json --out case.json
```

Anything it cannot compute is printed as `left out: ...`. **Read those lines.** An empty list (`"media_hits": []`) says
you looked and found nothing; a missing or `null` field says nobody looked, and no fact is produced.

A screening record with several list entries gives one case per entry (`case-<entry>.json`). Each hit is decided on its
own: facts are about the customer, so two entries in one case mix their names and dates and neither can be decided.

**Dates of birth.** Give each as `YYYY-MM-DD` (an ISO time may follow), or a list of them. A value that is not one real
calendar date after 1900 is treated as partial: it neither confirms nor clears. A date clears a hit only when no single
recording error explains the difference (1 January or 31 December placeholder, day and month swapped, one wrong
component). **Limit: a recorded date that is wrong in two or more parts still clears the hit.** If you cannot accept
that, use a copy of `screening` without the `SCR-DOB-NONMATCH` rule; it then clears nothing, and every case that is not a
match goes to a person.

### Optional context for AML

The account may also carry what the bank holds beyond the ledger. Each block states its `source` and `as_of`; a block
without them, or dated after the decision, is not used. Amounts are EUR.

| Attribute | Contents |
|---|---|
| `kyc_profile` | `customer_type`, `declared_activity`, `days_since_onboarding`, `expected_monthly_turnover_eur`, `expected_busiest_month_eur`, `kyc_review_date` |
| `relationships` | `records`: `{counterparty, relation}` |
| `counterparty_inflows` | `parties_covered`: the ids whose money in you looked up (your own customers); `records`: `{party, from_party, amount_eur, date}` |
| `adverse_media` | `records`: `{date, identity_match}` |

| Fact computed | Definition (money in = the account's `cash_in` and `wire_in` over 30 days) |
|---|---|
| `turnover_over_expected_ratio` | money in ÷ `expected_monthly_turnover_eur` |
| `month_over_expected_ratio` | money in ÷ `expected_busiest_month_eur` |
| `related_counterparty_share` | share of 30-day transaction value whose counterparty has any record in `relationships`, whatever its `relation` |
| `payer_concentration` | the largest payer's share of incoming wires |
| `shared_payer_share` | share of incoming wires from payers who also paid a covered party other than this account in the 45 days before (the entity `id` is the account's id) |
| `media_identity_matched` | whether any adverse-media hit was matched to this customer |

No block or no field means no fact, never "nothing found". The verifier recomputes these facts from the case's records
and refuses a stated value that differs, or that has no records behind it (also in cases you built by hand, under any pack). No rule of the default `aml` pack reads them, so they do not change its
decisions; they are there for your own rules and for review. Counterparty records are other people's data: they end up
in the case, so your retention rules apply to them too.

## 2. Give your agent the rules

```bash
nyaya contract aml > contract.json      # decisions, every rule with its conditions, what "absent" requires
nyaya schema --out schemas              # tool.openai.json / tool.anthropic.json: the submit_argument tool
```

In Python: `from nyaya_verify.intake import build_cases, contract`, and `contract(nyaya.pack("aml"), case.decision_time)`.
Put the contract in the system prompt, the case in the user message, and offer the `submit_argument` tool.
`examples/connect_agent.py` is that prompt and the repair loop in full; use its instructions as your starting point.

Name the currency, both in the case and in the prompt ("write amounts as EUR 1,250"). When a case shows bare numbers,
models often write them as dollars: in one test on a EUR ledger, a check of the report prose flagged 115 of 120 write-ups
made from bare amounts, and 23 of 120 made from amounts with the currency beside them. The prompt sentence on its
own was not tested.

If you send your agent summary figures, give money in and money out separately, never one total of both. In a test on 60
alerts from one synthetic EUR ledger, 34% of write-ups had a wrong money figure with a combined total and 8% with the two
apart, pooled over two local models. Test decisions again on your own model after changing what it sees: with the data split
the smaller model closed 10 of 60 cases it had reported with the total, and gained none.

Have your agent state what its decision rests on in `claims`, not only in the text: `facts` (`evidence_id`, `attr`, `value`),
`scores` (`evidence_id`, `value`, `side`) and `awaited` (`evidence_id`, `status`; the evidence must hold it as a fact named
`status`). Each is checked against the evidence, and a
false one, or resting on a request that has had no reply, is a fault. Anything said only in the text is not checked this way.

**Model scores.** Under a pack with a `models:` section (`payments`, `fraud`), a score the decision rests on needs a `score` block
on its evidence: model, version, the record it was made for (`case.meta["record_id"]`), the records it read, each value with its
line, and for the payment model the features held fixed. It must match the pack's approved use, and `case.meta["ledger"]` must
hold the history the checks read. A score without the block grounds nothing. These checks trust the evidence and `meta` to be
written by your own systems; your agent must not be able to write either. The fields and names are in
[SCORE_INPUT_SPEC.md](SCORE_INPUT_SPEC.md); a record that does not follow it is reported as "cannot check", not as wrong.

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

### When a record lacks a fact

A fact that is not on the record is never taken to be "no". If a rule is half met and the missing part matters (the rule
reads a model score, or stands against a release, allow, clear or close), the case is not accepted: the finding
`required_fact_missing` names what to add.

The result also lists `not_checked`: every rule that lacked a fact, with the facts not supplied. This does not change the
verdict. An `accept` with entries here was not a full check.

**Running without an ML model.** Say so in the setup (`VerifierConfig(ml_model_installed=False)`, or
`ml_model_installed: false` under `verifier` in the platform configuration). Score rules are then listed as not checked
with `why: "no model installed"`, and the verdict rests on the other rules. If a model is installed and a score is
missing, the case is "cannot verify". Nothing in a case record or an agent's answer can change this setting.


### Rules for your agent loop

A model told it is wrong will often give up an answer that was right. So:

- **An accepted answer is final.** Stop there. Do not send it back for changes, and act on exactly what was accepted
  (`v.argument`, or the gate ticket issued for it), never on a later reply.
- **Every revision is verified from scratch.** A reply that says it fixed something counts for nothing until it is
  accepted.
- **Send back only on `repair`, at most twice.** Out of tries, `reject`, `escalate`, an unreadable reply or no reply all
  go to a person. After `Nyaya.run`, anything whose last verdict is not `accept` is a person's case; `guard` calls
  `on_escalate` for it. Over REST or MCP the verifier keeps no count, so your loop must.
- **Feedback comes from the pack.** A wrong rule or a wrong fact in a pack or a record produces confident feedback that
  can push an agent away from a right answer, and the verifier cannot know that its own inputs are wrong. Review pack
  changes, and read the cases that end with a person after `repair`.

## Check the rules on your own decided cases

Before you rely on a pack, see how its rules did on cases you have already decided:

```bash
nyaya rule-audit aml past_cases.jsonl --out report.json          # --pack my_pack.yaml for your own rules
```

One line per case: `{"case": <a record as in step 1, or a built case>, "decision": "file_sar"}`. `decision` is the pack's
own name for what you decided (`nyaya contract` lists them); map your codes to it. Use the escalation decision or `null`
where there was no final outcome. Screening takes one line per customer and list entry.

For every rule that can decide a case alone the report gives: how many cases it was in force for, how many it decided, how
often that agreed with your decision (with a 95% interval), how often a missing fact left it neither met nor ruled out,
and which facts were missing. A rule with fewer than 30 decisions is reported as too few to judge. A releasing rule also
shows the share of your acted-on cases it would have let go.

It runs in one local process, opens no connection, writes no audit record and does not change the pack. The report holds
counts, not case contents; lines it cannot use are named by number. Agreement with past decisions is not proof a rule is
right: those decisions can be wrong, and cases nobody alerted on are not in your file.

## Before you rely on it: a shadow pilot

`nyaya shadow` runs the verifier beside your live feed, blocks nothing and reports once: [SHADOW_PILOT.md](SHADOW_PILOT.md).

## What verified means

The decision is consistent with the rules and the evidence in the case, and the agent's reasons are complete and true to
that evidence. It does not mean the record is right: the facts are only as good as the data you put in. Some decisions
still need a person to approve them even when verified ([HUMAN_APPROVAL.md](HUMAN_APPROVAL.md)).
