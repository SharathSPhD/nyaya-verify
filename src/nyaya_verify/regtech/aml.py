"""AML transaction-monitoring service: scenario rules + graph algorithms (software layer, deterministic).

Scenarios (all thresholds in `AMLConfig`, loadable from configs/regtech.yaml):
  structuring       repeated cash-in just under a reporting threshold that sums over it in a window
  pass_through      inflow quickly followed by outflow of most of it (rapid movement, no retained balance)
  fan_in / fan_out  many distinct counterparties paying in / receiving from one account in a window
  velocity          too many transactions or too much value in a window
  profile_mismatch  inflow far above declared monthly income
  round_trip        funds returning to the origin through a short cycle (graph)
  layering_chain    a path of >= k hops with near-constant amounts inside a time bound (graph)
Every alert lists the transaction ids that triggered it.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

CASH_IN = {"cash_deposit"}
CASH_OUT = {"cash_withdrawal"}


@dataclass
class Txn:
    id: str
    ts: datetime
    src: str
    dst: str
    amount: float
    fmt: str = "wire"                    # cash_deposit | cash_withdrawal | wire | ach | card

    @classmethod
    def from_dict(cls, d: dict) -> Txn:
        ts = d["ts"] if isinstance(d["ts"], datetime) else datetime.fromisoformat(d["ts"])
        return cls(str(d["id"]), ts, d["src"], d["dst"], float(d["amount"]), d.get("fmt", "wire"))


@dataclass
class AMLConfig:
    report_threshold: float = 10000.0
    structuring_band: float = 0.15       # deposits in [t*(1-band), t)
    structuring_min_count: int = 3
    structuring_window_days: int = 7
    pass_through_window_hours: int = 48
    pass_through_ratio: float = 0.8
    pass_through_min_amount: float = 5000.0
    fan_min_counterparties: int = 5
    fan_window_days: int = 7
    velocity_max_count: int = 30
    velocity_max_amount: float = 100000.0
    velocity_window_days: int = 1
    profile_factor: float = 3.0
    cycle_max_len: int = 4
    cycle_window_days: int = 14
    cycle_min_amount: float = 1000.0
    structuring_agg_min_count: int = 4   # cash aggregation (CTR style): sub-threshold deposits summing past the threshold
    structuring_agg_window_days: int = 7
    fan_long_window_days: int = 30       # slow fan-in/out: same counterparty count over a longer horizon
    fan_long_min_counterparties: int = 5
    chain_min_hops: int = 3
    chain_max_gap_days: float = 0.0      # >0: per-hop gap bound instead of a total window (slow relays)
    chain_total_window_days: int = 30
    change_min_history: int = 5          # behaviour change: own-history baseline before a deviation counts
    change_z: float = 3.0
    change_ratio: float = 3.0            # and the amount must exceed this multiple of the baseline median
    change_new_counterparties: int = 3   # new counterparties in the deviating window
    change_window_days: int = 7
    chain_amount_tolerance: float = 0.15
    chain_window_days: int = 7
    chain_min_amount: float = 1000.0
    over_invoice_factor: float = 3.0
    ignore_formats: tuple[str, ...] = ("card",)

    @classmethod
    def from_dict(cls, d: dict | None) -> AMLConfig:
        d = d or {}
        return cls(**{k: (tuple(v) if isinstance(v, list) else v) for k, v in d.items()
                      if k in cls.__dataclass_fields__})


@dataclass
class Alert:
    scenario: str
    account: str
    score: float                         # 0..1 scenario strength
    txn_ids: list[str]
    window_start: datetime
    window_end: datetime
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"scenario": self.scenario, "account": self.account, "score": round(self.score, 4),
                "txn_ids": self.txn_ids, "window_start": self.window_start.isoformat(),
                "window_end": self.window_end.isoformat(), "details": self.details}


class AMLMonitor:
    def __init__(self, config: AMLConfig | None = None):
        self.cfg = config or AMLConfig()

    # ------------------------------------------------------------------ helpers
    def _prep(self, txns: list[Txn]) -> list[Txn]:
        return sorted((t for t in txns if t.fmt not in self.cfg.ignore_formats), key=lambda t: (t.ts, t.id))

    @staticmethod
    def _inbound(txns: list[Txn]) -> dict[str, list[Txn]]:
        d: dict[str, list[Txn]] = defaultdict(list)
        for t in txns:
            d[t.dst].append(t)
        return d

    @staticmethod
    def _outbound(txns: list[Txn]) -> dict[str, list[Txn]]:
        d: dict[str, list[Txn]] = defaultdict(list)
        for t in txns:
            d[t.src].append(t)
        return d

    # ------------------------------------------------------------------ rule scenarios
    def structuring(self, txns: list[Txn]) -> list[Alert]:
        c = self.cfg
        lo = c.report_threshold * (1 - c.structuring_band)
        out = []
        for acct, ins in self._inbound(txns).items():
            dep = [t for t in ins if t.fmt in CASH_IN and lo <= t.amount < c.report_threshold]
            w = timedelta(days=c.structuring_window_days)
            i = 0
            best: list[Txn] = []
            for j in range(len(dep)):
                while dep[j].ts - dep[i].ts > w:
                    i += 1
                if j - i + 1 > len(best):
                    best = dep[i:j + 1]
            if len(best) >= c.structuring_min_count and sum(t.amount for t in best) >= c.report_threshold:
                out.append(Alert("structuring", acct, min(1.0, len(best) / (2 * c.structuring_min_count) + 0.5),
                                 [t.id for t in best], best[0].ts, best[-1].ts,
                                 {"count": len(best), "total": round(sum(t.amount for t in best), 2)}))
                continue
            # cash aggregation (CTR-style): repeated sub-threshold cash deposits that together pass the threshold
            agg = [t for t in ins if t.fmt in CASH_IN and t.amount < c.report_threshold]
            wa = timedelta(days=c.structuring_agg_window_days)
            i, run, top = 0, 0.0, None
            for j in range(len(agg)):
                run += agg[j].amount
                while agg[j].ts - agg[i].ts > wa:
                    run -= agg[i].amount
                    i += 1
                if j - i + 1 >= c.structuring_agg_min_count and run >= c.report_threshold and \
                        (top is None or j - i > top[1] - top[0]):
                    top = (i, j, run)
            if top:
                seg = agg[top[0]:top[1] + 1]
                out.append(Alert("structuring", acct, min(1.0, len(seg) / (2 * c.structuring_agg_min_count) + 0.5),
                                 [t.id for t in seg], seg[0].ts, seg[-1].ts,
                                 {"count": len(seg), "total": round(top[2], 2), "mode": "cash_aggregation", "extended": True}))
        return out

    def pass_through(self, txns: list[Txn]) -> list[Alert]:
        c = self.cfg
        outs = self._outbound(txns)
        w = timedelta(hours=c.pass_through_window_hours)
        res = []
        for acct, ins in self._inbound(txns).items():
            o = outs.get(acct, [])
            if not o:
                continue
            for k, t in enumerate(ins):
                if t.amount < c.pass_through_min_amount:
                    continue
                win_in = [x for x in ins if t.ts <= x.ts <= t.ts + w]
                total_in = sum(x.amount for x in win_in)
                win_out = [x for x in o if t.ts <= x.ts <= t.ts + 2 * w]
                total_out = sum(x.amount for x in win_out)
                if total_in >= c.pass_through_min_amount and total_out >= c.pass_through_ratio * total_in:
                    ids = [x.id for x in win_in] + [x.id for x in win_out]
                    res.append(Alert("pass_through", acct, min(1.0, total_out / total_in / 1.2), ids, t.ts,
                                     max(x.ts for x in win_out),
                                     {"in": round(total_in, 2), "out": round(total_out, 2)}))
                    break
        return res

    def fan(self, txns: list[Txn]) -> list[Alert]:
        c = self.cfg
        res = []
        inb, outb = self._inbound(txns), self._outbound(txns)
        for days, need, tag in ((c.fan_window_days, c.fan_min_counterparties, "short"),
                                (c.fan_long_window_days, c.fan_long_min_counterparties, "long")):
            if tag == "long" and days <= c.fan_window_days:
                continue
            w = timedelta(days=days)
            for name, grp, cp in (("fan_in", inb, lambda t: t.src), ("fan_out", outb, lambda t: t.dst)):
                for acct, rows in grp.items():
                    if tag == "long" and len(rows) < need:
                        continue
                    i, best = 0, (0, 0, 0)
                    for j in range(len(rows)):
                        while rows[j].ts - rows[i].ts > w:
                            i += 1
                        n = len({cp(x) for x in rows[i:j + 1]})
                        if n > best[0]:
                            best = (n, i, j)
                    if best[0] >= need:
                        seg = rows[best[1]:best[2] + 1]
                        res.append(Alert(name, acct, min(1.0, best[0] / (2 * need) + 0.5),
                                         [x.id for x in seg], seg[0].ts, seg[-1].ts,
                                         {"counterparties": best[0], "horizon_days": days, **({"extended": True} if tag == "long" else {})}))
        # one alert per (scenario, account): keep the shorter horizon when both fire
        seen: dict[tuple, Alert] = {}
        for a in res:
            seen.setdefault((a.scenario, a.account), a)
        return list(seen.values())

    def behaviour_change(self, txns: list[Txn]) -> list[Alert]:
        """Departure from the account's own history (profile-deviation monitoring): an outbound amount far above
        the account's baseline (robust z on median/MAD and a multiple of the median) while it reaches
        counterparties it had not used before."""
        c = self.cfg
        w = timedelta(days=c.change_window_days)
        res = []
        for acct, rows in self._outbound(txns).items():
            if len(rows) <= c.change_min_history:
                continue
            for k in range(c.change_min_history, len(rows)):
                hist = [x.amount for x in rows[:k]]
                med = sorted(hist)[len(hist) // 2]
                mad = sorted(abs(a - med) for a in hist)[len(hist) // 2] or max(1.0, 0.1 * med)
                t = rows[k]
                z = 0.6745 * (t.amount - med) / mad
                if z < c.change_z or t.amount < c.change_ratio * med:
                    continue
                known = {x.dst for x in rows[:k]}
                recent = [x for x in rows[k:] if x.ts - t.ts <= w]
                fresh = {x.dst for x in recent} - known
                if len(fresh) >= c.change_new_counterparties:
                    res.append(Alert("behaviour_change", acct, min(1.0, 0.5 + z / (4 * c.change_z)),
                                     [x.id for x in recent], t.ts, recent[-1].ts,
                                     {"z": round(z, 2), "baseline_median": round(med, 2), "new_counterparties": len(fresh), "extended": True}))
                    break
        return res

    def velocity(self, txns: list[Txn]) -> list[Alert]:
        c = self.cfg
        w = timedelta(days=c.velocity_window_days)
        by: dict[str, list[Txn]] = defaultdict(list)
        for t in txns:
            by[t.src].append(t)
            by[t.dst].append(t)
        res = []
        for acct, rows in by.items():
            i = 0
            for j in range(len(rows)):
                while rows[j].ts - rows[i].ts > w:
                    i += 1
                seg = rows[i:j + 1]
                cnt, amt = len(seg), sum(x.amount for x in seg)
                if cnt > c.velocity_max_count or amt > c.velocity_max_amount:
                    res.append(Alert("velocity", acct, min(1.0, max(cnt / c.velocity_max_count,
                                                                    amt / c.velocity_max_amount) / 2),
                                     [x.id for x in seg], seg[0].ts, seg[-1].ts,
                                     {"count": cnt, "amount": round(amt, 2)}))
                    break
        return res

    def profile_mismatch(self, txns: list[Txn], monthly_income: dict[str, float]) -> list[Alert]:
        res = []
        for acct, ins in self._inbound(txns).items():
            inc = monthly_income.get(acct)
            if not inc:
                continue
            days = max(1.0, (ins[-1].ts - ins[0].ts).total_seconds() / 86400)
            monthly = sum(t.amount for t in ins) * 30 / max(days, 30)
            if monthly > self.cfg.profile_factor * inc:
                res.append(Alert("profile_mismatch", acct, min(1.0, monthly / (2 * self.cfg.profile_factor * inc)
                                                               + 0.5), [t.id for t in ins], ins[0].ts, ins[-1].ts,
                                 {"monthly_inflow": round(monthly, 2), "declared": inc}))
        return res

    def over_invoicing(self, txns: list[Txn], benchmarks: dict[str, float]) -> list[Alert]:
        """Trade-based laundering signal: a payment far above the market/benchmark value for the invoiced goods.
        `benchmarks` maps txn id -> benchmark amount (from invoices, customs or price databases)."""
        res = []
        for t in txns:
            b = benchmarks.get(t.id)
            if b and t.amount >= self.cfg.over_invoice_factor * b:
                res.append(Alert("over_invoicing", t.src, min(1.0, 0.5 + t.amount / (self.cfg.over_invoice_factor * b * 4)),
                                 [t.id], t.ts, t.ts, {"amount": t.amount, "benchmark": b, "ratio": round(t.amount / b, 2)}))
        return res

    # ------------------------------------------------------------------ graph algorithms
    def graph(self, txns: list[Txn]) -> dict[str, dict[str, list[Txn]]]:
        g: dict[str, dict[str, list[Txn]]] = defaultdict(lambda: defaultdict(list))
        for t in txns:
            if t.src != t.dst and t.fmt not in CASH_IN | CASH_OUT:
                g[t.src][t.dst].append(t)
        return g

    def round_trips(self, txns: list[Txn]) -> list[Alert]:
        """Simple cycles of length <= cycle_max_len whose edges are time-ordered inside the window."""
        c = self.cfg
        g = self.graph([t for t in txns if t.amount >= c.cycle_min_amount])
        w = timedelta(days=c.cycle_window_days)
        found: dict[tuple, Alert] = {}

        def dfs(start, node, path, edges, t_prev):
            for nxt, es in g.get(node, {}).items():
                for e in es:
                    if (t_prev is not None and e.ts < t_prev) or (edges and e.ts - edges[0].ts > w):
                        continue
                    if nxt == start and len(path) >= 2:
                        key = tuple(sorted(path))
                        if key not in found:
                            ee = [*edges, e]
                            found[key] = Alert("round_trip", start, min(1.0, 0.6 + 0.1 * len(path)),
                                               [x.id for x in ee], ee[0].ts, ee[-1].ts,
                                               {"accounts": list(path), "amount": round(min(x.amount for x in ee), 2)})
                        break
                    if nxt not in path and nxt > start and len(path) < c.cycle_max_len:
                        dfs(start, nxt, [*path, nxt], [*edges, e], e.ts)
                        break

        for s in sorted(g):
            dfs(s, s, [s], [], None)
        return list(found.values())

    def layering_chains(self, txns: list[Txn]) -> list[Alert]:
        """Paths of >= chain_min_hops transfers, time-increasing, amounts within tolerance of each other."""
        c = self.cfg
        g = self.graph([t for t in txns if t.amount >= c.chain_min_amount])
        slow = c.chain_max_gap_days > 0
        w = timedelta(days=c.chain_total_window_days if slow else c.chain_window_days)
        gap = timedelta(days=c.chain_max_gap_days) if slow else None
        found: dict[tuple, Alert] = {}

        def dfs(path, edges):
            last = edges[-1]
            ext = False
            for nxt, es in g.get(path[-1], {}).items():
                if nxt in path:
                    continue
                for e in es:
                    if last.ts <= e.ts and e.ts - edges[0].ts <= w and (gap is None or e.ts - last.ts <= gap) and \
                            abs(e.amount - last.amount) <= c.chain_amount_tolerance * last.amount:
                        ext = True
                        dfs([*path, nxt], [*edges, e])
                        break
            if not ext and len(edges) >= c.chain_min_hops:
                key = tuple(path)
                found[key] = Alert("layering_chain", path[0], min(1.0, 0.5 + 0.1 * len(edges)),
                                   [x.id for x in edges], edges[0].ts, edges[-1].ts,
                                   {"accounts": path, "hops": len(edges)})

        for s in sorted(g):
            for nxt, es in g[s].items():
                for e in es:
                    dfs([s, nxt], [e])
        # keep only maximal chains (drop sub-paths)
        keys = list(found)
        return [a for k, a in found.items()
                if not any(k != o and len(o) > len(k) and any(o[i:i + len(k)] == k for i in range(len(o)))
                           for o in keys)]

    def pagerank(self, txns: list[Txn], damping: float = 0.85, iters: int = 30) -> dict[str, float]:
        """Value-weighted PageRank over the transfer graph (hub accounts that collect or distribute)."""
        g = self.graph(txns)
        nodes = sorted({*g, *(d for v in g.values() for d in v)})
        if not nodes:
            return {}
        w = {s: {d: sum(t.amount for t in es) for d, es in v.items()} for s, v in g.items()}
        out_tot = {s: sum(v.values()) for s, v in w.items()}
        pr = {n: 1 / len(nodes) for n in nodes}
        for _ in range(iters):
            new = {n: (1 - damping) / len(nodes) for n in nodes}
            sink = sum(pr[n] for n in nodes if not out_tot.get(n))
            for s, v in w.items():
                for d, a in v.items():
                    new[d] += damping * pr[s] * a / out_tot[s]
            for n in nodes:
                new[n] += damping * sink / len(nodes)
            pr = new
        return pr

    def components(self, txns: list[Txn]) -> list[set[str]]:
        """Weakly connected components of the transfer graph (candidate networks)."""
        parent: dict[str, str] = {}

        def find(x):
            parent.setdefault(x, x)
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        for t in txns:
            if t.fmt in CASH_IN | CASH_OUT:
                continue
            parent[find(t.src)] = find(t.dst)
        comp: dict[str, set[str]] = defaultdict(set)
        for n in list(parent):
            comp[find(n)].add(n)
        return sorted(comp.values(), key=lambda s: (-len(s), min(s)))

    # ------------------------------------------------------------------ orchestration
    def analyze(self, txns: list[Txn], monthly_income: dict[str, float] | None = None,
                benchmarks: dict[str, float] | None = None) -> list[Alert]:
        tx = self._prep(txns)
        alerts = [*self.structuring(tx), *self.pass_through(tx), *self.fan(tx), *self.velocity(tx),
                  *self.profile_mismatch(tx, monthly_income or {}), *self.round_trips(tx),
                  *self.layering_chains(tx), *self.over_invoicing(tx, benchmarks or {}), *self.behaviour_change(tx)]
        return sorted(alerts, key=lambda a: (-a.score, a.scenario, a.account))

    def account_features(self, txns: list[Txn], account: str, monthly_income: float | None = None) -> dict[str, float]:
        """GFP-style per-account features for the ML tier (no account ids)."""
        c = self.cfg
        tx = self._prep(txns)
        ins = [t for t in tx if t.dst == account]
        outs = [t for t in tx if t.src == account]
        cash_in = [t for t in ins if t.fmt in CASH_IN]
        tin, tout = sum(t.amount for t in ins), sum(t.amount for t in outs)
        near = [t for t in cash_in
                if c.report_threshold * (1 - c.structuring_band) <= t.amount < c.report_threshold]
        wire_in = [t for t in ins if t.fmt not in CASH_IN]
        alerts = {a.scenario for a in self.analyze(tx, {account: monthly_income} if monthly_income else None)
                  if a.account == account or account in a.details.get("accounts", [])}
        return {
            "n_in": float(len(ins)), "n_out": float(len(outs)), "total_in": tin, "total_out": tout,
            "pass_ratio": min(tout / tin, 2.0) if tin else 0.0,
            "cash_in_share": sum(t.amount for t in cash_in) / tin if tin else 0.0,
            "near_threshold_cash": float(len(near)),
            "distinct_senders": float(len({t.src for t in wire_in})),
            "distinct_receivers": float(len({t.dst for t in outs})),
            "mean_in": tin / len(ins) if ins else 0.0,
            "max_in": max((t.amount for t in ins), default=0.0),
            "income_ratio": tin / monthly_income if monthly_income else 0.0,
            **{f"rule_{s}": float(s in alerts) for s in
               ("structuring", "pass_through", "fan_in", "fan_out", "velocity", "round_trip", "layering_chain")},
        }
