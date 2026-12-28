"""Action gating: a side-effecting tool refuses to run without an accepted verification.

The verifier cannot stop an agent that never calls it (live runs: bypass on 1/3 cases in each of Hermes and
CrewAI). So the *action* is gated, not the agent: on `accept` the gate issues a signed, single-use ticket that
binds the case, the decision and the digests of the exact case and argument that were verified. The action tool
(file the SAR, release the payment, close the alert) calls `authorize` / is wrapped with `guard`, which refuses
without a valid ticket for that exact case and decision.

The verdict is about one record. At action time the gate hashes the case as it stands now (`case=`, or the
`current_case` loader the action host configures to read its own system of record) and refuses with `CaseChanged`
if any part of it differs: an amount, a date, a document, an added row. The ticket is not used up: verify the case
again and the new verdict gives a new ticket. Without a current record to compare, the action is refused.

The ticket is an HMAC over its payload with a secret held
by the verifier host and the action host, never by the agent.

Hardening (review of the public repo, issue 24):
* Single use holds across hosts only if they share a used-ticket store: pass `store=SqliteUsedStore(path)` (shared
  file or volume) or any object with `claim`/`seen`; the default store is per process and is only safe for one
  action host. A ticket can also be bound to one action host with `audience=`, so another host refuses it.
* The ticket can bind the action's parameters (payee, amount, SAR content hash): `issue(..., params={...})`.
  `guard` hashes the arguments the action is actually called with and refuses a mismatch, and refuses a ticket
  without a parameter digest when the action is called with parameters.
* Without `NYAYA_GATE_SECRET` (or `secret=`) a random per-process key is used and a warning is raised: tickets
  then fail on every other host and after a restart.
* Used-ticket records are dropped once the ticket has expired.

Human approval (docs/HUMAN_APPROVAL.md): for the decisions an `ApprovalPolicy` names, an accepted verification means
"ready for a person to approve", not "go ahead". The action is refused (`ApprovalRequired`, the ticket stays
unused) until `approve` has recorded who approved it, why and when in the audit log and returned a signed approval.
The approver proves who they are with a token (`approvers.ApproverAuthenticator`): a bare name is only accepted when
the operator explicitly allows unverified approvers. A policy can ask for two different people (four eyes).
"""
from __future__ import annotations

import base64
import functools
import hashlib
import hmac
import importlib
import json
import os
import secrets
import sqlite3
import threading
import time
import unicodedata
import warnings
from dataclasses import dataclass

from .core.verifier import reading_digest
from .approvers import Approver, ApproverAuthenticator, AuthenticationFailed
from .audit import _utcnow, digest, subject_reference
from .core.model import Case
from .core.written import unread_text


class ActionRefused(PermissionError):
    """The action was blocked: no valid accepted verification covers it."""


class ApprovalRequired(ActionRefused):
    """The verification was accepted, but a person has to approve this decision first."""


class CaseChanged(ActionRefused):
    """The case is not the record the verdict judged: verify it again."""


def case_record_digest(case) -> str:
    """The hash of the whole case record, the same for a `Case` and for the dict it was read from."""
    if not isinstance(case, Case):
        case = Case.model_validate(case)
    return digest(case.model_dump(mode="json"))


# Decision values that need a person whatever the verifier says. These are this project's reading of which actions
# are high impact, not legal advice: a deployer sets its own.
HIGH_IMPACT = frozenset({"clear",                 # dismisses a sanctions or watchlist hit
                         "block_and_report",      # refuses the customer and reports
                         "file_sar", "close_alert",   # reports on, or dismisses suspicion about, a customer
                         "refuse_customer", "exit_customer", "decline_onboarding", "offboard_customer",
                         "release_payment", "release_invoice"})   # lets money go on an agent's proposal
# A message to a customer, which is not a verdict: the gate cannot know from the case whether a report was made or an
# investigation is open, and no text check has passed for tipping-off, so every one goes to a person.
CUSTOMER_MESSAGE = "send_customer_message"
# Always a person, whatever the policy file or `ApprovalPolicy.none()` says: a red-team search released most of a
# scam's money past the release rule (docs/HUMAN_APPROVAL.md, "Release").
ALWAYS_HUMAN = frozenset({"release_payment", "release_invoice", CUSTOMER_MESSAGE})
REGIONAL = {"EU": frozenset({"block"}),           # refusing a transaction
            "UK": frozenset({"block"})}
