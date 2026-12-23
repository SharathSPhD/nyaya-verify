"""Plain-language account of one decision, from its audit records (docs/EXPLANATION.md).

Two documents that share no code path for their content:

* **staff** — confidential: what was decided, on which facts and rules, what the verifier found, who approved it.
* **customer** — built only from wording that a compliance officer has released, plus the decision date and how to
  challenge it. Nothing from the case, the rules, the findings or the reviewers goes into it, because saying that a
  report, an analysis or an alert exists can be a tipping-off offence (EU AMLR Art. 73). Without released wording there
  is no customer document.
"""
from __future__ import annotations

import json
import re

from .audit import digest
from .core.model import Case
from .gate import ApprovalPolicy

DECISION_WORDING = ("fraud",)          # domains where one released sentence per decision is enough; all others need it per case
# A report made, or one being considered: the customer is told nothing about the decision (AMLR Art. 73(1)). By name, so
# that a custom pack's "raise_str" or "escalate_mlro" counts too.
_REPORTING = re.compile(r"sar|(?<![a-z])(?:str|ctr|nca|file)(?![a-z])|str_|_str|filing|report|disclos|exit|mlro|fiu|goaml|suspic", re.I)
# a net for slips in released wording, not a substitute for the officer's reading; English only
_FORBIDDEN = re.compile(r"report|suspicio|suspect|launder|terroris|\bfiu\b|\bsar\b|\bstr\b|financial intelligence|"
                        r"monitor|alert|screen|investigat|analys|sanction|s\.\s*a\.\s*r|\bsars\b|\baml\b|police|authorit|"
                        r"law enforcement|flag|\bmule|disclos|complian", re.I)
_OPS = {"eq": "is", "ne": "is not", "lt": "is below", "lte": "is at most", "le": "is at most", "gt": "is above",
        "gte": "is at least", "ge": "is at least", "in": "is one of", "not_in": "is not one of"}
_VERDICTS = {"accept": "the verifier accepted the reasoning", "reject": "the verifier REJECTED the reasoning",
             "escalate": "the verifier passed it to a person",
             "checked_text_unread": "the facts checked out; the written reasons were not read, so they still need a reader"}
_APPROVALS = {"human_approval": "Approved", "human_rejection": "Rejected", "human_approval_refused": "An approval was refused"}
NOT_CONFIGURED = "No way to challenge this decision has been configured."


class NoCustomerExplanation(ValueError):
    """Nothing may be given to the customer. The reason is for staff only."""


def _decision_record(records: list[dict]) -> dict:
    checks = [r for r in records if "kind" not in r and "verdict" in r]
    if not checks:
        raise KeyError("no verification is recorded for this case")
    return checks[-1]


def _words(condition: dict) -> str:
    return f"{condition.get('attr')} {_OPS.get(condition.get('op'), condition.get('op'))} {condition.get('value')}"


def _line(text) -> str:
    # record text must not be able to start a new line of the document, nor draw one with markup when it is rendered
    return " ".join(str(text).split()).replace("<", "&lt;")


