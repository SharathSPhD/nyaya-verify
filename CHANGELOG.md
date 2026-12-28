# Changelog

## 0.8.0

**Safety fix. 0.7.1 is affected (checked), and earlier releases with the action gate are likely affected too. Please
upgrade, and check card payments already released on an accepted verdict.**

- **What was wrong.** A card `allow` could be accepted, and its action-gate ticket needed no person, although the case
  record held written text that nothing had read, such as a note that the phone was stolen. An accepted `allow` says the
  record's fields support it, not that nothing written there stands against it.
- **What happens now, by default.** `ActionGate.issue`, `guard(block=True)` and the `human_approval_required` flag of the
  REST server and the MCP tool require a person for such a release, even under `ApprovalPolicy.none()`. Releases of this
  kind that ran on their own before now wait for an approval, so configure the gate with an audit log and approvers.
- **What you must opt in to.** `verify` and `verify_argument` still return `accepted`, and so does `guard` with
  `block=False`. If you act on the verdict without the gate, call
  `nyaya_verify.gate.written_text_needs_person(domain, decision, case)` and send the case to a person when it is true.
- **What is still not held:** any ASCII string with no spaces, however long (a code, or a sentence joined by underscores,
  hyphens or dots); a short plain sentence that reads like a name in a merchant, city, category or payee field, a plain
  denial included; a quoted rule in the agent's reasons over a record with no written text. See docs/HUMAN_APPROVAL.md.

### Changed: breaking
- **A case that lacks a fact a rule needs is not accepted.** If some conditions of a rule hold and the others are not on
  the record, and the rule reads a model score or stands against a release, allow, clear or close, the verdict is
  `escalate` with a `required_fact_missing` finding that names the facts. A reading of the free text does not change that.
  Card callers: send every software sign the release rule reads, including `unenrolled_device_spend` (added in 0.7.0).
  In 0.7.0 a card case without it could be faulted with no reason naming the gap, and a correct hold could be sent back
  as needless.
  Without an ML model: declare it in the setup, `VerifierConfig(ml_model_installed=False)`. Score rules are then listed
  as not checked ("no model installed") and the verdict rests on the other rules. Left at the default, a missing score
  is "cannot verify". An agent or a case record cannot set this.

### Added
- The result lists `not_checked`: each rule that lacked a fact, with the facts not supplied. It does not change the
  verdict. A clean result with entries here is not a full check.

### Also changed
- **Approvals:** the self-approval check now compares names by their letters and digits only, in any case, so a dot or a
  space added to the requester's name no longer passes. Without authenticated approvers, the same typed name cannot
  approve twice.
- **AML, custom packs only:** a paper a person has checked, recorded as `meta.person_checked` on the case, can remove a
  behaviour-change or profile-mismatch conflict in a pack with `regtech_evidence` conflicts. No shipped pack has one. The
  library does not check who set this field: whoever supplies the case, an agent over MCP or REST included, can set it.
  Strip it, or set it yourself, at your boundary.
- A rule pack that extends another can add rules with `add_rules`.

## 0.7.1

**Safety fix. 0.7.0 is affected, and so is 0.6.5 (both checked); older releases are likely affected too. Please upgrade,
and check clearances already taken with the screening packs.**

- **What was wrong.** When a list entry gave an identity number and the customer record had none (or one from another
  type of document), the two numbers were never compared, and nothing said so. A decision that cleared the hit on other
  grounds, such as a different date of birth and nationality, could be accepted even though the customer was the listed
  person. Separately, a filler such as "000000" or "UNKNOWN" could be read as a number that differed from the list's.
- **What happens now.** Such a clearance is not accepted: the result says the record has no number to compare, and a
  person decides. "N/A", "-", "unknown" and similar text count as no number, on both records, and adding further records
  to a case does not remove the check. Decisions to report a match or to escalate are unchanged, and so is a case whose
  list entry gives no number.

## 0.7.0

What the library claims: a model or a person judges the decision; the verifier checks and records the agent's reasons.
It is not claimed to make decisions more accurate than a strong model judge would.

