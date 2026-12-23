# nyaya-verify

A deterministic check on what an AI agent says before anyone acts on it.

The agent submits its decision as an argument with five parts, after the Navya-Nyaya form: thesis, reason, rule,
application and conclusion. The verifier checks each part against the record of the case and a versioned set of rules,
and returns one of four verdicts: **accept**, **repair** (with typed feedback the agent can act on), **escalate** (send to
a person) or **reject**. No model sits inside the verifier, so the same input gives the same verdict.

## What it is for

**A model or a person judges; the code checks and records.** The verifier does not claim to make a decision more accurate
than a strong model judge would. It gives a repeatable record of the reasons the agent gave: the rules it cited, its
evidence, and what its own checks found wrong or missing. It does not read free text. A decision whose written reasons nobody has read is
never `accept`: it is held as `checked_text_unread` until a model judge's or a person's reading is recorded.

## Try it (Python 3.11 or later)

```bash
git clone https://github.com/SharathSPhD/nyaya-verify.git
cd nyaya-verify
python -m venv .venv && . .venv/bin/activate
pip install .
```

An agent has to decide whether to approve a refund. Save this as `refund.py` and run `python refund.py`:

```python
from datetime import datetime

from nyaya_verify.core.model import Argument, Case, Entity, Evidence
from nyaya_verify.core.pack import DomainPack
from nyaya_verify.sdk import Nyaya


def rule(rule_id, request, op, days):
    return {"id": rule_id, "version": 1, "kind": "vyapti", "priority": 1, "effective_from": "2020-01-01",
            "conclusion": {"predicate": "request", "value": request},
            "when": {"all": [{"attr": "days_since_purchase", "op": op, "value": days}]}}


rules = DomainPack.model_validate({
    "name": "refunds",
    "predicates": {"request": ["valid", "invalid"]},
    "decisions": {"request": {"valid": "approve", "invalid": "decline"}},
    "pramana_precedence": ["pratyaksha", "shabda", "anumana", "upamana"],
    "rules": [rule("IN-WINDOW", "valid", "le", 30), rule("TOO-LATE", "invalid", "gt", 30)],
})
verifier = Nyaya(packs={"refunds": rules})

now = datetime(2026, 6, 1)
case = Case(id="R-1", domain="refunds", decision_time=now, entities=[Entity(id="order")],
            evidence=[Evidence(id="E1", subject="order", pramana="pratyaksha", source="order system",
                               facts={"days_since_purchase": 45}, observed_at=now)])


def argument(days, rule_id, request, decision):
    return Argument(case_id="R-1",
                    pratijna={"subject": "order", "predicate": "request", "value": request},
                    hetu=[{"id": "h1", "subject": "order", "attr": "days_since_purchase", "value": days,
                           "evidence_refs": ["E1"]}],
                    udaharana=[{"rule_id": rule_id, "version": 1}],
                    nigamana={"decision": decision})


print(verifier.verify_argument("refunds", case, argument(45, "TOO-LATE", "invalid", "decline")).verdict)

wrong = verifier.verify_argument("refunds", case, argument(10, "IN-WINDOW", "valid", "approve"))
print(wrong.verdict)
print(wrong.feedback())
```

The first argument states what the record says, and is accepted. The second claims the purchase was 10 days old, which
the record does not support: it is sent to a person, with each problem named.

The words in the code and the findings come from Nyaya logic: *vyapti* is a rule, *hetu* is the reason given under it,
*pramana* is the kind of source behind a fact, and *hetvabhasa* is a faulty reason.

## Use it

It runs as a Python library, a REST server (`nyaya serve`) or an MCP server over stdio (`nyaya mcp`), with adapters for
common agent output formats. Start at [docs/QUICKSTART.md](docs/QUICKSTART.md).

## Read before relying on it

An **accept** means the argument is consistent with the case record and the rules you gave it, and that any free text
in it was read by someone. It does not mean the
decision is right. The bundled rule sets are examples, not validated for real use, and nothing here has been validated on
any organisation's own data. See [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

**Upgrading from 0.3.0:** it had a security flaw. See [CHANGELOG.md](CHANGELOG.md).

## More

This repository is the open library: core, SDK, schemas, REST and MCP servers, adapters, example rule sets, tests and a
small generator that builds test fixtures from code. It contains no data releases, no trained models and no third-party
datasets.

Design: [docs/SPEC.md](docs/SPEC.md) and [docs/TRIZ.md](docs/TRIZ.md). Writing rules: [docs/PACKS.md](docs/PACKS.md).
Governance and licences: [docs/GOVERNANCE.md](docs/GOVERNANCE.md) and [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md).
Security reports: [SECURITY.md](SECURITY.md). MIT licensed.