_EU_MEMBERS = "AT BE BG HR CY CZ DE DK EE FI FR GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE".split()
REGION_ALIASES = {**dict.fromkeys(_EU_MEMBERS, "EU"), "EL": "EU", "GB": "UK"}
# Recognised regions with no additions. Anything else (blank, a typo, an unlisted code) gets every addition.
PLAIN_REGIONS = frozenset("US CA AE SA QA BH KW OM JO".split())


@dataclass(frozen=True)
class ApprovalPolicy:
    """Which (domain, decision) pairs need a human. `decisions` apply to every domain; `per_domain` adds pairs;
    `regional` adds decisions for a region (EU member codes mean EU, GB means UK). A region that is missing or
    not recognised gets all regional additions."""
    decisions: frozenset = HIGH_IMPACT
    per_domain: frozenset = frozenset()
    regional: tuple = tuple(sorted(REGIONAL.items()))
    roles: tuple = (("*", frozenset({"approver"})),)     # decision (or "*") -> roles that may approve it
    four_eyes: frozenset = frozenset()                   # decisions that need two different people

    def approver_roles(self, decision: str) -> frozenset:
        roles = dict(self.roles)
        return roles.get(decision, roles.get("*", frozenset()))

    def approvals_needed(self, decision: str) -> int:
        return 2 if decision in self.four_eyes else 1

    @classmethod
    def none(cls) -> "ApprovalPolicy":
        """No human step. An explicit choice for a deployer that has its own."""
        return cls(frozenset(), frozenset(), ())

    @classmethod
    def load(cls, path: str | None = None) -> "ApprovalPolicy":
        """From a JSON file (`path`, else NYAYA_APPROVAL_POLICY): {"decisions": [..], "per_domain": [[domain,
        decision]], "regional": {region: [..]}, "roles": {decision or "*": [role]}, "four_eyes": [decision]}. A key that is left out keeps its default; the default policy
        applies when no file is named. A file that cannot be read is an error, never a weaker policy."""
        path = path or os.environ.get("NYAYA_APPROVAL_POLICY")
        if not path:
            return cls()
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        unknown = set(d) - {"decisions", "per_domain", "regional", "roles", "four_eyes"}
        if unknown:
            raise ValueError(f"unknown keys in approval policy: {sorted(unknown)}")
        base = cls()
        return cls(frozenset(d["decisions"]) if "decisions" in d else base.decisions,
                   frozenset((str(a), str(b)) for a, b in d.get("per_domain", [])),
                   tuple(sorted((k.upper(), frozenset(v)) for k, v in d["regional"].items()))
                   if "regional" in d else base.regional,
                   tuple(sorted(({"*": base.approver_roles("*")} |
                                 {k: frozenset(v) for k, v in d.get("roles", {}).items()}).items())),
                   frozenset(d.get("four_eyes", [])))

    def requires(self, domain: str, decision: str, region: str | None = None) -> bool:
        if decision in ALWAYS_HUMAN or decision in self.decisions or (domain, decision) in self.per_domain or decision in self.four_eyes:
            return True
        code = (region or "").strip().upper()
        code = REGION_ALIASES.get(code, code)
        regional = dict(self.regional)
        if code in regional:
            return decision in regional[code]
        if code in PLAIN_REGIONS:
            return False
        return any(decision in extra for extra in regional.values())


class MemoryUsedStore:
    """Per-process used-ticket set. Prunes expired tickets on every claim."""

    def __init__(self):
        self._exp: dict[str, float] = {}
        self._lock = threading.Lock()

    def _prune(self, now: float) -> None:
        for j in [j for j, e in self._exp.items() if e < now]:
            del self._exp[j]

    def seen(self, jti: str) -> bool:
        return jti in self._exp

    def claim(self, jti: str, exp: float, now: float) -> bool:
        """True if newly claimed; False if the ticket was already used."""
        with self._lock:
            self._prune(now)
            if jti in self._exp:
                return False
            self._exp[jti] = exp
            return True

    def __len__(self) -> int:
        return len(self._exp)