### Known limit
- A record that lacks a fact a rule needs is not reported as such: the rule is skipped without saying so. For card fraud,
  leaving out `unenrolled_device_spend` can fault a case with no reason naming the gap, or send back a correct hold.
  Send every software sign the release rule reads.
### Changed: breaking
- **`accept` is stricter.** A decision with written reasons (`narrative`, rebuttal reasons) is no longer accepted until
  someone has read them. Nothing in the verifier reads free text, so faults written only there were being accepted. Such a
  decision is now `escalate` with `outcome: "checked_text_unread"`: nothing was found wrong, and it is not a rejection.
  To complete it, have a model judge or a person read the text and pass
  `reading=TextReading(kind, reader, judged_sha256=reading_digest(case, argument), sound)`; the audit record stores who read it.
  If you act on `accept`, expect fewer of them.
- The same applies to a sentence typed into an id or name field, however its words are joined: any such string that the
  case, the rule pack and the schema do not already have counts as unread text. Your own step ids should be `h1`, `h2`,
  a rule id, or `h-<fact name>`.
- **What still passes:** text copied word for word from the case record or the rules is accepted as it is.
- **`ActionGate.authorize` needs the case as it stands now.** Pass `case=` to `authorize` or the guarded call, or
  configure `ActionGate(current_case=...)`. A ticket is refused (`CaseChanged`) if the case differs from the one the
  verdict judged, and refused if there is nothing to compare with.

### Fixed (records): the text "false" was read as true
- A yes/no field in a record that was sent as text was read as true whatever it said: `"false"` and `"0"` counted as yes.
  For example `customer_confirmed: "false"` was read as the customer having confirmed a payment, and
  `sof_documented: "false"` as documented source of funds. 0.6.x releases have this fault. Now only true, false, 1 or 0
  are read; anything else is listed as not read. A field that must be a list is read only if it is one. If you send
  yes/no fields as text, send booleans and check past results.
### Changed: decisions of the bundled packs
- **screening:** a differing date of birth alone now clears a hit only if the dates differ in day, month and year by 20
  years or more, the nationalities differ and there is no alias evidence (`SCR-DOB-NONMATCH` version 5). A new rule
  clears on conflicting dates of birth together with a different national ID number and the same nationality, with no
  alias evidence (`SCR-DOB-ID-NONMATCH`). Two new rules hold a confirmation back for a person and never clear: two
  different numbers on the same kind of identity document (`SCR-ID-CONFLICT`), and an equal ID number over
  irreconcilable dates of birth (`SCR-ID-DOB-CONFLICT`).
- **fraud:** new rules on a card model's score (`FRD-MODEL-HIGH`, `FRD-MODEL-LOW`; only an approved model version counts,
  and none is shipped) and on a burst of declines (`FRD-DECLINES`). `FRD-MODEL-LOW` does not release high spending from a
  device the card never enrolled. `FRD-PRESENCE` and `FRD-DURABLE` no longer allow a
  payment on their own.
- **aml:** closing an alert now expects `adverse_media` and `prior_sar` on record; a missing one is a warning
  (`required_checks_severity: fault` holds the case).
- **Callers that send their own facts, and packs of your own:** the screening rules read new features (`dob_far_apart`,
  `id_number_other`, `id_number_conflict`); the fraud rules read `declined_burst`, `takeover_sign`,
  `impossible_travel_sign`, `unenrolled_device_spend` and the two card score flags. A pack of your own keeps its own rules until you change them.

### Added
- `nyaya shadow`: run the verifier beside a live feed, block nothing, report once.
- `nyaya rule-audit`: how each rule did on your past decided cases, run locally.
- Checks on model scores a decision rests on (`docs/SCORE_INPUT_SPEC.md`), and on what an argument claims to rely on.
- The audit record names the code that judged; fired rules and fact values are recorded on request, sealed and erasable.

## 0.6.5 (2026-12-22)

**Install from this repository. The package is not published on PyPI.**

- Some error messages and docs said to install the extras by package name. A package of that name on PyPI
  would not be this project. They now say to install from a checkout of this repository, for example
  `pip install '.[audit]'`. If you installed anything by that name from PyPI, remove it.
