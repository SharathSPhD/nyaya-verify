# Add a new domain in 30 minutes (worked example: KYB onboarding)

Everything is in `examples/kyb/`. No Python is written.

**1. Write or compile the policy (5-10 min).** Start from prose (`policy.txt`) and either write the
YAML by hand or compile it once: `nyaya pack compile examples/kyb/policy.txt --name kyb --out kyb.yaml`
(uses `claude -p`, i.e. your subscription; review the output, it is a draft).

**2. Lint (1 min).** `nyaya pack lint examples/kyb/kyb.yaml`. It catches non-binary predicates,
unmapped decisions, bad conclusions, duplicate versions, inverted windows. One thing to know:
`escalate_decision` is the *"cannot decide, send to a human"* action; keep it different from the
action mapped to a risk value, or the verifier will (correctly) say the record decides and escalating
is wrong.

**3. Record examples (10 min).** `kyb.examples.yaml` holds approved arguments (expect accept) and a
known-bad one (expect repair with typed faults). Run `nyaya pack test examples/kyb/kyb.yaml
--examples examples/kyb/kyb.examples.yaml`. Add a case each time an analyst overturns the agent.

**4. Publish with a version pin (1 min).**
`nyaya pack publish examples/kyb/kyb.yaml --version 1.0 --registry packs-registry`, which prints a pin
`@1.0#<digest8>`. `nyaya pack diff old.yaml new.yaml` shows exactly which rules changed between versions
(attach it to the policy change ticket). Published versions are immutable and verified by digest on load.

**5. Serve it (1 min).**
`NYAYA_PACK_REGISTRY=packs-registry nyaya serve --pack kyb=kyb@1.0#<digest8> --audit-log audit.jsonl`
or in code `Nyaya().register("kyb", "examples/kyb/kyb.yaml")`.

**6. Point the agent at the contract.** `nyaya schema --out schemas` gives the `submit_argument` tool;
see [INTEGRATION.md](INTEGRATION.md). The agent must cite rule ids and evidence ids from your pack and
case; the verifier does the rest.

Features: a pack's attributes (`ubo_verified`, ...) are simply facts on case evidence. Reuse of a shared
feature catalogue is optional for standalone use (`nyaya pack lint --features` checks against one).