def staff(records: list[dict], case: dict | None = None, challenge: str | None = None) -> str:
    """`records`: every audit record of the case, oldest first. `case`: the case as submitted, to show the values; it
    is used only if it is exactly the one the record was made from."""
    rec = _decision_record(records)
    out = ["# Decision explanation (CONFIDENTIAL: for staff and authorities, never for the customer)", ""]
    if rec.get("erased"):
        out += ["The personal details of this record were erased under the retention policy.", ""]
    out += ["## What was decided", "",
            f"- Case {_line(rec['case_id'])}, {rec['domain']}, decided as of {rec['decision_time']}; checked {rec['recorded_at']}.",
            f"- Proposed by the agent: **{_line(rec['agent_decision'])}**, on the claim that {_line(rec['thesis']['subject'])}: "
            f"{_line(rec['thesis']['predicate'])} = {_line(rec['thesis']['value'])}.",
            f"- Check: {_VERDICTS.get(rec.get('outcome'), _VERDICTS.get(rec['verdict'], rec['verdict']))}."]
    if read := rec.get("text_reading"):
        out.append(f"- The written reasons were read by a {_line(read['kind'])}: {_line(read['reader'])}.")
    if len([r for r in records if "kind" not in r and "verdict" in r]) > 1:
        out.append("- The case was checked more than once; this is the latest check.")
    out += ["", "## Facts relied on", ""]
    facts = None
    source = (rec.get("payload") or {}).get("case")
    if case is not None:
        source = Case.model_validate(case).model_dump(mode="json")
        if digest(source) != rec["case_digest"]:
            raise ValueError("this case file is not the one the decision was made on (digest differs)")
    if source:
        cited = set(rec["evidence_cited"])
        facts = [f"- {_line(k)} = {_line(v)} (evidence {_line(e['id'])}, from {_line(e['source'])}, observed {e['observed_at']})"
                 for e in source["evidence"] if e["id"] in cited for k, v in e["facts"].items()]
    if facts is None:
        out.append(f"- Evidence {', '.join(map(_line, rec['evidence_cited'])) or 'none'}. The log holds no values; give the "
                   "case file to show them.")
    else:
        out += facts or ["- none"]
    out += ["", "## Rules relied on", ""]
    for r in rec["rules_cited"]:
        when = " and ".join(_words(c) for c in r["conditions"] or [])
        state = ("" if r["in_force_at_decision"] else " **Not in force on the decision date.**") if r["found"] else \
            " **Not found in the rule pack.**"
        out.append(f"- {_line(r['rule_id'])} version {r['version']}" + (f": applies when {_line(when)}." if when else ".") + state)
    out += [] if rec["rules_cited"] else ["- none"]
    out += ["", "## What the check found", ""]
    out += [f"- {_line(f['message'])} ({f['severity']})" for f in rec["findings"]] or ["- no problem found"]
    out += ["", "## Who approved it", ""]
    people = []
    for r in records:
        if r.get("kind") in _APPROVALS:
            who = (f"{_line(r.get('reviewer'))} (signed in; roles {', '.join(r.get('reviewer_roles') or []) or 'none'})"
                   if r.get("authenticated") else f"{_line(r.get('reviewer'))} (identity NOT checked)")
            people.append(f"- {_APPROVALS[r['kind']]}: {_line(r['decision'])}, by {who}, {r['recorded_at']}. "
                          f"Reason given: {_line(r.get('reason'))}")
    out += people or ["- No approval or rejection by a person is recorded."]
    out += ["", "## How to challenge it", "", challenge or NOT_CONFIGURED, "", "## Record", "",
            f"- Rule pack {rec['pack']['name']} ({rec['pack']['digest'][:12]}), engine {rec['engine_version']}."]
    if rec.get("hash"):
        out.append(f"- Audit chain record {rec['hash'][:16]}.")
    return "\n".join(out) + "\n"


def unreadable(log) -> str | None:
    """Why this log cannot be explained from: a report sealed under keys this process lacks would be missed."""
    raw = log.read_raw()
    ok = log.vault.links(raw)[2] if log.vault else not any("sealed" in r for r in raw)
    return None if ok else ("the log holds sealed records and no retention store, or one that did not seal them, is set: "
                            "set NYAYA_RETENTION_DIR to the store that did, or a report could be missed")


def of_same_subject(log, case_id: str) -> list[dict]:
    """Every record tied to this case by a subject: under any case id, in the clear or sealed, directly or through a
    case that names two subjects. Over-linking only costs the specific sentence."""
    raw = log.read_raw()
    if log.vault:
        tags, edges, _ = log.vault.links(raw)
        cases = {log.vault.case_ref(case_id)}
    else:
        tags = [(str(r.get("case_id", "")), {r["subject_ref"]} if r.get("subject_ref") else set()) for r in raw]
        edges, cases = [], {case_id}
    edges = edges + [(c, k) for c, keys in tags for k in keys]
    keys: set = set()
    size = -1
    while size != len(cases) + len(keys):
        size = len(cases) + len(keys)
        for c, k in edges:
            if c in cases or k in keys:
                cases.add(c)
                keys.add(k)
    picked = [r for r, (c, named) in zip(raw, tags) if c in cases or named & keys]
    return [log.vault.open(r) for r in picked] if log.vault else picked


def load_notices(path: str) -> dict:
    """`{"released_by": .., "released_on": .., "challenge": .., "standard": .., "decisions": {domain: {decision: text}},
    "cases": {case_id: {"decision": .., "text": .., "taken": true}}}`."""
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    if set(d) - {"released_by", "released_on", "challenge", "standard", "decisions", "cases"}:
        raise ValueError("unknown keys in the notices file")
    return d