- `docs/LIMITATIONS.md`: corrected the share of name-screening queries that go to a person in tests on synthetic data
  (about 7 in 10 for Latin-script names, more for other scripts).

## 0.6.4 (2026-12-22)

**Privacy fix for the audit log. Releases 0.6.0 to 0.6.3 are affected. Please upgrade if you use retention or erasure.**

- Some of an agent's words stayed readable after an erasure. Audit records now keep the agent's decision and cited rule
  ids only when they are the pack's own (else `other` / `unknown`).
- Analyst notes are now sealed with the other personal fields.
- A `subject_ref` of 0 is kept; one that is a list or mapping is not written.
- **Records written before the upgrade are not fixed**, and erasing does not remove those words. See
  `docs/RETENTION.md`.

## 0.6.3 (2026-12-22)

**Security-relevant fix. Every release from 0.3.0 to 0.6.2 is affected. Please upgrade, and check decisions already taken
with the `screening` pack.**

**What could be cleared wrongly.** A hit on the same name could be cleared because two dates of birth differed for an
ordinary recording reason: digits swapped in the year (1964 against 1946), or a 1 January placeholder on one side. For
cases dated before July 2025, an exact alias match with dates two years apart was also cleared.

- A date of birth now clears a hit only when no single recording error explains the difference: not a 1 January or 31
  December placeholder, not day and month swapped, not one wrong or mistyped component. The same rule applies whatever
  the date of the case. A filler or unreadable value (such as 1900-00-00 or 1899-12-30) is not a date.
- **Callers that send their own facts must now send `dob_conflict`**, or nothing clears on a date.
- **Limit: a recorded date of birth that is wrong in two or more parts still clears the hit.**

**Your own packs.** Packs of your own copied from `screening` keep the old date rule until you change it: replace every
`SCR-DOB-NONMATCH` version with version 3 (it also requires `dob_conflict` to be true) and add `dob_conflict` to a custom
feature catalogue. A pack that `extends` it without its own `rules` gets the change.

Also:

- `000000`, `XXXX`, `Not provided` and similar fillers are no longer read as ID numbers.
- Handing a structuring or pass-through case to a person is now accepted where that is the only ground (`may_escalate`).

**Known limits, unchanged in this release.**

- A changed amount, currency, date or account number in the free text sent with an argument is not detected.
- After an erasure the audit log still shows the agent's decision and the rule ids it cited, analyst notes are not
  sealed, and a subject reference of `0` is not recorded. Do not rely on erasure for these.

## 0.6.2 (2026-12-22)

**Security-relevant fix. Every release from 0.3.0 to 0.6.1 is affected. Please upgrade, and check decisions already taken
with the `screening` pack.**

**What could be cleared wrongly.**

- **A different ID number could clear a hit on the same name by itself.** That included a renewed or second passport,
  a number written loosely on a list, and a passport number compared with a national ID number. In 0.3.x this happened
  whatever the dates of birth said; from 0.4.0, when the dates of birth differed or one was missing. Now a different
  number never clears on its own: the two ID mismatch rules hold the case and a person decides. Numbers of different or
  unrecorded document types are never called different, and placeholders such as `N/A` are not numbers. Send `id_type`
  with `id_number`.
- **A list entry with no `aliases` field read as "no alias matches".** It now gives no fact. Send `[]` when the entry is
  known to have none.
- **A transaction of an unknown type read as no money**, so activity could look in line with the customer profile. Any
  such record in the period now means no fact. The known types are `cash_in`, `cash_out`, `wire_in` and `wire_out`.
- **A missing earlier login read as no travel at all**, and a missing average payment as an average of 1. Both now give
  no fact.

Also: cash withdrawals were not counted towards `cash_near_threshold_30d`, so repeated withdrawals just under the limit
were missed. They are counted now.

**After upgrading,** more cases go to a person. Packs of your own copied from `screening` must add
`hold_only: [SCR-ID-MISMATCH, SCR-ID-MISMATCH-EXACT]` themselves; a pack that `extends` it gets it. Custom feature
catalogues should use `same_kind: id_type` for the ID comparison and add `cash_out` to the near-threshold count. **Limit:**
the proof arms and pack-equivalence tools do not know `hold_only`, and treat such a rule as deciding.

