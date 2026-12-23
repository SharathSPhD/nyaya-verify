"""Shadow pilot: watch a bank's own agent or alert feed, block nothing, report once (docs/SHADOW_PILOT.md).

    pilot = ShadowPilot.start("pilot", days=30)
    pilot = ShadowPilot("pilot")
    pilot.observe(case, output=agent_reply, adapter="openai-tools", decision="file_sar")   # returns nothing, never raises
    pilot.decided(case_id, "close_alert")                                                # the bank's decision, later
    pilot.report()

`observe` verifies and writes down what the verifier would have said; nothing is returned to the caller, so no flow can
branch on it. The pilot directory holds, per case: its id, times, the verdict, the proposed and the bank's decision, and
which rules could be judged from which facts. No fact values, names or agent text are stored. Nothing is sent anywhere.

It is a working file for the pilot, not your record of any decision: `erase` removes a case or a subject
(`meta.subject_ref`), and `purge` removes everything once `keep_days` after the end have passed.
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import ValidationError

from . import rule_audit
from .adapters import frameworks as _frameworks  # noqa: F401  registers "json"
from .adapters.base import AgentOutput, get_adapter
from .builtin import builtin_features
from .core.verifier import Verifier
from .evaluation.stats import wilson
from .gate import ApprovalPolicy
from .sdk import Nyaya
from .synth.gold import build_gold

OUTCOMES = ("accepted", "held", "refused")      # accept / repair or escalate / reject
MONTH = 30.0
WORKED = (0.1, 0.25, 0.5)          # shares of the queue at which the orderings are compared
REACH = 0.9                        # and the share of the queue needed to reach this much of what you filed

ID = re.compile(r"[A-Za-z0-9_.:#/-]{1,128}")        # ids and references are tokens, never sentences
REF_LENGTH = 64

try:
    import fcntl
except ImportError:      # no file locks: one writing process only
    fcntl = None


def _token(value, limit: int = 128) -> str | None:
    """`value` as a string if it is an id or a pseudonym (no spaces, not too long), else None: it is not written."""
    if isinstance(value, bool) or not isinstance(value, str | int):
        return None
    text = str(value)
    return text if len(text) <= limit and ID.fullmatch(text) else None


def _now() -> datetime:
    return datetime.now(UTC)


def _rate(k: int, n: int) -> list[float] | None:
    return [round(k / n, 4), *(round(x, 4) for x in wilson(k, n))] if n else None


class ShadowPilot:
    def __init__(self, directory: str | Path, nyaya: Nyaya | None = None, clock=_now):
        self.dir = Path(directory)
        conf = json.loads((self.dir / "pilot.json").read_text())      # a pilot must have been started
        self.began = datetime.fromisoformat(conf["started"])
        self.ends = self.began + timedelta(days=conf["days"])
        self.days, self.keep_days = conf["days"], conf["keep_days"]
        self.packs = conf.get("packs", {})
        self.nyaya = nyaya or Nyaya()
        for name, path in self.packs.items():
            self.nyaya.register(name, path)
        self.log = self.dir / "observations.jsonl"
        self.clock = clock
        self.store = builtin_features()
        self._lock = threading.Lock()

    @classmethod
    def start(cls, directory: str | Path, days: int = 30, packs: dict[str, str] | None = None, clock=_now,
              keep_days: int = 90, **kw) -> ShadowPilot:
        d = Path(directory)
        if days < 1 or keep_days < 0:
            raise ValueError("a pilot needs at least one day, and keep_days cannot be negative")
        if (d / "pilot.json").exists():                      # never restart over a running pilot
            raise FileExistsError(f"a pilot already runs in {d}")
        d.mkdir(parents=True, exist_ok=True)
        os.chmod(d, 0o700)                                  # case ids are in here
        conf = {"started": clock().isoformat(), "days": days, "keep_days": keep_days,
                "packs": {k: str(Path(v).resolve()) if Path(v).exists() else v for k, v in (packs or {}).items()}}
        with (d / "pilot.json").open("x") as f:
            json.dump(conf, f)
        return cls(d, clock=clock, **kw)

    @contextmanager
    def _locked(self):
        """One writer at a time, across threads and processes, so that a rewrite cannot lose an appended line."""
        with self._lock, (self.dir / "lock").open("a") as lock:
            if fcntl:
                fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def _write(self, row: dict) -> None:
        with self._locked(), self.log.open("a", encoding="utf-8") as f:
            os.chmod(self.log, 0o600)
            f.write(json.dumps(row) + "\n")

    # ----- feed ---------------------------------------------------------------------------
    def observe(self, case: dict, output=None, adapter: str | None = None, decision: str | None = None,
                score: float | None = None) -> None:
        """`score`: your model's ranking of the case, higher meaning look at it first. `case`: a case or a record. `output`: what your agent proposed; without it the pack's own rules decide, or
        the case is held. `decision`: what you decided, if already known. Never raises: a case that cannot be read is
        counted as such."""
        self.record(case, output, adapter, decision, score)

    def record(self, case: dict, output=None, adapter: str | None = None, decision: str | None = None,
               score: float | None = None) -> dict | None:
        """`observe` for the pilot's own server: the row as written, or None if nothing was. Holds the verdict, so it
        never goes to the agent."""
        domain = case_id = None                              # what is known if the case cannot be read
        try:
            now = self.clock()
            if not self.began <= now < self.ends:
                self._write({"kind": "outside_period", "at": now.isoformat()})
                return None
            raw = case if isinstance(case, dict) else case.model_dump(mode="json")
            case_id = _token(raw.get("id"))
            pack = self.nyaya.pack(raw["domain"])
            domain = raw["domain"]
            c = rule_audit.to_case(raw, pack, self.store)
            if case_id is None:
                raise ValueError("a case id is a token of up to 128 characters, without spaces")
            row = {"kind": "case", "at": now.isoformat(), "domain": domain, "id": case_id, "pack": pack_digest(pack),
                   "subject_ref": _token(c.meta.get("subject_ref"), REF_LENGTH),
                   "basis": "rules" if output is None else "agent", "case_digest": case_digest(c),
                   "rules": rule_audit.observe(c, pack, Verifier(pack))}
            if output is None:
                gold = build_gold(c, pack)
                v = self.nyaya.verify_argument(domain, c, gold) if gold else None
            else:
                v = self.nyaya.verify(domain, c, output, adapter, unreadable_escalates=True)
            row["outcome"] = ("held" if v is None else "accepted" if v.accepted else
                              "refused" if v.verdict == "reject" else "held")
            said = v.argument.nigamana.decision if v is not None else None
            row["proposed"] = said if said is None or said in _decisions(pack) else "other"      # never agent text
            row["faults"] = sorted({f.subtype for f in v.trace.findings if f.severity == "fault"}) if v else ["no_rule_holds"]
            if decision is not None:
                row["decision"] = _word(decision, _decisions(pack))
            if isinstance(score, int | float) and math.isfinite(score):
                row["score"] = float(score)
            self._write(row)
            return row
        except Exception as e:  # noqa: BLE001  shadow mode: the bank's flow must never feel this
            self._unreadable(e, domain, case_id)
            return None

    def _unreadable(self, error: Exception, domain: str | None = None, case_id: str | None = None,
                    kind: str = "error") -> None:
        try:
            self._write({"kind": kind, "at": self.clock().isoformat(), "domain": domain, "id": case_id,
                         "error": type(error).__name__})
        except Exception:  # noqa: BLE001
            pass

    def shape_fault(self, case: dict, argument) -> str | None:
        """Why `argument` cannot be read as a decision on `case`, naming fields and never a verdict; None if it can."""
        try:
            c = rule_audit.to_case(case, self.nyaya.pack(case["domain"]), self.store)
        except Exception:  # noqa: BLE001  not the agent's fault: observe() counts the case as unreadable
            return None
        try:
            get_adapter("json").to_argument(AgentOutput(kind="raw", payload=argument), c)
        except ValidationError as e:
            return "; ".join(f"{'.'.join(map(str, x['loc'])) or 'argument'}: {x['msg']}" for x in e.errors()[:5])
        except Exception as e:  # noqa: BLE001
            return f"it could not be read ({type(e).__name__})"
        return None

    def finished(self, case) -> None:
        """Call once your agent's run on `case` has ended, with your own copy of the case (or record). A run that
        recorded no decision is written down as held (`no_decision_recorded`), so it cannot drop out of the figures;
        so is one that recorded a decision on a case that is not yours (`case_differs`). Never raises."""
        domain = case_id = None
        try:
            now = self.clock()
            if not self.began <= now < self.ends:
                return self._write({"kind": "outside_period", "at": now.isoformat()})
            raw = case if isinstance(case, dict) else case.model_dump(mode="json")
            case_id = _token(raw.get("id"))
            pack = self.nyaya.pack(raw["domain"])
            domain = raw["domain"]
            c = rule_audit.to_case(raw, pack, self.store)
            if case_id is None:
                raise ValueError("a case id is a token of up to 128 characters, without spaces")
            seen = self._since_last_run(domain, case_id)
            if seen is None or seen.get("case_digest") != case_digest(c):
                self._write({"kind": "case", "at": now.isoformat(), "domain": domain, "id": case_id,
                             "pack": pack_digest(pack), "basis": "agent", "case_digest": case_digest(c),
                             "subject_ref": _token(c.meta.get("subject_ref"), REF_LENGTH),
                             "rules": rule_audit.observe(c, pack, Verifier(pack)), "outcome": "held",
                             "proposed": None if seen is None else seen.get("proposed"),
                             "faults": ["no_decision_recorded" if seen is None else "case_differs"]})
            # your reference, not the one on the agent's copy, so that erasing by subject finds the case
            self._write({"kind": "finished", "at": now.isoformat(), "domain": domain, "id": case_id,
                         "subject_ref": _token(c.meta.get("subject_ref"), REF_LENGTH)})
        except Exception as e:  # noqa: BLE001
            self._unreadable(e, domain, case_id)

    def _since_last_run(self, domain: str, case_id: str) -> dict | None:
        """The latest decision the agent recorded on this case since its previous run ended."""
        seen = None
        if self.log.exists():
            with self.log.open(encoding="utf-8") as f:
                for line in f:
                    if case_id not in line:          # ids are tokens, written unescaped: skip the parse
                        continue
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if (r.get("domain"), r.get("id")) != (domain, case_id):
                        continue
                    if r["kind"] == "finished":
                        seen = None
                    elif r["kind"] == "case" and r.get("basis") == "agent":
                        seen = r
        return seen

    def refused(self, why: str, case_id: str | None = None) -> None:
        """A case the feed offered and the server turned away (too large, busy, not a case). It never reached the
        rules, so it counts with the lines that cannot be placed in a domain, unless a case of that id is read."""
        try:
            self._write({"kind": "error", "at": self.clock().isoformat(), "domain": None, "id": _token(case_id),
                         "error": why})
        except Exception:  # noqa: BLE001
            pass

    def decided(self, case_id: str, decision: str, domain: str | None = None) -> None:
        try:
            if self.clock() >= self.ends + timedelta(days=self.keep_days):
                return                                      # past the time to keep: nothing new is stored
            if (case_id := _token(case_id)) is None:
                return                                       # it can match no stored case
            known = self.nyaya.domains()
            domain = domain if domain in known else None
            words = set().union(*(_decisions(self.nyaya.pack(d)) for d in ([domain] if domain else known)))
            self._write({"kind": "decision", "at": self.clock().isoformat(), "id": case_id, "domain": domain,
                         "decision": _word(decision, words)})
        except Exception:  # noqa: BLE001
            pass

    def feed(self, lines) -> int:
        """JSON lines: {"case":.., "output":.., "adapter":.., "decision":..} or {"id":.., "decision":..}. Returns how
        many lines were read."""
        n = 0
        for line in lines:
            if not line.strip():
                continue
            n += 1
            kind = "error"                                    # an unread line may have been a case
            try:
                item = json.loads(line)
                if "case" in item:
                    self.observe(item["case"], item.get("output"), item.get("adapter"), item.get("decision"),
                                 item.get("score"))
                else:
                    kind = "bad_decision"
                    self.decided(item["id"], item["decision"], item.get("domain"))
            except Exception as e:  # noqa: BLE001
                self._unreadable(e, kind=kind)
        return n

    # ----- removal ------------------------------------------------------------------------
    def without_subject(self) -> list[str]:
        """Cases no line of which names a subject: `erase(subject=..)` cannot find them."""
        rows, _ = self.rows()
        return sorted(r["id"] for r in rows if not r.get("subject_ref"))

    def erase(self, case_id: str | None = None, subject: str | None = None) -> int:
        """Remove every line about one case, or about every case of one `meta.subject_ref`. Returns how many."""
        if bool(case_id) == bool(subject):
            raise ValueError("name a case or a subject")
        subject = None if subject is None else str(subject)
        with self._locked():
            if not self.log.exists():
                return 0
            rows = []
            for line in self.log.read_text(encoding="utf-8").splitlines():
                try:
                    rows.append((line, json.loads(line)))
                except ValueError:
                    pass                                    # a half-written line could hold the id: drop it
            ids = {case_id} if case_id else {r["id"] for _, r in rows if r.get("subject_ref") == subject}
            keep = [line for line, r in rows if r.get("id") not in ids]
            temp = self.dir / "observations.new"
            temp.touch(mode=0o600)
            temp.write_text("".join(line + "\n" for line in keep), encoding="utf-8")
            temp.replace(self.log)
            return len(rows) - len(keep)

    def purge(self) -> bool:
        """Delete the observations if the time to keep them has passed."""
        if self.clock() < self.ends + timedelta(days=self.keep_days):
            return False
        with self._locked():
            self.log.unlink(missing_ok=True)
            (self.dir / "observations.new").unlink(missing_ok=True)
        return True

    # ----- report -------------------------------------------------------------------------
    def unreadable(self) -> Counter:
        """Cases that could not be read, by domain (None: not known). One seen again and then read is not counted."""
        read, failed, loose = set(), set(), Counter()
        if self.log.exists():
            with self.log.open(encoding="utf-8") as f:
                for line in f:
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if r["kind"] == "case":
                        read.add((r["domain"], r["id"]))
                    elif r["kind"] == "error":
                        if r.get("id") is None:
                            loose[r.get("domain")] += 1
                        else:
                            failed.add((r.get("domain"), r["id"]))
        ids = {case_id for _, case_id in read}
        for domain, case_id in failed - read:
            if domain is not None or case_id not in ids:        # no domain known: any case of that id answers it
                loose[domain] += 1
        return loose

    def rows(self) -> tuple[list[dict], Counter]:
        """Latest observation per (domain, case), with the bank's latest decision; and what was left out."""
        cases: dict[tuple[str, str], dict] = {}
        decisions: list[tuple[int, dict]] = []
        said_at: dict[tuple[str, str], int] = {}              # line of the decision each case carries
        left = Counter()
        if self.log.exists():
            with self.log.open(encoding="utf-8") as f:
                for n, line in enumerate(f):
                    try:
                        r = json.loads(line)
                    except ValueError:
                        left["broken_line"] += 1
                        continue
                    if r["kind"] == "case":
                        key = (r["domain"], r["id"])
                        if "decision" in r:
                            said_at[key] = n
                        if key in cases:
                            left["repeat_observations"] += 1
                            r["subject_ref"] = r.get("subject_ref") or cases[key].get("subject_ref")
                            r.setdefault("decision", cases[key].get("decision"))
                            r.setdefault("score", cases[key].get("score"))
                        cases[key] = r
                    elif r["kind"] == "decision":
                        decisions.append((n, r))
                    elif r["kind"] == "finished":
                        if r.get("subject_ref") and (key := (r["domain"], r["id"])) in cases:
                            cases[key]["subject_ref"] = r["subject_ref"]
                    else:
                        left["unreadable" if r["kind"] == "error" else r["kind"]] += 1
        for n, d in decisions:                               # may stand before or after its case
            keys = [k for k in cases if k[1] == d["id"] and d["domain"] in (None, k[0])]
            if len(keys) != 1:
                left["decision_without_a_case" if not keys else "decision_fits_several_domains"] += 1
                continue
            if n > said_at.get(keys[0], -1):
                said_at[keys[0]] = n
                cases[keys[0]]["decision"] = d["decision"]
        return list(cases.values()), left

    def report(self, approvals: ApprovalPolicy | None = None, region: str | None = None,
               monthly_volume: dict[str, int] | None = None) -> dict:
        approvals = approvals or ApprovalPolicy.load()
        rows, left = self.rows()
        now = self.clock()
        elapsed = max((min(now, self.ends) - self.began).total_seconds() / 86400, 1e-9)
        by_domain = defaultdict(list)
        for r in rows:
            by_domain[r["domain"]].append(r)
        domains = {}
        unread = self.unreadable()
        for name in sorted(by_domain.keys() | {d for d in unread if d is not None}):
            rs, pack = by_domain[name], self.nyaya.pack(name)
            n = len(rs)
            total = n + unread[name]                          # a person handles what the pilot cannot read
            values = {d: v for by in pack.decisions.values() for v, d in by.items()}
            for r in rs:
                if r.get("decision") is not None and r["decision"] not in _decisions(pack):
                    left["decision_not_one_of_the_pack"] += 1
                    r["decision"] = None
            counts = Counter(r["outcome"] for r in rs)
            investigate = sum(r["outcome"] != "accepted" or r["proposed"] == pack.escalate_decision for r in rs)
            sign_off = sum(r["outcome"] == "accepted" and r["proposed"] != pack.escalate_decision
                           and approvals.requires(name, r["proposed"], region) for r in rs)
            volume = (monthly_volume or {}).get(name)
            if volume is None and elapsed >= 1:              # under a day says nothing about a month
                volume = round(total / elapsed * MONTH)
            investigate += unread[name]
            load = {}
            for label, k in (("to_investigate", investigate), ("to_sign_off", sign_off),
                             ("no_person", total - investigate - sign_off)):
                share = _rate(k, total)
                load[label] = {"cases": k, "share": share,
                               "per_month": [round(x * volume) for x in share] if volume is not None else None}
            compared = [r for r in rs if r.get("decision") is not None]
            matrix = Counter()
            for r in compared:
                would = f"accepted {r['proposed']}" if r["outcome"] == "accepted" else r["outcome"]
                matrix[r["decision"], would] += 1
            accepted = [r for r in compared if r["outcome"] == "accepted" and r["proposed"] != pack.escalate_decision]
            differ = sum(r["proposed"] != r["decision"] for r in accepted)
            domains[name] = {
                "cases": n, "unreadable": unread[name], "basis": dict(Counter(r["basis"] for r in rs)),
                "verifier": {k: {"cases": counts[k], "share": _rate(counts[k], n)} for k in OUTCOMES},
                "why_not_accepted": dict(Counter(x for r in rs if r["outcome"] != "accepted" for x in r["faults"]).most_common()),
                "monthly_volume": volume, "workload": load,
                "against_your_decisions": {
                    "with_a_decision": len(compared),
                    "table": [{"you": a, "verifier": b, "cases": c} for (a, b), c in sorted(matrix.items())],
                    "accepted_but_different": {"cases": differ, "share": _rate(differ, len(accepted))},
                    "you_escalated": sum(r["decision"] == pack.escalate_decision for r in compared)},
                "queue": _queue(rs, pack),
                "rule_audit": rule_audit.summarise(pack, ((r["rules"], values.get(r.get("decision"))) for r in rs)),
                "pack_versions": sorted({r["pack"] for r in rs})}
        loose = unread[None]
        seen = loose + len(rows) + sum(v for k, v in unread.items() if k)
        return {"unreadable_unknown_domain": {"lines": loose, "share_of_feed": round(loose / seen, 4) if loose else 0.0},
                "started": self.began.isoformat(), "ends": self.ends.isoformat(), "days": self.days,
                "complete": now >= self.ends, "days_observed": round(elapsed, 2),
                "approval_region": region, "domains": domains, "left_out": dict(left)}

    def held(self) -> list[dict]:
        """Cases a person would have to take up: not accepted, or the agent itself passed them on. Ids only."""
        rows, _ = self.rows()
        return [{"domain": r["domain"], "id": r["id"], "outcome": r["outcome"], "proposed": r["proposed"],
                 "faults": r["faults"]}
                for r in rows if r["outcome"] != "accepted"
                or r["proposed"] == self.nyaya.pack(r["domain"]).escalate_decision]

    def differences(self) -> list[dict]:
        """Case ids where the bank's decision and an accepted proposal differ, or a decided case was not accepted.
        For your own reviewers: it names cases, the report does not."""
        rows, _ = self.rows()
        return [{"domain": r["domain"], "id": r["id"], "you": r["decision"], "outcome": r["outcome"],
                 "proposed": r["proposed"], "faults": r["faults"]}
                for r in rows if r.get("decision") is not None
                and (r["outcome"] != "accepted" or r["proposed"] != r["decision"])]


