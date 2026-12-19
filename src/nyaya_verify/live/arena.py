"""The live arena: a Mesa model whose banks run a compliance stack each review, over the twin's economy.

World source: `fintwin` (the ABM twin). The twin generates the lawful economy and the criminal schemes up front; the
arena replays that economy one simulated day at a time through Mesa's scheduler and puts agents in the loop:

  BankAgent  (one per twin bank)  sees only its own customers' transactions, runs
                tier 1  regtech software layer: AML scenarios (rules), card-fraud rules, onboarding screening
                tier 2  ML tier (gradient-boosted stumps, trained on a *different* seed of the same arena)
                tier 3  an AI agent that decides alert cases under the bank's policy pack (scripted / simulated-faults / live LLM)
                tier 4  the Nyaya verifier, which checks the agent's argument before the bank acts on it
              and acts: file SAR, exit the customer, block a card, decline onboarding.
  OrgAgent   (one per criminal organisation) observes which of its accounts were exited and which banks exit often,
              recruits replacement mule accounts at banks it has learned to be safer (epsilon-greedy), and re-routes the
              remaining legs of its schemes. `adaptive=False` gives the static control.

What this is NOT: the criminal behaviour is a small learning heuristic, not a calibrated model of real launderers; the
lawful economy and scheme templates are the twin's (validated against Mesa, see twin/docs/VALIDATION.md); the bank
policy and analyst capacity are stated assumptions. Results show how layers interact in a loop, not real-world rates.
"""
from __future__ import annotations

import random
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import mesa

from ..adapters.base import get_adapter
from ..builtin import builtin_features, load_builtin
from ..core.model import Case, Entity, SearchRecord
from ..core.verifier import Verifier, VerifierConfig
from ..regtech.aml import AMLConfig, AMLMonitor, Txn
from ..regtech.fraud import Event
from ..regtech.pipeline import AMLOutcome, RegTech, _combine, enrich_case
from ..regtech.screening import WatchEntry
from .agents import ABSTAIN, make_agent

EPOCH = datetime(2026, 1, 1)  # noqa: DTZ001  (the twin uses naive timestamps)
FMT = {"card_purchase": "card"}
IN_TYPES = {"cash_deposit": "cash_in"}


def _day(ts: str) -> int:
    return (datetime.fromisoformat(ts) - EPOCH).days


@dataclass
class LiveConfig:
    seed: int = 7
    size: str = "small"
    tiers: tuple[str, ...] = ("rules", "ml", "agent", "nyaya")   # any prefix-consistent subset; "rules" is always on
    adaptive_crime: bool = True
    agent: str = "scripted"             # scripted | faulty | llm
    review_every: int = 3               # days between monitoring runs (batch TM cadence)
    window_days: int = 30
    cooldown_days: int = 14             # no second case on the same account inside this window
    on_sar: str = "exit"                # exit | monitor: what the bank does after it files a SAR
    exit_delay_days: int = 2            # analyst and ops lag between SAR and account closure
    max_cases_per_review: int = 400
    max_repair_rounds: int = 2
    mlro_capacity: int = 12             # escalated cases the MLRO desk can work per review (assumption); 0 = nobody works the queue
    org_eps: float = 0.15               # exploration of the criminal organisation's bank choice
    org_lr: float = 0.3
    screening: bool = True
    fraud: bool = True
    observe_only: bool = False          # collect training rows, take no action (used to train the ML tier)
    collect_rows: bool = False
    neg_sample: float = 0.08
    pack: str = "aml"


@dataclass
class Dec:
    """One bank decision record (the unit of the per-layer metrics)."""
    day: int
    bank: str
    account: str
    rule_score: float
    ml_score: float | None
    score: float
    disposition: str
    truth: bool                         # account is party to a laundering transaction (ground truth, never shown to agents)
    decoy: bool
    agent: str | None = None
    decision: str | None = None         # file_sar | close_alert | escalate_mlro
    verdict: str | None = None          # accept | repair | escalate | reject (Nyaya)
    rounds: int = 0
    faults: list = field(default_factory=list)
    injected: str | None = None
    action: str = "none"                # sar | none | queue
    top_typology: str | None = None
    desk: str | None = None             # MLRO-desk outcome for queued cases: sar | close | open