class SqliteUsedStore:
    """Used-ticket store shared by every action host that opens the same database file (single-use across hosts).
    The claim is one atomic INSERT, so two hosts racing for one ticket cannot both win."""

    def __init__(self, path: str):
        self._path = path
        with self._conn() as c:
            c.execute("CREATE TABLE IF NOT EXISTS used (jti TEXT PRIMARY KEY, exp REAL NOT NULL)")

    def _conn(self):
        return sqlite3.connect(self._path, timeout=10, isolation_level=None)

    def seen(self, jti: str) -> bool:
        with self._conn() as c:
            return c.execute("SELECT 1 FROM used WHERE jti=?", (jti,)).fetchone() is not None

    def claim(self, jti: str, exp: float, now: float) -> bool:
        c = self._conn()
        try:
            c.execute("DELETE FROM used WHERE exp < ?", (now,))
            return c.execute("INSERT OR IGNORE INTO used (jti, exp) VALUES (?, ?)", (jti, exp)).rowcount == 1
        finally:
            c.close()

    def __len__(self) -> int:
        with self._conn() as c:
            return c.execute("SELECT COUNT(*) FROM used").fetchone()[0]


def _person(name: str) -> str:
    """A typed name as compared: letters and digits only, any case."""
    return "".join(c for c in unicodedata.normalize("NFKC", str(name)).casefold() if c.isalnum())


def _claude_check(text: str) -> dict:
    # by name: a tree without the module (the public export) gets "not_checked" from `_checked`, not an import error
    return importlib.import_module(".narrative.tipping_judge", __package__).check_message(text)


def _checked(check, text: str) -> dict:
    """What the tipping-off check said, for the approver to read. Anything but a clear answer is "not_checked"."""
    try:
        got = check(text) if check else None
        status, reason, model = got["status"], str(got["reason"]), str(got["model"])
        if status in ("flagged", "not_flagged"):
            return {"status": status, "reason": reason, "model": model}
        return {"status": "not_checked", "reason": reason, "model": model}
    except Exception:
        return {"status": "not_checked", "reason": "no tipping-off check ran", "model": ""}


def written_text_needs_person(domain: str, decision: str, case) -> bool:
    """A card `allow` whose record holds text that code has not read needs a person, whatever the approval policy says: an
    accepted `allow` says the record's fields support it, not that nothing written on the record stands against it. Not
    counted: a single unbroken word or status code."""
    if domain != "fraud" or decision != "allow":
        return False
    return unread_text(case if isinstance(case, Case) else Case.model_validate(case))


