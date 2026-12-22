# Human approval: "accept" means ready for a person, not go

The verifier checks an agent's argument against the record and the rules. It does not decide that no person is needed. For high-impact decisions the action gate therefore refuses to run until a named reviewer has approved.

## Which decisions
By default, in every domain: `clear` (dismissing a sanctions or watchlist hit), `block_and_report`, `file_sar`, `close_alert`, `refuse_customer`, `exit_customer`, `decline_onboarding`, `offboard_customer`. In region `EU` (or a member-state code) and `UK` (or `GB`) also `block` (refusing a transaction). A region that is blank or not recognised gets all regional additions; `US CA AE SA QA BH KW OM JO` are recognised as having none.

This list is the project's engineering reading of which decisions are high impact. It is not legal advice; the deployer sets its own.

**EU AMLR** (Regulation (EU) 2024/1624) Art. 76(5), applying from 10 July 2027, is a condition on relying on automated or AI decisions, in three parts: the data is limited to information gathered under the customer due diligence chapter; there is meaningful human intervention on decisions to enter into, refuse or maintain a business relationship, to carry out or refuse to carry out an occasional transaction, or to increase or decrease due diligence; and the customer can get an explanation and challenge the outcome (not for suspicious transaction reporting under Art. 69). This gate helps with the second part only. Approval of `file_sar` is a sound control but Art. 76(5) does not list reporting. The EU/UK default on fraud `block` is a conservative choice whose basis is more likely the GDPR and UK rules on automated decisions than Art. 76(5). A button does not make intervention meaningful: the reviewer needs the evidence, the time and the authority to disagree.

## Configure
- `NYAYA_REGION` or `ActionGate(region=...)`. Set by the operator; never read from the case.
- `NYAYA_APPROVAL_POLICY=policy.json`: `{"decisions": [...], "per_domain": [["kyb", "reject"]], "regional": {"EU": ["block"]}, "roles": {"*": ["approver"], "file_sar": ["mlro"]}, "four_eyes": ["exit_customer"]}`. A key left out keeps its default. A named file that cannot be read stops the process.
- No human step at all: `ApprovalPolicy.none()`, an explicit choice.

A custom pack with other decision names is not covered until you list them.

## Who may approve
The approver proves who they are with a signed token. There is no user store in Nyaya: identity and roles come from the token. Configure with `NYAYA_APPROVERS=approvers.json` (or `ActionGate(authenticator=...)`). Install with `pip install 'nyaya-verify[approvals]'`.

```json
{"oidc": {"issuer": "https://idp.bank.example/realms/fincrime", "audience": "nyaya-approval",
          "roles_claim": "realm_access.roles"},
 "role_map": {"bank-mlro": "mlro", "fincrime-reviewer": "approver"},
 "agents": ["triage-agent"], "max_age_s": 900}
```