class BankAgent(mesa.Agent):
    def __init__(self, model: Arena, info: dict, country: str):
        super().__init__(model)
        self.info, self.country = info, country
        self.bank_id = info["bank_id"]
        self.window: list[Txn] = []
        self.touched: set[str] = set()
        self.last_case: dict[str, int] = {}
        self.sars: dict[str, int] = {}
        self.cards: dict[str, list[Event]] = defaultdict(list)

    def ingest(self, t: Txn, own: tuple[str, ...]):
        self.window.append(t)
        self.touched.update(own)

    def step(self):
        m = self.model
        if (m.day + 1) % m.cfg.review_every:
            return
        cut = EPOCH + timedelta(days=m.day + 1 - m.cfg.window_days)
        if self.window and self.window[0].ts < cut:
            self.window = [t for t in self.window if t.ts >= cut]
        if not self.window or not self.touched:
            return
        self._review()
        self.touched = set()

    # ---------------------------------------------------------------- review
    def _review(self):
        m, cfg = self.model, self.model.cfg
        mon, rt = m.monitor, m.rt
        income = {a: m.income[a] for a in self.touched if a in m.income}
        alerts = mon.analyze(self.window, income)
        by_acct: dict[str, list] = defaultdict(list)
        for a in alerts:
            for acc in {a.account, *a.details.get("accounts", [])}:
                if acc in m.bank_of and m.bank_of[acc] == self.bank_id:
                    by_acct[acc].append(a)
        txn_by: dict[str, list[Txn]] = defaultdict(list)
        for t in self.window:
            txn_by[t.src].append(t)
            if t.dst != t.src:
                txn_by[t.dst].append(t)
        cands = set(by_acct)
        if "ml" in cfg.tiers or cfg.collect_rows:
            cands |= {a for a in self.touched if a in m.bank_of and m.bank_of[a] == self.bank_id
                      and sum(1 for t in txn_by[a] if t.dst == a) >= 3}
        cases: list[tuple[Dec, AMLOutcome, Case]] = []
        for acct in sorted(cands):
            if m.status.get(acct) or self.last_case.get(acct, -999) > m.day - cfg.cooldown_days:
                continue
            txs = txn_by[acct]
            feats = mon.account_features(txs, acct, m.income.get(acct))
            truth, decoy = acct in m.truth_now(), acct in m.decoy_accounts
            if cfg.collect_rows and (acct in by_acct or m.r.random() < cfg.neg_sample):
                m.rows.append(({k: v for k, v in feats.items()}, int(truth)))
            al = by_acct.get(acct, [])
            rule = max((a.score for a in al), default=0.0)
            ml = m.models["aml"].score(feats) if ("ml" in cfg.tiers and "aml" in m.models) else None
            score = _combine(rule, ml, rt.combine)
            disp = "alert" if score >= max(rt.review_at, 0.8) else "review" if score >= rt.review_at else "clear"
            if disp == "clear":
                continue
            case_a = rt.assess_case(txs, al) if al else None
            out = AMLOutcome(acct, al, feats, ml, score, disp, case_a)
            d = Dec(m.day, self.bank_id, acct, round(rule, 4), None if ml is None else round(ml, 4), round(score, 4), disp, truth, decoy,
                    top_typology=case_a.top if case_a else None)
            cases.append((d, out, m.case_for(self, acct, txs, out)))
        cases.sort(key=lambda x: -x[0].score)
        cases = cases[:cfg.max_cases_per_review]
        if not cases:
            return
        if "agent" in cfg.tiers:
            self._agent_path(cases)
        else:                                                # no AI tier: every alert goes to the capacity-limited MLRO desk
            for d, _, _ in cases:
                d.action = "queue"
            self._desk([(d, o) for d, o, _ in cases])
        for d, _, _ in cases:
            if d.desk == "open":                             # not worked this review: stays in the backlog and re-alerts next review
                m.backlog_unworked += 1
                continue
            self.last_case[d.account] = m.day
            m.decisions.append(d)

    def _agent_path(self, cases):
        m, cfg = self.model, self.model.cfg
        cs = [c for _, _, c in cases]
        outs = m.agent.decide_many(cs)
        trace: dict[str, object] = {}
        todo = {c.id: (d, c) for (d, _, c) in cases}
        for d, _, c in cases:
            d.agent = outs[c.id].meta.get("agent", m.agent.kind)
            d.injected = outs[c.id].meta.get("injected")
        pending = list(todo)
        for rnd in range(cfg.max_repair_rounds + 1):
            retry = []
            for cid in pending:
                d, c = todo[cid]
                o = outs[cid]
                if o.kind == ABSTAIN:
                    d.verdict, d.decision, d.action = ("n/a", "escalate_mlro", "queue")
                    continue
                try:
                    a = m.json_adapter.to_argument(o, c)
                except Exception as e:  # noqa: BLE001                                # malformed agent output is a fault the verifier cannot see
                    d.decision, d.verdict, d.action, d.faults = "escalate_mlro", "malformed", "queue", [f"unparseable: {type(e).__name__}"]
                    continue
                d.decision, d.rounds = a.nigamana.decision, rnd
                if "nyaya" not in cfg.tiers:
                    d.verdict = "unchecked"
                    self._act(d, d.decision)
                    continue
                tr = m.verifier.verify(c, a)
                d.verdict, d.faults = tr.verdict, sorted(tr.fault_classes)
                trace[cid] = tr
                if tr.verdict == "accept":
                    self._act(d, d.decision)
                elif tr.verdict == "repair" and rnd < cfg.max_repair_rounds:
                    retry.append(cid)
                else:                                                 # escalate / reject / unrepaired: a human decides, no automatic action
                    d.action = "queue"
            if not retry:
                break
            rev = m.agent.revise_many([(todo[c][1], outs[c], trace[c].findings) for c in retry])
            outs.update(rev)
            pending = retry
        llm = getattr(m.agent, "llm", None)
        m.agent_calls = llm.calls if llm else 0
        self._desk([(d, o) for d, o, _ in cases if d.action == "queue"])

    def _desk(self, queue):
        """The MLRO desk works escalated cases (agent abstained, Nyaya escalated or rejected) up to its capacity, highest score first.
        Modelled as a reviewer who follows the typology engine's case disposition; it never sees the agent's argument or any label."""
        for i, (d, out) in enumerate(sorted(queue, key=lambda x: -x[0].score)):
            if i >= self.model.cfg.mlro_capacity:
                d.desk = "open"
                continue
            disp = out.case.disposition if out.case else ("alert" if d.disposition == "alert" else "review")   # ML-only cases carry no typology
            ml_ok = d.ml_score is None or d.ml_score >= self.model.rt.review_at                                # the ML tier is the second opinion
            d.desk = "sar" if disp == "alert" and ml_ok else "close" if disp == "clear" else "open"
            if d.desk == "sar":
                self._act(d, "file_sar")

    def _act(self, d: Dec, decision: str):
        m, cfg = self.model, self.model.cfg
        if decision == "escalate_mlro":
            d.action = "queue"
            return
        if decision != "file_sar":
            d.action = "none"
            return
        d.action = "sar"
        if cfg.observe_only:
            return
        self.sars[d.account] = m.day
        m.sar_log.append((m.day, d.account, self.bank_id))
        if cfg.on_sar == "exit":
            m.schedule_exit(d.account, m.day + cfg.exit_delay_days, "sar")