def _queue(rows: list[dict], pack) -> dict:
    """No rules involved: how early each ordering reaches the cases you decided to act on (the pack's first predicate
    value: file, block, match). `rows` are in the order the cases first arrived."""
    predicate, values = next(iter(pack.predicates.items()))
    act = pack.decision_for(predicate, values[0])
    decided = [r for r in rows if r.get("decision") is not None]
    hits = sum(r["decision"] == act for r in decided)
    out = {"decision": act, "cases": len(decided), "acted_on": hits, "undecided": len(rows) - len(decided),
           "without_score": sum(r.get("score") is None for r in decided), "orders": {}}
    if not hits:
        return out
    orders = {"your order": decided}
    if not out["without_score"]:
        orders["your model's score"] = sorted(decided, key=lambda r: -r["score"])      # ties keep your order
    for name, order in orders.items():
        found, need, seen = [], None, 0
        for i, r in enumerate(order, 1):
            seen += r["decision"] == act
            if need is None and seen >= REACH * hits:
                need = i / len(order)
        for share in WORKED:
            top = order[:max(1, round(share * len(order)))]
            found.append({"worked": share, "found": _rate(sum(r["decision"] == act for r in top), hits)})
        out["orders"][name] = {"by_share_worked": found, "queue_share_to_reach_90pct": round(need, 4)}
    return out