def _reporting(rec: dict) -> bool:
    """A report is made or may be under consideration, or we cannot tell."""
    if rec.get("erased"):
        return True
    named = [rec.get("agent_decision"), rec.get("decision")]
    thesis = rec.get("thesis") or {}
    if "verdict" in rec and "kind" not in rec and not rec.get("agent_decision"):
        return True                             # the proposal could not be read; it may have been a report
    return any(_REPORTING.search(str(d)) for d in named if d) or (
        thesis.get("predicate") == "suspicion" and thesis.get("value") == "suspicious")


def _taken(records: list[dict], rec: dict, policy: ApprovalPolicy, region: str | None) -> bool:
    """An accepted proposal is not yet a decision: where a person has to approve it, their approval must be recorded."""
    decision = rec["agent_decision"]
    if not policy.requires(rec["domain"], decision, region):
        return True
    approvers = {r.get("reviewer_subject") for r in records if r.get("kind") == "human_approval" and r.get("authenticated")
                 and r.get("decision") == decision and r.get("argument_digest") == rec.get("argument_digest")}
    return len(approvers) >= policy.approvals_needed(decision)


def _released(records, rec, notices, case_id, related, policy, region) -> str:
    """The released sentence for this decision, or :class:`NoCustomerExplanation` with the reason (for staff)."""
    if any(_reporting(r) for r in [*records, *related]):
        raise NoCustomerExplanation("a report is made or may be under consideration for this case or subject, or a record "
                                    "cannot be read: say nothing about the decision, and have compliance handle it by hand")
    if rec["verdict"] != "accept" or any(r.get("kind") == "human_rejection" for r in records):
        raise NoCustomerExplanation("the decision was not accepted, so there is no final decision to explain")
    decision = rec["agent_decision"]
    own = (notices.get("cases") or {}).get(case_id)
    if own is not None:
        if own.get("decision") != decision:
            raise NoCustomerExplanation("the released wording for this case is for another decision")
        text, stated = own.get("text"), own.get("taken") is True
    elif all(r["domain"] in DECISION_WORDING for r in records if "kind" not in r and "verdict" in r):
        text, stated = ((notices.get("decisions") or {}).get(rec["domain"]) or {}).get(decision), False
    else:
        raise NoCustomerExplanation(f"a {rec['domain']} decision needs wording released for this case")
    if not (stated or _taken(records, rec, policy, region)):
        raise NoCustomerExplanation("this decision needs a person's approval and none is recorded; if it was taken another "
                                    'way, the case release must say "taken": true')
    if not str(text or "").strip():
        raise NoCustomerExplanation("no wording is released for this decision")
    return text


def _document(rec: dict, text: str, notices: dict) -> str:
    for piece in (text, notices["challenge"]):
        if hit := _FORBIDDEN.search(piece):
            raise NoCustomerExplanation(f"the released wording contains {hit.group(0)!r}, which could tip the customer off")
    return "\n".join(["# About your account", "", f"Date: {rec['decision_time'][:10]}", "", text.strip(), "",
                      "## If you disagree", "", notices["challenge"].strip()]) + "\n"


def customer(records: list[dict], notices: dict, case_id: str, related: list[dict] = (), *,
             policy: ApprovalPolicy | None = None, region: str | None = None) -> tuple[str, str | None]:
    """(document, why it is only the standard one). `related`: the records of the same subject under any case.

    Whatever stands in the way of the specific sentence, the customer gets the same released `standard` notice, so that
    what they receive does not depend on whether a report exists. It is required, so that no document is never the signal.
    """
    rec = _decision_record(records)
    if not all(str(notices.get(k) or "").strip() for k in ("released_by", "released_on", "challenge", "standard")):
        raise NoCustomerExplanation("the notices need released_by, released_on, challenge and standard")
    standard = _document(rec, notices["standard"], notices)     # checked every time: a bad one must not show only on refusals
    try:
        text = _released(records, rec, notices, case_id, list(related), policy or ApprovalPolicy.load(), region)
        return _document(rec, text, notices), None
    except NoCustomerExplanation as e:
        return standard, str(e)