## 0.6.1 (2026-12-22)

**Please upgrade if you use the bundled `aml` rules.** One rule could close an alert that should have gone to a person.
**One breaking change:** `screening_exact_date` is no longer registered by default.

- `AML-PROFILE-OK` closed an alert when activity fitted the customer profile. On unused synthetic data it closed 19 of 576
  laundering alerts. It read only money received, so an account that received nothing and paid out any amount counted as in
  profile. The profile facts now include money paid out, and the rule no longer closes any alert: the case goes to a
  person. A documented source of funds can still close one.
- `activity_matches_profile` now compares both money in and money out with declared income, and `pass_through_ratio` is
  absent, not 0, when money left and none came in. Custom feature catalogues need `out_types` on the former.
- Packs have a new option, `hold_only`, for a rule that holds a case but never decides it. **Limit:** the proof arms and
  pack-equivalence tools do not know it, and treat such a rule as deciding.
- A pack of your own that was copied from `aml` must add `hold_only` itself; a pack that `extends` it gets it.
- **Opt-in packs are now enabled by the operator.** Only `aml`, `fraud` and `screening` are registered by default, so a
  caller can no longer choose another pack. `screening_exact_date` has the same rules as `screening`; to keep the name,
  start with `--pack screening_exact_date=screening_exact_date`.
- Screening: two Arabic-script names whose parts all match exactly now count as a full name match (a date is still needed
  to confirm). One letter's difference goes to a person. The feature entries `name_chain_conflict`, `name_chain_match`
  and `org_brand_conflict` are gone.
- Audit records for screening cases now carry the script of the recorded name and whether it could be compared, for
  monitoring review rates. No rule reads them.
- Optional context blocks on an `aml` record add facts that no default rule reads. These facts are computed from the
  record; one supplied by the caller is dropped, and a stated one that disagrees with the record is refused.
- Plainer wording on the pages added in 0.6.0.

## 0.6.0 (2026-12-22)

**Three breaking changes: the default screening rules, server start-up and approvals. Read them before upgrading.**

**Breaking: only an exactly equal date of birth confirms a match.** In the default `screening` pack, a name, alias or
year-only agreement no longer confirms; a matching ID number still does. A date in the same birth year that is not an
exactly equal full date goes to a person. Cases need two new facts, `dob_exact` and `dob_unconfirmed_same_year`
(`nyaya case` computes them); a caller that does not send the second clears nothing on an ID number or a weak name. On
synthetic data this default failed two of four conditions set in advance, and it is not validated on real data.

**Connecting your own data.** `nyaya case` builds a case from your record and says which facts it left out. `nyaya
contract` prints the decisions and rules to give your agent. [docs/INTEGRATE.md](docs/INTEGRATE.md) and
`examples/connect_agent.py` walk through it, and error messages now name the wrong type or rebuttal ground. `nyaya demo`
checks an install in one command.

**Breaking: the server and approvals.**

- Role-based access for the REST server, with a TLS proxy in the compose file. A server that listens beyond
  `127.0.0.1` now **refuses to start** without both ([docs/SERVER_ACCESS.md](docs/SERVER_ACCESS.md)). A shared API key
  alone is no longer enough. The override is `--insecure-public` (`NYAYA_INSECURE_PUBLIC=1`); the older
  `--insecure-no-auth` does the same.
- Approval of high-impact actions now needs an authenticated approver (a signed token), not a typed name
  ([docs/HUMAN_APPROVAL.md](docs/HUMAN_APPROVAL.md)). `NYAYA_UNVERIFIED_APPROVERS=1` still accepts a name, and records
  it as unauthenticated.

**Also new.**

- Signed audit checkpoints, so removal of the newest records can be detected, and `serve --workers`.
- Retention with legal hold and erasure, off unless configured ([docs/RETENTION.md](docs/RETENTION.md)).
- `nyaya explain`: an account of one decision for staff, and a released-wording notice for a customer
  ([docs/EXPLANATION.md](docs/EXPLANATION.md)).
