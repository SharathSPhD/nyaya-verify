# Human approval: "accept" means ready for a person, not go

The verifier checks an agent's argument against the record and the rules. It does not decide that no person is needed. For high-impact decisions the action gate therefore refuses to run until a named reviewer has approved.

## Which decisions
By default, in every domain: `clear` (dismissing a watchlist hit), `block_and_report`, `file_sar`, `close_alert`, `refuse_customer`, `exit_customer`, `decline_onboarding`, `offboard_customer`, and `release_payment` and `release_invoice` (they let money go on an
agent's proposal). **Release.** `release_payment` and `release_invoice` always need a person. No policy file and not
`ApprovalPolicy.none()` removes that step. The release rule is advice on which payment to look at first: a red-team
search on the simulator got most of a scam's money past an earlier version of it by staging what the payee looks like.
In region `EU` (or a member-state code) and `UK` (or `GB`) also `block` (refusing a transaction). A region that is blank or not recognised gets all regional additions; `US CA AE SA QA BH KW OM JO` are recognised as having none.

This list is the project's engineering reading of which decisions are high impact. It is not legal advice; the deployer sets its own.

**What the law may ask for.** Some EU rules make reliance on automated or AI decisions conditional on three things: only
permitted data is used; a person intervenes meaningfully on decisions about entering, refusing or keeping a business
relationship, carrying out or refusing an occasional transaction, or changing the level of checks; and the customer can
get an explanation and challenge the outcome (this does not extend to reports to authorities). This gate helps with the
second part only. Approving `file_sar` is a sound control, but those rules do not list reporting. The EU/UK default on
`block` is a conservative choice; its basis is more likely data protection rules on automated decisions. A button does
not make intervention meaningful: the reviewer needs the evidence, the time and the authority to disagree.

## A card release over written text
A fraud `allow` whose case record holds text that code has not read (a note, a message, an instruction in a field) needs a
person, even under `ApprovalPolicy.none()`. An accepted `allow` says the record's fields support it, not that nothing
written there stands against it. Where this is applied:

- **On by default:** `ActionGate.issue` (the ticket does not run without an approval), `guard(block=True)`, and the
  `human_approval_required` flag from the REST server and the MCP tools.
- **You have to do it yourself:** `verify` and `verify_argument` return a verdict, not permission, and `accepted` stays
  true. So does `guard` with `block=False`. If you act on the verdict without the gate, call
  `nyaya_verify.gate.written_text_needs_person(domain, decision, case)` and send the case to a person when it is true.

Held: any record string other than ids, numbers, dates, codes and short names in the merchant, city, category and payee
fields. Not held:

- any ASCII string with no spaces, however long, with digits or without: a word, a status code (`STOLEN`), or a whole
  sentence joined by underscores, hyphens or dots;
- in a merchant, city, category or payee field, a short plain sentence that reads like a name, a plain denial included
  (`I did not make this`, or the same in another language);
- a quoted rule placed in the agent's reasons over a record with no written text.

Text the record does not contain (in your own systems, say) is not seen.

## Configure
- `NYAYA_REGION` or `ActionGate(region=...)`. Set by the operator; never read from the case.
- `NYAYA_APPROVAL_POLICY=policy.json`: `{"decisions": [...], "per_domain": [["kyb", "reject"]], "regional": {"EU": ["block"]}, "roles": {"*": ["approver"], "file_sar": ["mlro"]}, "four_eyes": ["exit_customer"]}`. A key left out keeps its default. A named file that cannot be read stops the process.
- No human step: `ApprovalPolicy.none()`, an explicit choice. Release of payments and invoices still needs one.

A custom pack with other decision names is not covered until you list them.

## Who may approve
The approver proves who they are with a signed token. There is no user store in Nyaya: identity and roles come from the token. Configure with `NYAYA_APPROVERS=approvers.json` (or `ActionGate(authenticator=...)`). Install with `pip install '.[approvals]'` from a checkout of this repository.

```json
{"oidc": {"issuer": "https://idp.example/realms/review", "audience": "nyaya-approval",
          "roles_claim": "realm_access.roles"},
 "role_map": {"senior-reviewer": "mlro", "case-reviewer": "approver"},
 "agents": ["triage-agent"], "max_age_s": 900}
```

- **OIDC** (your identity provider): the signature is checked against the provider's published keys; issuer, audience, `exp`, `iat` and `sub` are required; only asymmetric algorithms are accepted; a token older than `max_age_s` (default one hour) is refused.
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
gate.authorize(ticket, case.id, decision, approval=approval, case=case)   # without it: ApprovalRequired, ticket unused
```
Each approval, rejection and refused attempt goes into the audit chain with the subject, issuer, roles, token id (never the token), reason, time and case and argument digests; the chain is signed when `NYAYA_AUDIT_KEY` is set. The REST and MCP verify responses carry `human_approval_required`; neither offers a route to approve. `nyaya.guard` enforces this only with `block=True`, where it raises instead of handing back an output that is not clear to act on; by default it still returns the output.

## The case must still be the one that was judged
The ticket holds a hash of the whole case record the verdict judged. The action host passes the case as it stands now (`case=`), or configures `ActionGate(current_case=...)` to read it from its own system of record, never from the agent. If anything differs (an amount, a date, a document, an added row) the action is refused with `CaseChanged`, and if there is no record to compare it is refused too. The ticket is not used up: verify the case again, and the new verdict gives a new ticket, which needs its own approval.

Where `current_case` is configured it is always read, and a `case=` that disagrees with the verdict is refused too: neither can stand in for the other.

Only the fields of the case schema are hashed: an extra key in the host's record (say a top-level `amount`) is not seen and does not refuse. The same rows in another order do refuse.

The host's record has to be what the verifier was given. `nyaya mcp` drops `meta.ledger` from a case unless started with `--trust-case-ledger`, so a host record that keeps a ledger will not match without that flag.

## A message to a customer always needs a person
Telling a customer about a report or an open investigation can be a tipping-off offence, and no automatic text check has passed for it. So a message is its own gated action: `gate.issue_message(case, text)`, a person's `approve`, then `gate.authorize_message(ticket, case.id, text, approval=..., case=case)` on the host that sends. The approval covers that exact text on that unchanged case, once, and `ApprovalPolicy.none()` does not remove it. A host can get a tipping-off warning to show beside the text: `gate.message_warning(ticket, text)` returns `flagged`, `not_flagged` or `not_checked`. Nothing in the desk, cockpit, REST or MCP calls it yet. Like `approve`, never expose it to the agent: a sender that can read it can reword until the warning goes quiet. The ticket carries nothing about it, and every `issue_message` is written to the audit log (which it needs), so rewording shows. The check is a Claude instruction run through `claude -p` with no tools, so the text is sent to that model (`ActionGate(message_check=None)` turns it off). It is a warning only: `not_flagged` is one reading, not a clearance, and no status releases a message. If the model cannot be reached, or its module is not in the tree, the warning says `not_checked`. The measured figures (28 of 28 flagged, 0 of 34 wrongly) came from ten texts to a call, not one as here, and a message that carries its own instruction can likely steer the answer (untested). The approval record keeps the status and model, or `not_asked`. What was shown is held in that one gate object's memory: approving on another instance, or after a restart, records `not_asked` even though a warning was shown, and a `not_checked` answer is kept for that ticket, so trying again takes a new ticket. It applies to every customer message, because the gate cannot tell from a case whether a report or investigation exists. It only holds for senders that call the gate. The ticket carries a hash of the text, not the text, so the sending host has to show the approver the exact text. "Once" holds per used-ticket store: hosts that send must share one (`SqliteUsedStore`), or a second host can send again.

## What this does not do
- It trusts the gate secret: a holder of `NYAYA_GATE_SECRET` can forge tickets and approvals, so the agent must never have it. The action host checks the gate's signature on an approval, not the approver's token again.
- Without a deny list or introspection, a withdrawn person's token works until it expires.
- It does not stop an action that bypasses the gate.
- Four eyes is off unless the policy lists a decision.
- It gives the customer no explanation or challenge route, and does not limit what data the decision used.
- `allow` of an occasional transaction and changes to the level of due diligence are not gated by default.