class OrgAgent(mesa.Agent):
    def __init__(self, model: Arena, org):
        super().__init__(model)
        self.org = org
        self.q: dict[str, float] = defaultdict(lambda: 0.5)     # learned safety of each bank
        self.replacements: dict[str, tuple[int, str]] = {}      # recruited account -> (day, bank)
        self.rerouted = 0
        self.burned: list[tuple[int, str]] = []

    def step(self):
        m, cfg = self.model, self.model.cfg
        for acct, (d0, bank) in list(self.replacements.items()):          # survival is rewarded
            if m.day - d0 >= 7 and acct not in m.status:
                self.q[bank] += cfg.org_lr * (1 - self.q[bank])
                del self.replacements[acct]
        if not cfg.adaptive_crime:
            self.burned = []
            return
        for day, acct in self.burned:
            self._reroute(acct)
        self.burned = []

    def notice(self, day: int, acct: str):
        bank = self.model.bank_of.get(acct)
        if bank:
            self.q[bank] += self.model.cfg.org_lr * (0 - self.q[bank])
        self.replacements.pop(acct, None)
        self.burned.append((day, acct))

    def _reroute(self, burned: str):
        m = self.model
        sids = [s for s, a in m.scheme_accts.items() if burned in a and s in m.scheme_org and m.scheme_org[s] == self.org.oid]
        if not sids:
            return
        pool = [p for p in m.by_country.get(self.org.country, []) if p.account not in m.used_accounts and p.account not in m.status]
        if len(pool) < 3:
            pool = [p for p in m.persons if p.account not in m.used_accounts and p.account not in m.status]
        cand = m.r.sample(pool, min(12, len(pool)))
        by_bank: dict[str, list] = defaultdict(list)
        for p in cand:
            by_bank[p.bank].append(p)
        if m.r.random() < m.cfg.org_eps:
            bank = m.r.choice(sorted(by_bank))
        else:
            bank = max(sorted(by_bank), key=lambda b: (self.q[b], m.r.random()))
        new = m.r.choice(by_bank[bank])
        m.used_accounts.add(new.account)
        self.replacements[new.account] = (m.day, bank)
        for sid in sids:
            m.reroute(sid, burned, new.account)
            m.scheme_accts[sid] = [new.account if a == burned else a for a in m.scheme_accts[sid]]
        self.rerouted += 1