def _decisions(pack) -> set[str]:
    return {d for by in pack.decisions.values() for d in by.values()} | {pack.escalate_decision}


def _word(decision, words: set[str]) -> str:
    """Your decision as the pack writes it, or "other": nothing else you send is kept."""
    return decision if isinstance(decision, str) and decision in words else "other"


def case_digest(case) -> str:
    """Tells an agent's copy of a case from yours. A hash only: no value of the case can be read back from it."""
    import hashlib
    d = case.model_dump(mode="json")
    d["meta"] = {k: v for k, v in d["meta"].items() if k in ("subject", "predicate")}

    def plain(o):     # 1769 and 1769.0 are the same amount
        if isinstance(o, dict):
            return {k: plain(v) for k, v in o.items()}
        if isinstance(o, list):
            return [plain(v) for v in o]
        return int(o) if isinstance(o, float) and o.is_integer() else o
    return hashlib.sha256(json.dumps(plain(d), sort_keys=True).encode()).hexdigest()[:16]


def pack_digest(pack) -> str:
    import hashlib
    return hashlib.sha256(pack.model_dump_json().encode()).hexdigest()[:12]


def text(report: dict) -> str:
    def pct(r):
        return "-" if not r else f"{r[0]:.0%} ({r[1]:.0%}-{r[2]:.0%})"
    state = "complete" if report["complete"] else "INTERIM: the period has not ended"
    out = [f"Shadow pilot, {report['days']} days from {report['started'][:10]} ({state}). Nothing was blocked."]
    if (u := report["unreadable_unknown_domain"])["lines"]:
        out.append(f"WARNING: {u['lines']} lines could not be read and name no known domain ({u['share_of_feed']:.1%} of the "
                   "feed). A person would handle them; the shares below leave them out.")
    for name, d in report["domains"].items():
        out += ["", f"== {name}: {d['cases']} cases ({', '.join(f'{v} {k}-decided' for k, v in d['basis'].items())})",
                "Verifier would have:"]
        out += [f"  {k:9} {v['cases']:>7}  {pct(v['share'])}" for k, v in d["verifier"].items()]
        if d["why_not_accepted"]:
            out.append("  held or refused because: " + ", ".join(f"{k} {v}" for k, v in list(d["why_not_accepted"].items())[:5]))
        vol = d["monthly_volume"]
        if d["unreadable"]:
            out.append(f"{d['unreadable']} cases could not be read: not in the figures above, counted below as to investigate.")
        out.append(f"Person workload, per month at {vol} cases:" if vol is not None else
                   "Person workload (under a day observed: no monthly volume yet):")
        for label, row in d["workload"].items():
            m = row["per_month"]
            out.append(f"  {label.replace('_', ' '):15} {pct(row['share']):18}" +
                       (f" {m[0]} a month ({m[1]}-{m[2]})" if m else ""))
        a = d["against_your_decisions"]
        out.append(f"Against your decisions ({a['with_a_decision']} cases):")
        out += [f"  you {t['you']:18} verifier {t['verifier']:28} {t['cases']:>6}" for t in a["table"]]
        out.append(f"  accepted but different from you: {a['accepted_but_different']['cases']} "
                   f"{pct(a['accepted_but_different']['share'])}")
        q = d["queue"]
        if q["orders"]:
            out.append(f"Where your time goes, no rules involved: share of your {q['acted_on']} {q['decision']} decisions "
                       f"reached after working the first part of the queue ({q['cases']} decided cases)")
            out.append("  order                 " + "".join(f"{f'first {w:.0%}':18}" for w in WORKED) + "queue to reach 90%")
            for label, o in q["orders"].items():
                out.append(f"  {label:22}" + "".join(f"{pct(x['found']):18}" for x in o["by_share_worked"])
                           + f"{o['queue_share_to_reach_90pct']:.0%}")
            out.append("  (by chance: 10%, 25%, 50% and about 90%.)")
            if q["undecided"]:
                out.append(f"  {q['undecided']} cases have no decision and are not counted; if you decide in queue order, "
                           "this flatters your order.")
            if 0 < q["without_score"]:
                out.append(f"  No model ranking shown: {q['without_score']} decided cases have no score.")
        out.append("Rules:")
        out += ["  " + line for line in rule_audit.table(d["rule_audit"]).splitlines()]
        if len(d["pack_versions"]) > 1:
            out.append("WARNING: the pack changed during the pilot; figures mix versions.")
    if report["left_out"]:
        out += ["", "Left out: " + ", ".join(f"{k} {v}" for k, v in report["left_out"].items())]
    out += ["", "Workload is yours only if the feed was your whole queue. A sample with extra known cases must be restated "
            "at your own rates first (docs/SHADOW_PILOT.md).",
            "Intervals are 95% and cover sampling only. Agreement is with your decisions, which can be wrong."]
    return "\n".join(out)