- Checks on claimed counts (experimental).

**Known limits.** A case first recorded without a subject reference that later names one is never erased. A custom pack
that gives a report an unusual name is not recognised by the customer notice.

## 0.5.0 (2026-12-22)

**Screening fix with breaking changes. Please upgrade.**

**Known issue in 0.4.0 and earlier.** The name score dropped every non-Latin letter before comparing, so a true Arabic or
Cyrillic match could be cleared as a weak name. If you used any version up to 0.4.0 on such names, **screen those names
again.** Some Latin letters (such as ł, ħ, ɓ) and names with nothing left to compare (empty, digits, only a title) were
affected in the same way.

What changed:

- Names that cannot be compared get no name fact and go to a person.
- No weak name score clears a list hit on its own (rule `SCR-NAME-WEAK` is removed).
- Before a clearing decision the verifier recomputes the name score, alias flag, birth-year gap and ID match from the two
  records on the case, and refuses the clearance if they disagree.
- A year-only date of birth no longer raises an error; it gives no date-of-birth gap.

**Upgrading.** A screening clearance is now refused if the case does not carry both records, or if a supplied score
differs from what the records give. Send the customer as an entity and the listed person as an entity of kind
`list_entry`, each with `name` (and `dob`, `aliases`, `id_number` where you have them), and either leave the four
comparison facts out or send the values the feature transforms compute from those records. Matching and escalating are
not affected.

**Cost.** More alerts go to a person. On synthetic data only (one generator, Latin names), alerts sent to a person rose
from 25% to 45%, true matches cleared fell from 20% to 0, and false positives called a match rose from 18 to 23 of 713
alerts. These are not figures for real data.

The recompute applies to screening packs (a pack or case domain named `screening...`) unless the pack sets
`recompute_to_clear: []`. If your own identity pack has another name, list the facts in its `recompute_to_clear`.

The recompute check trusts the records on the case. It does not check that they are correct.

## 0.4.0 (2026-12-22)

**Rules changed, so some verdicts change.**

- Fraud pack: new rule `FRD-BURST` (six or more transactions on the account within an hour).
- Screening pack: new rule `SCR-NAME-DOB-EXACT` (partial name similarity with an exact date of birth).
- Both new rules were set on synthetic data only and are not validated. The screening rule can turn a clear into
  block-and-report, and its measured gain is circular: the generator gives true matches the same date of birth.
- Claim checks understand two more scopes, `per_hop` and `further`, for amounts along a chain of transfers.

Server and audit log:

- The audit log is safe for concurrent requests, syncs each record to disk by default, and sets a half-written last line
  aside instead of failing on it.
- The server limits requests in flight, cuts off slow request bodies, and no longer echoes submitted field values in validation errors (errors can still name the
  `case_id` and adapter).

Documentation: a new [limitations](docs/LIMITATIONS.md) page and a quickstart that runs from a clean clone.

## 0.3.1 (2026-12-22)

**Security fix. Please upgrade.**

In 0.3.0, a caller of the REST server or the MCP server could make it import an arbitrary Python module and call an
attribute of it, through the `adapter` field of a verification request. Requests from callers may now only name a
registered adapter. Third-party adapters given as `package.module:Class` still work when set from your own Python code
or configuration.

All earlier commits of this repository contain the problem. No package or container image of this project was published
by the maintainers.

**Behaviour change.** The server now refuses to listen on a non-loopback address unless `NYAYA_API_KEY` is set. This
includes the bundled Dockerfile, which in 0.3.0 listened on all interfaces without requiring a key: `docker run` without
`NYAYA_API_KEY` now exits. If something else protects the port, `--insecure-no-auth` (or `NYAYA_INSECURE_NO_AUTH=1`)
overrides.

Also fixed: a negative `Content-Length` got past the request size limit, and a refused request (401, 404, 413) left its
body on the connection.

If you run `nyaya serve`, `nyaya mcp` or a container built from 0.3.0, upgrade and set `NYAYA_API_KEY`.