- **OIDC** (the bank's identity provider): the signature is checked against the provider's published keys; issuer, audience, `exp`, `iat` and `sub` are required; only asymmetric algorithms are accepted; a token older than `max_age_s` (default one hour) is refused.
- **Local** (a laptop or a small install): `nyaya approver keygen r.haddad.key` makes an Ed25519 key pair; the reviewer keeps the private key and runs `nyaya approver token r.haddad.key --subject r.haddad --role approver [--ticket ticket.txt]`. The verifying host holds only public keys, and its config says whose each one is: `{"local": {"public_keys": [{"key": "r.haddad.key.pub", "subject": "r.haddad", "roles": ["approver"], "name": "R. Haddad"}]}}`. A token signed with that key for anyone else is refused, and it cannot add roles. Four eyes then means two keys; whether two people hold them is up to whoever hands them out. Keep private keys off the agent's host.

An agent is refused if its token has no approver role, looks machine-to-machine (client credentials, an application or service-account token, including the Okta and Entra forms), or its subject or client is listed under `agents`. Give the approver role to people only: a token format not listed here could pass those checks. The requester named in the ticket (`issue(..., requested_by=...)`, set by the host; over MCP, `NYAYA_AGENT_ID`) cannot approve their own action: it is compared with the token's subject, name, username, email and UPN. Set `NYAYA_AGENT_ID` to the login the agent, or the person running it, uses. API keys and admin keys are not approver tokens.

**Four eyes.** Decisions listed in `four_eyes` need two different subjects from the same identity provider; pass the first approval as `previous` to add the second.

**Replay: ticket binding.** A ticket is single use and an approval is bound to one ticket. A token bound to a ticket (claim `nyaya_ticket` = SHA-256 of the ticket) can decide that one case only. This is the default for local tokens (`--ticket file` or `--ticket-sha256`, which the case desk shows) and off for identity-provider tokens, because a provider does not put a per-case claim in an access token without custom work. `require_ticket_binding` set to `true` or `false` overrides both.

| Setting | What it stops | What it costs |
|---|---|---|
| Bound (local default) | A captured token approving any other case | One signing command per decision; four eyes means each person signs for that ticket |
| Unbound (identity provider default) | Nothing beyond expiry | Nothing; a captured token works on other cases until it expires, so keep `max_age_s` and the provider's token lifetime short |

A confirm, override or request for information in the desk releases no action and has no ticket, so a local token is bound to the case, that investigation and the outcome instead (`--decision`, shown on the desk). The cost is one signing per decision.

**Revocation.** Two options, both refusing when they cannot be read or reached.

| Option | Configure | What it costs |
|---|---|---|
| Deny list | `"revoked_file": "revoked.json"` holding `{"subjects": [...], "tokens": [jti, ...]}` | Someone has to edit it; it is read on every check, no network. Also refuses an approval already given but not yet used, on any action host that has the list |
| Introspection (RFC 7662) | under `oidc`: `"introspection": {"client_id": "nyaya", "client_secret_env": "NYAYA_INTROSPECTION_SECRET"}` | One call to the provider per approval, a confidential client to manage, and no approvals while the provider is unreachable. The provider must publish an introspection endpoint; check that yours does. It is asked at approval time only |

To withdraw a local approver for good, remove their public key from the config.

**Unverified names.** Without an authenticator a typed name is refused. `NYAYA_UNVERIFIED_APPROVERS=1` accepts it, records `authenticated: false`, and an action host that does not set the same switch refuses the approval. The case desk uses this only when `NYAYA_APPROVERS` is unset, and says so on screen.

## Use
```python
gate = ActionGate(audit_log=log)                 # NYAYA_GATE_SECRET shared with the action host
ticket = gate.issue(verification, case, requested_by="agent:triage")
gate.requires_approval(ticket)                   # show the review step
approval = gate.approve(ticket, reason="why", token=reviewers_token)        # or gate.reject(ticket, reason=..., token=...)
approval = gate.approve(ticket, reason="agreed", token=second_token, previous=approval)   # four eyes only
gate.authorize(ticket, case.id, decision, approval=approval)   # without it: ApprovalRequired, ticket unused
```
Each approval, rejection and refused attempt goes into the audit chain with the subject, issuer, roles, token id (never the token), reason, time and case and argument digests; the chain is signed when `NYAYA_AUDIT_KEY` is set. The REST and MCP verify responses carry `human_approval_required`; neither offers a route to approve. `nyaya.guard` enforces this only with `block=True`, where it raises instead of handing back an output that is not clear to act on; by default it still returns the output.

## What this does not do
- It trusts the gate secret: a holder of `NYAYA_GATE_SECRET` can forge tickets and approvals, so the agent must never have it. The action host checks the gate's signature on an approval, not the approver's token again.
- Without a deny list or introspection, a withdrawn person's token works until it expires.
- It does not stop an action that bypasses the gate.
- Four eyes is off unless the policy lists a decision.
- It gives the customer no explanation or challenge route, and does not limit what data the decision used.
- `allow` of an occasional transaction and changes to the level of due diligence are not gated by default.