class Arena(mesa.Model):
    def __init__(self, world, cfg: LiveConfig | None = None, models: dict | None = None, llm=None):
        cfg = cfg or LiveConfig()
        super().__init__(rng=cfg.seed)
        self.cfg, self.w = cfg, world
        self.r = random.Random(f"{cfg.seed}:arena")
        self.day = 0
        led = world.led
        self.monitor = AMLMonitor(AMLConfig())
        self.rt = RegTech.from_config(None, entries=[
            WatchEntry(w["watch_id"], f"{w['first']} {w['last']}".strip(), w["list_type"], w["dob"] or None, w["country"] or None,
                       [" ".join(a) if isinstance(a, (tuple, list)) else a for a in (w.get("aliases") or [])], w.get("source", ""))
            for w in world.watch])
        self.rt.monitor = self.monitor
        self.models = models or {}
        self.rt.models = dict(self.models)
        self.fs = builtin_features()
        pack = load_builtin(cfg.pack)
        self.pack = pack
        self.verifier = Verifier(pack, VerifierConfig())
        self.json_adapter = get_adapter("json")
        self.agent = make_agent(cfg.agent, pack, llm, seed=cfg.seed) if "agent" in cfg.tiers else None
        # ground truth, hidden from every agent
        self.truth: set[str] = set()
        self.truth_days: dict[str, list[int]] = defaultdict(list)
        self.decoy_accounts: set[str] = set()
        self.scheme_accts = {s["scheme_id"]: list(s["accounts"]) for s in led.schemes if s["kind"] == "laundering"}
        self.scheme_org = {s["scheme_id"]: s.get("org", "") for s in led.schemes if s["kind"] == "laundering"}
        for s in led.schemes:
            if s["kind"] != "laundering":
                self.decoy_accounts.update(s["accounts"])
        self.income = {a["account_id"]: a["monthly_income"] for a in led.accounts}
        self.bank_of = {a["account_id"]: a["bank_id"] for a in led.accounts}
        self.opened = {a["account_id"]: a["opened_day"] for a in led.accounts}
        self.country = {a["account_id"]: a["country"] for a in led.accounts}
        self.persons = world.persons
        self.by_country = defaultdict(list)
        for p in world.persons:
            self.by_country[p.country].append(p)
        self.used_accounts: set[str] = {a for acc in self.scheme_accts.values() for a in acc} | self.decoy_accounts
        # pending economy by day; scheme legs indexed for rewrites
        self.pending: dict[int, list[dict]] = defaultdict(list)
        self.scheme_legs: dict[str, list[dict]] = defaultdict(list)
        for t in led.txns:
            r = dict(t)
            r["_day"] = _day(r["ts"])
            self.pending[r["_day"]].append(r)
            if r["label"] == 1 and r["scheme_id"] in self.scheme_accts:
                self.scheme_legs[r["scheme_id"]].append(r)
                self.truth.update((r["src_account"], r["dst_account"]))
                self.truth_days[r["src_account"]].append(r["_day"])
                self.truth_days[r["dst_account"]].append(r["_day"])
        self.attempted = [r for rs in self.pending.values() for r in rs if r["label"] == 1]
        self.status: dict[str, str] = {}
        self.exit_at: dict[str, tuple[int, str]] = {}
        self.sar_log: list[tuple[int, str, str]] = []
        self.decisions: list[Dec] = []
        self.rows: list = []
        self.executed: list[dict] = []
        self.rejected: list[dict] = []
        self.tx: dict[str, Txn] = {}
        self.exit_log: list[dict] = []
        self.agent_calls = 0
        self.backlog_unworked = 0
        self.banks: dict[str, BankAgent] = {}
        for b in world.banks:
            self.banks[b["bank_id"]] = BankAgent(self, b, b["country"])
        self.orgs: dict[str, OrgAgent] = {o.oid: OrgAgent(self, o) for o in world.orgs}
        self.screen_log: list[dict] = []
        self.fraud_log: list[dict] = []
        self._setup_onboarding()
        self._setup_cards()

    # ------------------------------------------------------------------ truth helpers
    def truth_now(self) -> set[str]:
        """Accounts party to a laundering transaction inside the current monitoring window (ground truth)."""
        lo = self.day + 1 - self.cfg.window_days
        return {a for a, ds in self.truth_days.items() if any(lo <= d <= self.day for d in ds)}

    # ------------------------------------------------------------------ feedback into the world
    def schedule_exit(self, acct: str, day: int, why: str):
        if acct not in self.exit_at and acct not in self.status:
            self.exit_at[acct] = (day, why)

    def reroute(self, sid: str, old: str, new: str):
        for r in self.scheme_legs[sid]:
            if r["_day"] > self.day:
                if r["src_account"] == old:
                    r["src_account"] = new
                if r["dst_account"] == old:
                    r["dst_account"] = new
                self.truth.update((r["src_account"], r["dst_account"]))
                self.truth_days[new].append(r["_day"])

    def _apply_exits(self):
        for acct, (d, why) in list(self.exit_at.items()):
            if d <= self.day:
                self.status[acct] = "exited"
                del self.exit_at[acct]
                self.exit_log.append({"day": self.day, "account": acct, "bank": self.bank_of.get(acct), "reason": why,
                                      "truth": acct in self.truth, "decoy": acct in self.decoy_accounts})
                for sid, accts in self.scheme_accts.items():
                    if acct in accts and self.scheme_org.get(sid) in self.orgs:
                        self.orgs[self.scheme_org[sid]].notice(self.day, acct)
                        break

    # ------------------------------------------------------------------ the economy for one day
    def _market(self):
        for r in sorted(self.pending.pop(self.day, []), key=lambda r: r["ts"]):
            s, d = r["src_account"], r["dst_account"]
            if self.status.get(s) or self.status.get(d):
                r["_reason"] = "exited_account"
                self.rejected.append(r)
                continue
            self.executed.append(r)
            if r["payment_format"] == "card_purchase" and not self.cfg.fraud:
                pass
            t = Txn(r["txn_id"], datetime.fromisoformat(r["ts"]), s, d, r["amount"], FMT.get(r["payment_format"], r["payment_format"]))
            bs, bd = self.bank_of.get(s), self.bank_of.get(d)
            if bs:
                self.banks[bs].ingest(t, (s,) if s == d or bs != bd else (s, d))
            if bd and bd != bs:
                self.banks[bd].ingest(t, (d,))

    def case_for(self, bank: BankAgent, acct: str, txs: list[Txn], out: AMLOutcome) -> Case:
        now = EPOCH + timedelta(days=self.day + 1)
        types = []
        for t in txs:
            inbound = t.dst == acct
            typ = ("cash_in" if inbound else "cash_out") if t.fmt in ("cash_deposit", "cash_withdrawal") else ("wire_in" if inbound else "wire_out")
            if t.fmt == "cash_deposit":
                typ = "cash_in"
            types.append({"ts": t.ts.isoformat(), "amount": t.amount, "type": typ, "counterparty": t.src if inbound else t.dst})
        attrs = {"opened": (EPOCH + timedelta(days=int(self.opened[acct]))).date().isoformat(), "country": self.country[acct],
                 "declared_monthly_income": float(self.income.get(acct, 0)), "transactions": types, "sof_documented": False,
                 "media_hits": [], "prior_sars": [{"ts": (EPOCH + timedelta(days=bank.sars[acct])).isoformat()}] if acct in bank.sars else []}
        A = Entity(id="A", kind="account", attributes=attrs)
        kyc = ["account_age_days", "documented_source_of_funds", "high_risk_jurisdiction"]
        ev = self.fs.materialise(kyc, subject=A, t=now, observed_at=now - timedelta(days=1))
        ev += self.fs.materialise(["cash_near_threshold_30d", "pass_through_ratio", "distinct_senders_7d", "activity_matches_profile",
                                   "adverse_media", "prior_sar"], subject=A, t=now, observed_at=now - timedelta(hours=2))
        s = [SearchRecord(id="S-AM", pratiyogin="adverse_media", subject="A", sources=["news_api", "gov_db"], variants_checked=2,
                          window_from=now - timedelta(days=365), window_to=now),
             SearchRecord(id="S-PS", pratiyogin="prior_sar", subject="A", sources=["case_mgmt"], variants_checked=1,
                          window_from=now - timedelta(days=1825), window_to=now)]
        case = Case(id=f"{bank.bank_id}:{acct}:{self.day}", domain="aml", decision_time=now, entities=[A], evidence=ev, searches=s,
                    meta={"subject": "A", "predicate": "suspicion", "source": "live-arena"})
        return enrich_case(case, out.evidence("A", now)) if "ml" in self.cfg.tiers or out.alerts else case

    # ------------------------------------------------------------------ onboarding screening and card fraud (own small processes)
    def _setup_onboarding(self):
        self.onboard: dict[int, list[dict]] = defaultdict(list)
        if not self.cfg.screening:
            return
        truth = {a["customer_id"]: a for a in self.w.screening["alerts"]}
        for c in self.w.screening["customers"]:
            a = truth.get(c["customer_id"])
            self.onboard[self.r.randrange(max(1, self.w.cfg.days))].append({**c, "label": a["label"] if a else "clean"})

    def _screen(self):
        for c in self.onboard.pop(self.day, []):
            o = self.rt.screen(f"{c['first']} {c['last']}", c["dob"] or None, c["country"] or None)
            self.screen_log.append({"day": self.day, "label": c["label"], "disposition": o.disposition,
                                    "score": round(o.score, 4), "top_list": o.hits[0].list_type if o.hits else None})

    def _setup_cards(self):
        self.card_pending: dict[int, list[dict]] = defaultdict(list)
        self.card_blocked: set[str] = set()
        self.card_avg: dict[str, float] = {}
        self.card_dev: dict[str, set[str]] = defaultdict(set)
        self.card_hist: dict[str, list[Event]] = defaultdict(list)
        if not self.cfg.fraud:
            return
        self.card_avg = {c["card_id"]: float(c["avg_ticket"]) for c in self.w.fraud["cards"]}
        for x in self.w.fraud["txns"]:
            self.card_pending[_day(x["ts"])].append(x)

    def _cards(self):
        for x in sorted(self.card_pending.pop(self.day, []), key=lambda x: x["ts"]):
            card = x["card_id"]
            if card in self.card_blocked:
                self.fraud_log.append({**{k: x[k] for k in ("label", "amount", "fraud_type")}, "day": self.day, "disp": "blocked_card", "decoy": x.get("decoy_type", "")})
                continue
            ev = Event.from_dict({"id": x["txn_id"], "ts": x["ts"], "card": card, "amount": x["amount"], "country": x["country"],
                                  "device": x["device_id"], "channel": x["channel"], "mcc": x["mcc"]})
            o = self.rt.score_event(ev, self.card_hist[card], self.card_avg.get(card), self.card_dev)
            self.card_hist[card].append(ev)
            self.card_dev[ev.device].add(card)
            if o.disposition == "block" and not self.cfg.observe_only:
                self.card_blocked.add(card)
            self.fraud_log.append({"day": self.day, "label": x["label"], "amount": x["amount"], "fraud_type": x["fraud_type"],
                                   "disp": o.disposition, "decoy": x.get("decoy_type", "")})

    # ------------------------------------------------------------------ mesa step
    def step(self):
        self._apply_exits()
        self._market()
        self._screen()
        self._cards()
        self.agents_by_type[BankAgent].shuffle_do("step")
        self.agents_by_type[OrgAgent].shuffle_do("step")
        self.day += 1

    def run(self) -> Arena:
        for _ in range(self.w.cfg.days):
            self.step()
        return self