class ActionGate:
    def __init__(self, secret: bytes | str | None = None, ttl_s: float = 900.0, clock=time.time,
                 store=None, audience: str | None = None, approval_policy: ApprovalPolicy | None = None,
                 region: str | None = None, audit_log=None, approval_ttl_s: float = 86400.0,
                 authenticator: ApproverAuthenticator | None = None, unverified_approvers: bool | None = None,
                 current_case=None, message_check=_claude_check):
        """`current_case(case_id)` returns the case as the action host's system of record has it now.
        `message_check(text)` is the tipping-off check for whoever approves a customer message; the default sends
        the text to Claude through `claude -p`. None turns it off (the warning is then "not_checked")."""
        self.message_check = message_check
        self._warnings: dict[str, dict] = {}      # by ticket id: what this host's approver was shown, never in a ticket
        self.current_case = current_case
        s = secret if secret is not None else os.environ.get("NYAYA_GATE_SECRET")
        if not s:
            warnings.warn("ActionGate has no secret (set NYAYA_GATE_SECRET or pass secret=): a random per-process "
                          "key is used, so tickets are rejected by every other host and after a restart",
                          RuntimeWarning, stacklevel=2)
        self._key = (s.encode() if isinstance(s, str) else s) or secrets.token_bytes(32)
        self.ttl_s = ttl_s
        self._clock = clock
        self.audience = audience
        self._store = store if store is not None else MemoryUsedStore()
        self.policy = approval_policy if approval_policy is not None else ApprovalPolicy.load()
        # set by the operator, never read from the case: the agent supplies the case
        self.region = region if region is not None else os.environ.get("NYAYA_REGION")
        self.audit_log = audit_log
        self.approval_ttl_s = approval_ttl_s
        self.authenticator = authenticator if authenticator is not None else ApproverAuthenticator.load()
        allowed = (os.environ.get("NYAYA_UNVERIFIED_APPROVERS") == "1" if unverified_approvers is None
                   else unverified_approvers)
        self.unverified_approvers = bool(allowed) and self.authenticator is None   # never alongside real ones

    # ----- issuing (verifier host) -----------------------------------------------------------
    def _sign(self, body: str) -> str:
        return hmac.new(self._key, body.encode(), hashlib.sha256).hexdigest()

    def issue(self, verification, case, params: dict | None = None, audience: str | None = None,
              requested_by: str | None = None) -> str | None:
        """A ticket for an accepted verification, else None. One whose only shortfall is that the written reasons were
        not read also gets a ticket, which no policy lets run without a person's approval. `params` binds the action's parameters;
        `audience` binds the ticket to one action host (defaults to this gate's audience). `requested_by` is the
        identity of the agent or person asking for the action, set by the host: they cannot approve it."""
        unread = verification.written_unread
        if not (verification.accepted or unread):
            return None
        judged = verification.case_digest
        if judged is None or case_record_digest(case) != judged:
            raise CaseChanged(f"case {case.id} is not the record this verdict judged; verify it again")
        a = verification.argument
        payload = {"case_id": case.id, "domain": verification.trace.domain,
                   "decision": a.nigamana.decision, "case_digest": judged,
                   "argument_digest": digest(a.model_dump(mode="json")), "exp": self._clock() + self.ttl_s,
                   "jti": secrets.token_hex(8)}
        if (ref := subject_reference(case.meta)) is not None:    # so an approval is filed under the subject even if first
            payload["subject_ref"] = ref
        if unread:
            payload["judged_sha256"] = reading_digest(case if isinstance(case, Case) else Case.model_validate(case), a)
        if params is not None:
            payload["params_digest"] = digest(params)
        if (unread or self.policy.requires(payload["domain"], payload["decision"], self.region)
                or written_text_needs_person(payload["domain"], payload["decision"], case)):
            payload["approval"] = True
            payload["exp"] = self._clock() + max(self.ttl_s, self.approval_ttl_s)    # a person has to get to it
        if requested_by:
            payload["requested_by"] = str(requested_by)
        aud = audience if audience is not None else self.audience
        if aud:
            payload["aud"] = aud
        body = base64.urlsafe_b64encode(json.dumps(payload, sort_keys=True).encode()).decode()
        return f"{body}.{self._sign(body)}"

    def issue_message(self, case, text: str, requested_by: str | None = None) -> str:
        """A ticket for sending exactly `text` to the customer of this case. It always needs a person's approval;
        no policy can remove that. Every request is written to the audit log, so rewording shows. The ticket carries
        nothing about the tipping-off check: whoever asks for a message must not learn how it reads."""
        if self.audit_log is None:
            raise ActionRefused("a customer message needs an audit log: pass audit_log= to ActionGate")
        if not isinstance(case, Case):
            case = Case.model_validate(case)
        payload = {"case_id": case.id, "domain": case.domain, "decision": CUSTOMER_MESSAGE,
                   "case_digest": case_record_digest(case), "argument_digest": digest({"text": text}),
                   "params_digest": digest({"text": text}), "approval": True,
                   "exp": self._clock() + max(self.ttl_s, self.approval_ttl_s), "jti": secrets.token_hex(8)}
        if (ref := subject_reference(case.meta)) is not None:
            payload["subject_ref"] = ref
        if requested_by:
            payload["requested_by"] = str(requested_by)
        if self.audience:
            payload["aud"] = self.audience
        body = base64.urlsafe_b64encode(json.dumps(payload, sort_keys=True).encode()).decode()
        self._record(payload, "message_requested", "", None, False)
        return f"{body}.{self._sign(body)}"

    def message_warning(self, ticket: str, text: str) -> dict:
        """What to show the approver beside `text`: {"status": "flagged" | "not_flagged" | "not_checked", "reason",
        "model"}. A warning only: no status releases a message or takes the place of the approval. For the reviewer's
        host; like `approve`, never expose it to the agent."""
        p = self._ticket(ticket)
        if p["decision"] != CUSTOMER_MESSAGE:
            raise ActionRefused("this ticket is not for a customer message")
        if digest({"text": text}) != p["params_digest"]:
            raise ActionRefused("this is not the text the ticket was issued for")
        if p["jti"] not in self._warnings:
            self._warnings[p["jti"]] = _checked(self.message_check, text)
        return dict(self._warnings[p["jti"]])

    def authorize_message(self, ticket: str | None, case_id: str, text: str, approval: str | None = None,
                          case=None) -> dict:
        """For the action host, before it sends: the approved text, on the unchanged case, once."""
        return self.authorize(ticket, case_id, CUSTOMER_MESSAGE, params={"text": text}, require_params=True,
                              approval=approval, case=case)

    # ----- human approval (reviewer's host) ---------------------------------------------------
    def _read(self, token: str, domain_sep: str = "") -> dict:
        body, sig = token.rsplit(".", 1)
        if not hmac.compare_digest(sig, self._sign(domain_sep + body)):
            raise ValueError("bad signature")
        return json.loads(base64.urlsafe_b64decode(body.encode()))

    def _ticket(self, ticket: str) -> dict:
        try:
            p = self._read(ticket)
        except Exception as e:
            raise ActionRefused(f"invalid verification ticket: {e}") from e
        if p["exp"] < self._clock():
            raise ActionRefused("verification ticket expired; verify again")
        return p

    def requires_approval(self, ticket: str) -> bool:
        p = self._ticket(ticket)
        return bool(p.get("approval")) or self.policy.requires(p["domain"], p["decision"], self.region)

    def _who(self, ticket: str, approver: str | None, token: str | None) -> tuple[Approver, bool]:
        if self.authenticator is not None:
            if approver:
                raise ActionRefused("the approver's identity comes from their token; do not pass a name")
            if not token:
                raise ActionRefused("this decision needs the approver's own token")
            try:
                return self.authenticator.authenticate(token, hashlib.sha256(ticket.encode()).hexdigest()), True
            except AuthenticationFailed as e:
                raise ActionRefused(str(e)) from e
        if not self.unverified_approvers:
            raise ActionRefused("approvals need authenticated approvers: configure NYAYA_APPROVERS (or "
                                "authenticator=). To record unverified names instead, set "
                                "NYAYA_UNVERIFIED_APPROVERS=1")
        name = str(approver or "").strip()
        if not name:
            raise ValueError("a human review needs the reviewer's identity and a reason")
        return Approver(name.casefold(), "unverified", frozenset(), name, ""), False

    def _review(self, ticket: str, approver: str | None, token: str | None, reason: str,
                outcome: str) -> tuple[dict, Approver, bool]:
        p = self._ticket(ticket)
        if not str(reason or "").strip():
            raise ValueError("a human review needs the reviewer's identity and a reason")
        if self.audit_log is None:
            raise ActionRefused("human approval needs an audit log: pass audit_log= to ActionGate")
        if self._store.seen(p["jti"]):
            raise ActionRefused("verification ticket already used")
        try:
            who, authenticated = self._who(ticket, approver, token)
        except ActionRefused as e:
            self._record(p, "human_approval_refused", reason, None, False, str(e))
            raise
        if authenticated:
            needed = self.policy.approver_roles(p["decision"])
            if not who.roles & needed:
                self._refuse(p, reason, who, authenticated,
                             f"{who.name} has none of the roles that may decide {p['decision']}: {sorted(needed)}")
        return p, who, authenticated

    def _record(self, p: dict, kind: str, reason: str, who: Approver | None, authenticated: bool,
                refusal: str | None = None) -> str:
        rec = {"kind": kind, "recorded_at": _utcnow(), "case_id": p["case_id"], "domain": p["domain"],
               "decision": p["decision"], "reviewer": who.name if who else "(not authenticated)",
               "reason": str(reason).strip()[:4000], "authenticated": authenticated, "ticket": p["jti"],
               "case_digest": p["case_digest"], "argument_digest": p["argument_digest"],
               "requested_by": p.get("requested_by")}
        if who and authenticated:
            rec |= {"reviewer_subject": who.subject, "reviewer_issuer": who.issuer,
                    "reviewer_roles": sorted(who.roles), "token_id": who.token_id}
        if p.get("subject_ref"):
            rec["subject_ref"] = p["subject_ref"]
        if who and kind == "human_approval" and p.get("judged_sha256"):
            # what was approved, not a claim that the approver's screen showed them the text
            rec["approved_unread_text"] = {"judged_sha256": p["judged_sha256"]}
        if p["decision"] == CUSTOMER_MESSAGE and kind != "message_requested":     # what the approver was shown
            seen = self._warnings.get(p["jti"], {"status": "not_asked", "model": ""})
            rec["message_check"] = {k: seen[k] for k in ("status", "model")}
        if refusal:
            rec["refusal"] = refusal[:500]
        return self.audit_log.append(rec)["hash"]

    def _refuse(self, p: dict, reason: str, who: Approver, authenticated: bool, why: str):
        self._record(p, "human_approval_refused", reason, who, authenticated, why)
        raise ActionRefused(why)

    def approvals(self, ticket: str, approval: str | None) -> tuple[int, int]:
        """(approvals held, approvals needed) for this ticket."""
        p = self._ticket(ticket)
        return (len(self._approval(ticket, approval)["approvers"]) if approval else 0,
                self.policy.approvals_needed(p["decision"]))

    def _approval(self, ticket: str, approval: str) -> dict:
        try:
            a = self._read(approval, "approval:")
            if a["ticket"] != digest(ticket) or a["exp"] < self._clock():
                raise ValueError("it is for another ticket or has expired")
        except Exception as e:
            raise ApprovalRequired(f"invalid human approval: {e}") from e
        return a

    def approve(self, ticket: str, approver: str | None = None, reason: str = "", *, token: str | None = None,
                previous: str | None = None) -> str:
        """Record an approval in the audit log and return a signed approval for this ticket only.

        `token` is the approver's own signed token (`approver` is only used when unverified approvers are allowed).
        Where four eyes are required, pass the first approval as `previous` to add the second. Never expose this to
        the agent."""
        p, who, authenticated = self._review(ticket, approver, token, reason, "human_approval")
        held = self._approval(ticket, previous)["approvers"] if previous else []
        requester = str(p.get("requested_by") or "")
        # "agent:r.haddad" or "user: r.haddad" still names r.haddad; a dot or a space added to a name is the same name
        requesters = {_person(part) for part in (requester, *requester.split(":"))} - {""}
        if requesters & {_person(n) for n in (*who.aliases, who.subject, who.name)}:
            self._refuse(p, reason, who, authenticated, "self-approval: the requester cannot approve their own action")
        if any((h["issuer"], h["subject"]) == who.key or not authenticated and _person(h["subject"]) == _person(who.subject)
               for h in held):
            self._refuse(p, reason, who, authenticated, "four eyes: this person has already approved")
        if any(h["issuer"] != who.issuer for h in held):
            self._refuse(p, reason, who, authenticated,
                         "four eyes: both approvers must come from the same identity provider, so that one person "
                         "with two accounts cannot count twice")
        audit_hash = self._record(p, "human_approval", reason, who, authenticated)
        held = [*held, {"issuer": who.issuer, "subject": who.subject, "name": who.name, "token_id": who.token_id,
                        "authenticated": authenticated, "audit_hash": audit_hash}]
        body = base64.urlsafe_b64encode(json.dumps(
            {"ticket": digest(ticket), "approvers": held, "exp": p["exp"]}, sort_keys=True).encode()).decode()
        return f"{body}.{self._sign('approval:' + body)}"

    def reject(self, ticket: str, approver: str | None = None, reason: str = "", *, token: str | None = None) -> None:
        """The reviewer says no: recorded, and the ticket can no longer be used."""
        p, who, authenticated = self._review(ticket, approver, token, reason, "human_rejection")
        self._record(p, "human_rejection", reason, who, authenticated)
        self._store.claim(p["jti"], p["exp"], self._clock())

    # ----- checking (action host) ------------------------------------------------------------
    def authorize(self, ticket: str | None, case_id: str, decision: str, consume: bool = True,
                  params: dict | None = None, require_params: bool = False, approval: str | None = None,
                  case=None) -> dict:
        """`params`: the parameters the action is about to run with. If the ticket carries a parameter digest they
        must match; with `require_params` a ticket without a digest is refused too. `case`: the case as it stands
        now, from the system of record (not from the agent). Where `current_case` is configured it is always asked,
        and a `case=` passed too must agree with it."""
        if not ticket:
            raise ActionRefused(f"no verification ticket: case {case_id} must be accepted by verify_decision first")
        try:
            body, sig = ticket.rsplit(".", 1)
            if not hmac.compare_digest(sig, self._sign(body)):
                raise ValueError("bad signature")
            p = json.loads(base64.urlsafe_b64decode(body.encode()))
        except Exception as e:
            raise ActionRefused(f"invalid verification ticket: {e}") from e
        now = self._clock()
        if p["exp"] < now:
            raise ActionRefused("verification ticket expired; verify again")
        if p.get("aud") and p["aud"] != self.audience:
            raise ActionRefused(f"ticket was issued for action host {p['aud']!r}, not {self.audience!r}")
        if p["case_id"] != case_id or p["decision"] != decision:
            raise ActionRefused(f"ticket covers {p['case_id']}/{p['decision']}, not {case_id}/{decision}")
        if "params_digest" in p:
            if params is None or digest(params) != p["params_digest"]:
                raise ActionRefused("ticket binds different action parameters (payee, amount, content) than the call")
        elif require_params:
            raise ActionRefused("ticket does not bind the action's parameters; re-issue it with params")
        self._check_unchanged(p, case)
        if p.get("approval") or self.policy.requires(p["domain"], p["decision"], self.region):
            if not approval:
                raise ApprovalRequired(f"{decision} on case {case_id} is verified and ready for human approval; "
                                       "it needs a reviewer's approval before it can run")
            held = self._approval(ticket, approval)["approvers"]
            needed = self.policy.approvals_needed(p["decision"])
            if len({(h["issuer"], h["subject"]) for h in held}) < needed:
                raise ApprovalRequired(f"{decision} on case {case_id} has {len(held)} of {needed} approvals")
            if not self.unverified_approvers and not all(h["authenticated"] for h in held):
                raise ApprovalRequired("invalid human approval: the approver was not authenticated")
            if self.authenticator is not None and any(
                    self.authenticator.revoked(h["subject"], h.get("token_id", "")) for h in held):
                raise ApprovalRequired("invalid human approval: it was given with a revoked identity or token")
            p = {**p, "approver": ", ".join(h["name"] for h in held), "approvers": held,
                 "approval_audit_hash": held[-1]["audit_hash"]}
        if consume:
            if not self._store.claim(p["jti"], p["exp"], now):
                raise ActionRefused("verification ticket already used")
        elif self._store.seen(p["jti"]):
            raise ActionRefused("verification ticket already used")
        return p

    def _check_unchanged(self, p: dict, case) -> None:
        """The host's own record decides where `current_case` is configured; a `case=` passed as well has to agree with
        it, so a wrapper that forwards a caller's copy cannot stand in for the record."""
        case_id = p["case_id"]
        try:
            records = [] if case is None else [case]
            if self.current_case is not None:
                records.append(self.current_case(case_id))
            now = [None if r is None else case_record_digest(r) for r in records]
        except Exception as e:
            raise ActionRefused(f"cannot read case {case_id} to check it is unchanged ({type(e).__name__}); "
                                "nothing ran") from e
        if not now or None in now:
            raise ActionRefused(f"cannot check that case {case_id} is unchanged since the verdict: pass case= or "
                                "configure ActionGate(current_case=...)")
        if any(d != p["case_digest"] for d in now):
            raise CaseChanged(f"case {case_id} changed after the verdict; verify it again")

    def guard(self, fn):
        """Wrap `fn(case_id, decision, *args, ticket=..., approval=..., **kw)`. Refuses without a matching ticket, and
        the ticket must bind exactly the arguments the call passes (when it passes any). The current case comes from
        `case=` or `current_case`; `case` is not passed on to `fn`."""
        @functools.wraps(fn)
        def wrapped(case_id: str, decision: str, *args, ticket: str | None = None, approval: str | None = None,
                    case=None, **kw):
            params = {"args": list(args), "kwargs": kw}
            self.authorize(ticket, case_id, decision, params=params, require_params=bool(args or kw),
                           approval=approval, case=case)
            return fn(case_id, decision, *args, **kw)
        return wrapped
