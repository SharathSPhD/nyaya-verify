# nyaya-verify (verifier core)

A Navya-Nyaya argument verifier for agentic financial-crime work: sanctions screening, AML alert
investigation and SAR drafting, and fraud decisions. Domain agents emit a five-member argument
(thesis, reason, rule, application, conclusion). The verifier checks every member against the case record
and a versioned policy store, and returns typed **hetvabhasa** findings that drive a repair loop or a human
escalation. It is deterministic: no model sits inside the verifier.

This repository is the open verifier library only: core, SDK, schemas, REST/MCP servers, adapters, the three
base packs, tests and a small generator that builds fixtures at test time. It contains **no data releases, no
trained models and no third-party datasets**; fixtures are generated from code.

```python
from nyaya_verify.sdk import Nyaya
v = Nyaya().verify("aml", case, agent_output, adapter="openai-tools")   # accept | repair | escalate | reject
```

Start at [docs/QUICKSTART.md](docs/QUICKSTART.md); design in [docs/SPEC.md](docs/SPEC.md) and
[docs/TRIZ.md](docs/TRIZ.md); packs in [docs/PACKS.md](docs/PACKS.md); governance and licences in
[docs/GOVERNANCE.md](docs/GOVERNANCE.md) and [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md). MIT licensed.
