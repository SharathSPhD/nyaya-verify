# nyaya-verify (verifier core)

A deterministic check on what a financial-crime AI agent says before anyone acts on it: sanctions screening, AML
alert investigation and fraud decisions.

The agent submits its decision as an argument with five parts, after the Navya-Nyaya form: thesis, reason, rule,
application and conclusion. The verifier checks each part against the case record and a versioned rule pack, and
returns one of four verdicts: **accept**, **repair** (with typed feedback the agent can act on), **escalate** (send to a
person) or **reject**. No model sits inside the verifier, so the same input gives the same verdict.

## Try it (Python 3.11 or later)

```bash
git clone https://github.com/SharathSPhD/nyaya-verify.git
cd nyaya-verify
python -m venv .venv && . .venv/bin/activate
pip install .
python examples/run.py aml          # or: screening, fraud
```

The AML example submits a sound argument, the same argument as an OpenAI-style tool call, and one that relies on a
rule without giving a reason the rule requires:

```
[aml] good argument      -> accept
[aml] OpenAI tool call   -> accept
[aml] argument missing a reason -> repair
Your argument failed verification. Fix these and resubmit the full argument:
- savyabhichara/incomplete_hetu in hetu: reason omits conditions of the cited vyapti: ['cash_near_threshold_30d']
audit chain ok: True (3 records)
```

It then prints the audit record for the last check. The inputs are small JSON files in `examples/aml/`.

The words in the findings come from Nyaya logic: *vyapti* is the rule, *hetu* is the reason given for it, and
*hetvabhasa* is a faulty reason.

## Use it

```python
from nyaya_verify.sdk import Nyaya
v = Nyaya().verify("aml", case, agent_output, adapter="openai-tools")   # accept | repair | escalate | reject
```

It also runs as a REST server (`nyaya serve`) and as an MCP server over stdio (`nyaya mcp`). Start at
[docs/QUICKSTART.md](docs/QUICKSTART.md).

## Read before relying on it

An **accept** means the argument is consistent with the case record and the rule pack you gave it. It does not mean the
decision is right. The bundled packs are illustrations, not regulatory rules, and nothing here has been validated on a
financial institution's data. See [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

**Upgrading from 0.3.0:** it had a security flaw. See [CHANGELOG.md](CHANGELOG.md).

## What is in this repository

The verifier library only: core, SDK, schemas, REST and MCP servers, adapters, three base rule packs (screening, AML,
fraud), tests, and a small generator that builds test fixtures from code. It contains no data releases, no trained
models and no third-party datasets.

Design: [docs/SPEC.md](docs/SPEC.md) and [docs/TRIZ.md](docs/TRIZ.md). Rule packs: [docs/PACKS.md](docs/PACKS.md).
Governance and licences: [docs/GOVERNANCE.md](docs/GOVERNANCE.md) and [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md).
Security reports: [SECURITY.md](SECURITY.md). MIT licensed.
