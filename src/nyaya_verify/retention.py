"""Retention for the audit log: configurable periods, legal hold, and erasure that leaves the chain verifiable
(docs/RETENTION.md).

The chain is append-only, so nothing is ever cut out of it. Instead the personal fields of each record are encrypted
before it is chained, under one key per subject, and erasing a subject destroys that key (crypto-shredding). The record,
its hash and its signature stay byte for byte, so the chain still verifies; the sealed fields become unreadable, in the
log and in every copy of it. The keys are in a small SQLite file (`secure_delete` on, so a destroyed key is overwritten).

Nothing is erased unless all of these hold: a retention policy names the jurisdiction, the operator has recorded when
the relationship (or occasional transaction, or refusal) ended, the period has passed, no hold is in force, nothing was
recorded for the subject after the end was reported, and someone runs `purge` with `apply`.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path

# caller-supplied identifiers and free text: everything that can name a person
PERSONAL = ("case_id", "thesis", "findings", "evidence_cited", "payload", "sublations", "mistimed", "contested", "proofs",
            "reason", "refusal", "note", "rules_fired", "inputs")
TRIGGERS = ("relationship_end", "occasional_transaction", "refusal")
ERASED = "[erased]"
_PLACEHOLDER = {"thesis": {"subject": ERASED, "predicate": ERASED, "value": ERASED}, "findings": [], "evidence_cited": [],
                "sublations": [], "mistimed": [], "contested": [], "proofs": [], "payload": None, "rules_fired": [],
                "inputs": {}, "reason": ERASED,
                "refusal": ERASED, "note": ERASED}
_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v BLOB);
CREATE TABLE IF NOT EXISTS subjects (kid TEXT PRIMARY KEY, key BLOB, last_recorded TEXT, erased_at TEXT);
CREATE TABLE IF NOT EXISTS cases (case_ref TEXT, kid TEXT, PRIMARY KEY (case_ref, kid));
CREATE TABLE IF NOT EXISTS ends (kid TEXT, trigger TEXT, ended_on TEXT, jurisdiction TEXT, recorded_at TEXT);
CREATE TABLE IF NOT EXISTS holds (id INTEGER PRIMARY KEY, kid TEXT, reason TEXT, until TEXT, released_at TEXT);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _fernet():
    try:
        from cryptography.fernet import Fernet, InvalidToken
    except ImportError as e:  # pragma: no cover - optional dependency
        raise RuntimeError("retention needs the `cryptography` package: pip install '.[audit]' in a checkout of the source repository") from e
    return Fernet, InvalidToken


def load_policy(path: str | Path | None = None) -> dict:
    """`{"jurisdictions": {name: {"years": n, "basis": "..."}}}` from `path` or NYAYA_RETENTION_POLICY. Without a file
    there is no rule, so nothing ever falls due. No period is built in."""
    path = path or os.environ.get("NYAYA_RETENTION_POLICY")
    if not path:
        return {}
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    if set(d) - {"jurisdictions"}:
        raise ValueError("a retention policy takes only 'jurisdictions'")
    rules = d.get("jurisdictions") or {}
    for name, r in rules.items():
        if set(r) - {"years", "basis"} or not isinstance(r.get("years"), int) or isinstance(r.get("years"), bool) \
                or r["years"] < 1 or not str(r.get("basis") or "").strip():
            raise ValueError(f"retention rule {name!r} needs whole 'years' of at least 1 and the 'basis' for it")
    return rules


def add_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:                          # 29 February: keep until 1 March
        return date(d.year + years, 3, 1)


class Vault:
    def __init__(self, directory: str | Path):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.dir / "vault.db"
        with self._db() as db:
            db.executescript(_SCHEMA)
            db.execute("INSERT OR IGNORE INTO meta VALUES ('index_key', ?)", (os.urandom(32),))
        os.chmod(self.path, 0o600)

    @classmethod
    def from_env(cls) -> "Vault | None":
        d = os.environ.get("NYAYA_RETENTION_DIR")
        return cls(d) if d else None

    @contextmanager
    def _db(self, write: bool = False):
        db = sqlite3.connect(self.path, timeout=30)
        try:
            db.execute("PRAGMA secure_delete = ON")
            with db:                            # one transaction
                if write:                       # take the write lock before reading what the write depends on
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def _mac(self, db, kind: str, value: str) -> str:
        key = db.execute("SELECT v FROM meta WHERE k = 'index_key'").fetchone()[0]
        return f"{kind}:{hmac.new(key, f'{kind}:{value}'.encode(), hashlib.sha256).hexdigest()[:32]}"

    def case_ref(self, case_id: str) -> str:
        with self._db() as db:
            return self._mac(db, "case", case_id)

    def links(self, records: list[dict]) -> tuple[list[tuple[str, set]], list[tuple[str, str]], bool]:
        """For raw records, sealed or not: (case ref, subject keys) of each; every such pair the store has noted; and
        whether every sealed record belongs to this store."""
        with self._db() as db:
            noted = db.execute("SELECT case_ref, kid FROM cases").fetchall()
            known = {k for (k,) in db.execute("SELECT kid FROM subjects")}
            tags = []
            for r in records:
                case = str(r.get("case_id", ""))
                if "sealed" not in r:
                    case = self._mac(db, "case", case)
                ref = r.get("subject_ref")
                kids = {r.get("subject_key"), self._mac(db, "subject", str(ref)) if ref not in (None, "") else None} - {None}
                tags.append((case, kids))
        return tags, noted, all(r.get("subject_key") in known for r in records if "sealed" in r)

    def seal(self, body: dict) -> dict:
        """The record to chain. Records that carry no case (pack activation, model runs) are left as they are."""
        if "case_id" not in body:
            return body
        Fernet, _ = _fernet()
        out = dict(body)
        subject = out.pop("subject_ref", None)
        if not out.get("case_id"):             # e.g. a claims check sent without one: give it a name to end or hold
            out["case_id"] = "uncased-" + hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()[:24]
        personal = {f: out.pop(f) for f in PERSONAL if f in out}
        with self._db(write=True) as db:     # two writers of a new subject must end up with one key
            case = self._mac(db, "case", str(personal["case_id"]))
            given = self._mac(db, "subject", str(subject)) if subject is not None else None
            # A case keeps the key of its first record, so a hold or an end on it covers all of it. A different subject
            # named later is only noted (a hold on that subject then holds this case too).
            row = db.execute("SELECT kid FROM cases WHERE case_ref = ? ORDER BY rowid LIMIT 1", (case,)).fetchone()
            kid = row[0] if row else given or self._mac(db, "casesubject", str(personal["case_id"]))
            db.execute("INSERT OR IGNORE INTO cases VALUES (?, ?)", (case, kid))
            if given:
                db.execute("INSERT OR IGNORE INTO cases VALUES (?, ?)", (case, given))
            row = db.execute("SELECT key FROM subjects WHERE kid = ?", (kid,)).fetchone()
            key = row[0] if row and row[0] else Fernet.generate_key()
            db.execute("INSERT INTO subjects (kid, key, last_recorded) VALUES (?, ?, ?) ON CONFLICT(kid) DO UPDATE SET "
                       "key = excluded.key, last_recorded = excluded.last_recorded, erased_at = NULL", (kid, key, _now()))
            # new activity on a case is activity for everyone ever named on it, whichever key seals it
            db.execute("UPDATE subjects SET last_recorded = ? WHERE kid IN (SELECT kid FROM cases WHERE case_ref = ?)",
                       (_now(), case))
        out.update(case_id=case, subject_key=kid, sealed_fields=sorted(personal),
                   sealed=Fernet(key).encrypt(json.dumps(personal, default=str).encode()).decode())
        return out

    def open(self, rec: dict) -> dict:
        """The record with its sealed fields restored, or placeholders and `erased: true` if the key is gone."""
        if "sealed" not in rec:
            return rec
        Fernet, InvalidToken = _fernet()
        out = {k: v for k, v in rec.items() if k != "sealed"}
        with self._db() as db:
            row = db.execute("SELECT key FROM subjects WHERE kid = ?", (rec.get("subject_key"),)).fetchone()
        if row and row[0]:
            try:
                out.update(json.loads(Fernet(row[0]).decrypt(rec["sealed"].encode())))
                return out
            except InvalidToken:
                pass
        out.update({f: _PLACEHOLDER[f] for f in rec.get("sealed_fields", ()) if f in _PLACEHOLDER}, erased=True)
        return out

    def _target(self, db, subject: str | None, case_id: str | None) -> str:
        """A subject reference or a case id, never guessed from one string: the caller chooses subject references."""
        if (subject is None) == (case_id is None):
            raise ValueError("name either a subject or a case")
        if case_id is not None:
            row = db.execute("SELECT kid FROM cases WHERE case_ref = ? ORDER BY rowid LIMIT 1",
                             (self._mac(db, "case", case_id),)).fetchone()
            if not row:
                raise KeyError(f"nothing is recorded for case {case_id!r}")
            return row[0]
        kid = self._mac(db, "subject", subject)
        if not db.execute("SELECT 1 FROM cases WHERE kid = ?", (kid,)).fetchone():
            raise KeyError(f"nothing is recorded for subject {subject!r}")
        return kid

    def _own_key(self, db, kid: str, subject: str | None, case_id: str | None) -> None:
        if not db.execute("SELECT 1 FROM subjects WHERE kid = ?", (kid,)).fetchone():
            raise KeyError(f"nothing is sealed under subject {subject!r}; its cases were first recorded without it, and this tool does not erase such a case")
        if case_id is not None and kid != self._mac(db, "casesubject", case_id):
            raise ValueError("this case belongs to a subject: record the end for the subject, not for one of its cases")
        if case_id is not None and db.execute("SELECT 1 FROM cases WHERE case_ref = ? AND kid != ?",
                                              (self._mac(db, "case", case_id), kid)).fetchone():
            raise ValueError("this case names a subject: an end for the case alone would erase records about them")

    def end(self, ended_on: date, trigger: str, jurisdiction: str, *, subject: str | None = None,
            case_id: str | None = None) -> str:
        if trigger not in TRIGGERS:
            raise ValueError(f"trigger must be among {', '.join(TRIGGERS)}")
        if ended_on > date.today():
            raise ValueError("the end date is in the future")
        with self._db(write=True) as db:
            kid = self._target(db, subject, case_id)
            self._own_key(db, kid, subject, case_id)
            db.execute("INSERT INTO ends VALUES (?, ?, ?, ?, ?)", (kid, trigger, ended_on.isoformat(), jurisdiction, _now()))
        return kid

    def withdraw(self, *, subject: str | None = None, case_id: str | None = None) -> str:
        """Remove the recorded end dates (one was wrong): nothing is due again until a new end is recorded."""
        with self._db(write=True) as db:
            kid = self._target(db, subject, case_id)
            db.execute("DELETE FROM ends WHERE kid = ?", (kid,))
        return kid

    def hold(self, reason: str, until: date | None = None, *, subject: str | None = None,
             case_id: str | None = None) -> tuple[str, int]:
        if not reason.strip():
            raise ValueError("a hold needs a reason")
        with self._db(write=True) as db:
            kid = self._target(db, subject, case_id)
            cur = db.execute("INSERT INTO holds (kid, reason, until) VALUES (?, ?, ?)",
                             (kid, reason.strip(), until.isoformat() if until else None))
            return kid, cur.lastrowid

    def release(self, hold_id: int) -> str:
        with self._db() as db:
            row = db.execute("SELECT kid FROM holds WHERE id = ? AND released_at IS NULL", (hold_id,)).fetchone()
            if not row:
                raise KeyError(f"no open hold {hold_id}")
            db.execute("UPDATE holds SET released_at = ? WHERE id = ?", (_now(), hold_id))
            return row[0]

    def open_holds(self) -> list[dict]:
        with self._db() as db:
            rows = db.execute("SELECT id, kid, until FROM holds WHERE released_at IS NULL ORDER BY id").fetchall()
        return [{"hold": i, "subject": k, "until": u} for i, k, u in rows]

    def _due(self, db, policy: dict, today: date) -> list[dict]:
        out = []
        for kid, last in db.execute("SELECT kid, last_recorded FROM subjects WHERE key IS NOT NULL").fetchall():
            ends = db.execute("SELECT trigger, ended_on, jurisdiction, recorded_at FROM ends WHERE kid = ?", (kid,)).fetchall()
            if not ends or any(e[2] not in policy for e in ends) or last > max(e[3] for e in ends):
                continue                        # no rule for an end, or recorded after the last end was reported
            # the longest of all the periods reported counts; a shorter later one does not cut it
            expires, trigger, ended_on, jurisdiction = max(
                (add_years(date.fromisoformat(d), policy[j]["years"]), t, d, j) for t, d, j, _ in ends)
            rule = policy[jurisdiction]
            if today <= expires:
                continue
            # held under its own name, or under any subject named on one of the cases sealed with this key
            if db.execute(
                    "SELECT 1 FROM holds WHERE released_at IS NULL AND (until IS NULL OR until >= ?) AND (kid = ? OR kid IN ("
                    "SELECT kid FROM cases WHERE case_ref IN (SELECT case_ref FROM cases c WHERE c.kid = ? AND c.rowid = "
                    "(SELECT MIN(rowid) FROM cases f WHERE f.case_ref = c.case_ref))))",
                    (today.isoformat(), kid, kid)).fetchone():
                continue
            out.append({"subject": kid, "trigger": trigger, "ended_on": ended_on, "jurisdiction": jurisdiction,
                        "years": rule["years"], "basis": rule["basis"], "expired_on": expires.isoformat()})
        return out

    def never_erasable(self) -> list[str]:
        """Cases first recorded without a subject that later named one: no end can be recorded that reaches them."""
        with self._db() as db:
            return [ref for (ref,) in db.execute(
                "SELECT c.case_ref FROM cases c JOIN subjects s ON s.kid = c.kid WHERE s.key IS NOT NULL "
                "AND c.kid LIKE 'casesubject:%' AND c.rowid = (SELECT MIN(rowid) FROM cases f WHERE f.case_ref = c.case_ref) "
                "AND EXISTS (SELECT 1 FROM cases o WHERE o.case_ref = c.case_ref AND o.kid != c.kid) ORDER BY c.rowid")]

    def purge(self, policy: dict, apply: bool = False, today: date | None = None) -> list[dict]:
        """What is due; with `apply`, destroy those keys. There is no way back."""
        today = today or date.today()
        with self._db(write=True) as db:     # a hold placed while this runs waits, or is seen
            due = self._due(db, policy, today)
            if apply:
                for d in due:
                    db.execute("UPDATE subjects SET key = NULL, erased_at = ? WHERE kid = ?", (_now(), d["subject"]))
        return due


def event(kind: str, actor: str, **fields) -> dict:
    """A chained record of a retention action. It names the subject only by its keyed reference."""
    return {"kind": f"retention_{kind}", "recorded_at": _now(), "actor": actor, **fields}
