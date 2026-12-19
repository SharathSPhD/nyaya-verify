"""Per-transaction adapter: the live bank decision pipeline as a monitor callable for the twin.

    monitor = LiveMonitor(models={"aml": tier}, agent="scripted", verify=True)
    flagged = monitor(txns, monthly_income)        # {txn_id: {scenario, ...}}  (same contract as AMLMonitor-based monitors)

A transaction is flagged when it belongs to an alert on an account whose case the agent decided `file_sar` and (with
`verify=True`) the Nyaya verifier accepted. One call evaluates the whole list as a single review window: account-level
decisions mapped back to the alert's transaction ids. Unlike the Arena, the callable has no bank structure, so every
account is seen with all its counterparties (an upper bound on what a single bank sees). Account age is the days since
the account's first transaction in the list plus `age_floor_days`, because the contract carries no KYC data.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from ..adapters.base import get_adapter
from ..builtin import builtin_features, load_builtin
from ..core.verifier import Verifier, VerifierConfig
from ..regtech.aml import AMLConfig, AMLMonitor, Txn
from ..regtech.pipeline import AMLOutcome, RegTech, _combine
from .agents import ABSTAIN, make_agent
from .cases import build_aml_case


class LiveMonitor:
    def __init__(self, models: dict | None = None, agent: str = "scripted", verify: bool = True, pack: str = "aml_live",
                 llm=None, age_floor_days: int = 365, max_repair_rounds: int = 2):
        self.mon, self.models, self.verify, self.floor = AMLMonitor(AMLConfig()), models or {}, verify, age_floor_days
        self.rt = RegTech.from_config(None)
        self.rt.monitor, self.rt.models = self.mon, dict(self.models)
        self.pack = load_builtin(pack)
        self.agent = make_agent(agent, self.pack, llm)
        self.verifier = Verifier(self.pack, VerifierConfig())
        self.adapter, self.fs, self.rounds = get_adapter("json"), builtin_features(), max_repair_rounds
        self.last: dict = {}
        self.errors: list[str] = []

    def __call__(self, txns: list[Txn], monthly_income: dict[str, float] | None = None) -> dict[str, set[str]]:
        inc = monthly_income or {}
        alerts = self.mon.analyze(txns, inc)
        if not alerts:
            return {}
        now = max(t.ts for t in txns) + timedelta(days=1)
        by: dict[str, list] = defaultdict(list)
        for a in alerts:
            for acc in {a.account, *a.details.get("accounts", [])}:
                by[acc].append(a)
        per: dict[str, list[Txn]] = defaultdict(list)
        first = {}
        for t in txns:
            for x in {t.src, t.dst}:
                per[x].append(t)
                first[x] = min(first.get(x, t.ts), t.ts)
        cases, outs = {}, {}
        for acct, al in sorted(by.items()):
            txs = per[acct]
            feats = self.mon.account_features(txs, acct, inc.get(acct))
            rule = max(a.score for a in al)
            ml = self.models["aml"].score(feats) if "aml" in self.models else None
            score = _combine(rule, ml, self.rt.combine)
            disp = "alert" if score >= max(self.rt.review_at, 0.8) else "review" if score >= self.rt.review_at else "clear"
            out = AMLOutcome(acct, al, feats, ml, score, disp, self.rt.assess_case(txs, al))
            cases[acct] = build_aml_case(self.fs, acct, acct, txs, now, first[acct] - timedelta(days=self.floor), "", float(inc.get(acct, 0)), [], out)
            outs[acct] = out
        by_id = {c.id: a for a, c in cases.items()}
        res = self.agent.decide_many(list(cases.values()))
        sar: set[str] = set()
        todo = dict(res)
        for rnd in range(self.rounds + 1):
            retry = []
            for cid, o in todo.items():
                if o.kind == ABSTAIN:
                    continue
                try:
                    arg = self.adapter.to_argument(o, cases[by_id[cid]])
                except Exception as e:  # noqa: BLE001  (malformed agent output: no action, recorded)
                    self.errors.append(f"{cid}: {type(e).__name__}")
                    arg = None
                if arg is None:
                    continue
                if not self.verify:
                    if arg.nigamana.decision == "file_sar":
                        sar.add(by_id[cid])
                    continue
                tr = self.verifier.verify(cases[by_id[cid]], arg)
                if tr.verdict == "accept" and arg.nigamana.decision == "file_sar":
                    sar.add(by_id[cid])
                elif tr.verdict == "repair" and rnd < self.rounds:
                    retry.append((cases[by_id[cid]], o, tr.findings))
            if not retry:
                break
            todo = self.agent.revise_many(retry)
        self.last = {"cases": len(cases), "sar_accounts": sorted(sar)}
        flagged: dict[str, set[str]] = defaultdict(set)
        for acct in sar:
            for a in by[acct]:
                for tid in a.txn_ids:
                    flagged[tid].add(a.scenario)
        return dict(flagged)
