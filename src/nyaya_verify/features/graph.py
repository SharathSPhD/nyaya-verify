"""Graph and flow facts from a scheme's raw transactions (pure functions, no I/O).

Input: transaction dicts with ts (ISO), src_account, dst_account, amount, payment_format,
src_country, dst_country. Output: typed facts a pack rule can read. Nothing here looks at labels or
typology fields: the facts are recomputed from the ledger rows only.
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import datetime

CASH = {"cash_deposit", "cash_withdrawal"}


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s)


def _num(x) -> float:
    return float(x)


def _cycle_length(edges: set[tuple[str, str]]) -> int:
    """Length of the longest simple cycle (graphs here are tiny: a scheme has at most ~25 edges)."""
    adj = defaultdict(set)
    for a, b in edges:
        if a != b:
            adj[a].add(b)
    best = 0

    def dfs(start, node, seen):
        nonlocal best
        for nxt in adj[node]:
            if nxt == start:
                best = max(best, len(seen))
            elif nxt not in seen and nxt > start:   # each cycle counted from its smallest node
                dfs(start, nxt, seen | {nxt})

    for s in sorted(adj):
        dfs(s, s, {s})
    return best


def _longest_chain(edges: set[tuple[str, str]]) -> int:
    adj = defaultdict(set)
    for a, b in edges:
        if a != b:
            adj[a].add(b)
    memo: dict[str, int] = {}

    def depth(n, seen):
        if n in memo and not seen:
            return memo[n]
        d = 0
        for m in adj[n]:
            if m not in seen:
                d = max(d, 1 + depth(m, seen | {m}))
        return d

    return max((depth(n, {n}) for n in list(adj)), default=0)


def flow_facts(txns: list[dict], threshold: float = 10_000.0) -> dict:
    tx = sorted(txns, key=lambda r: r["ts"])
    amt = [_num(r["amount"]) for r in tx]
    ts = [_t(r["ts"]) for r in tx]
    edges = {(r["src_account"], r["dst_account"]) for r in tx}
    inflow, outflow = defaultdict(float), defaultdict(float)
    senders, receivers = defaultdict(set), defaultdict(set)
    for r, a in zip(tx, amt):
        if r["src_account"] == r["dst_account"]:
            continue
        outflow[r["src_account"]] += a
        inflow[r["dst_account"]] += a
        senders[r["dst_account"]].add(r["src_account"])
        receivers[r["src_account"]].add(r["dst_account"])
    cash = [a for r, a in zip(tx, amt) if r["payment_format"] in CASH]
    cash_in = sum(cash)
    nonself_out = sum(outflow.values()) if not cash else sum(
        a for r, a in zip(tx, amt) if r["src_account"] != r["dst_account"])
    pivots = [n for n in inflow if outflow.get(n, 0) > 0]
    pivot_ratio, hold = 0.0, 0.0
    if pivots:
        p = max(pivots, key=lambda n: inflow[n])
        pivot_ratio = min(outflow[p], inflow[p]) / inflow[p]
        ins = [(t, a) for r, t, a in zip(tx, ts, amt) if r["dst_account"] == p and r["src_account"] != p]
        outs = [t for r, t in zip(tx, ts) if r["src_account"] == p and r["dst_account"] != p]
        gaps = []
        for to in outs:
            prev = [ti for ti, _ in ins if ti <= to]
            if prev:
                gaps.append((to - max(prev)).total_seconds() / 3600)
        hold = statistics.median(gaps) if gaps else 0.0
    window_h = (ts[-1] - ts[0]).total_seconds() / 3600 if ts else 0.0
    countries = {c for r in tx for c in (r.get("src_country", ""), r.get("dst_country", ""))}
    srt = sorted(amt)
    top_in = max(senders.values(), key=len, default=set())
    top_out = max(receivers.values(), key=len, default=set())
    return {
        "txn_count": len(tx), "total_amount": round(sum(amt), 2), "window_hours": round(window_h, 1),
        "cash_share": round(len(cash) / len(tx), 3) if tx else 0.0,
        "cash_below_threshold_share": round(sum(0.5 * threshold <= a < threshold for a in cash) / len(cash), 3) if cash else 0.0,
        "onward_to_cash_ratio": round(nonself_out / cash_in, 3) if cash_in else 0.0,
        "fan_in_width": len(top_in), "fan_out_width": len(top_out),
        "pass_through_ratio": round(pivot_ratio, 3), "median_hold_hours": round(hold, 1),
        "cycle_length": _cycle_length(edges), "chain_hops": _longest_chain(edges),
        "border_crossings": sum(r.get("src_country", "") != r.get("dst_country", "") for r in tx),
        "distinct_countries": len(countries),
        "identical_amount_share": round(max((amt.count(a) for a in set(amt)), default=0) / len(amt), 3) if amt else 0.0,
        "round_amount_share": round(sum(a == round(a, -3) for a in amt) / len(amt), 3) if amt else 0.0,
        "amount_median": srt[len(srt) // 2] if srt else 0.0,
        "amount_cv": round(statistics.pstdev(amt) / statistics.mean(amt), 3) if len(amt) > 1 and statistics.mean(amt) else 0.0,
    }


def price_ratio(txns: list[dict], benchmark_unit_value: float) -> float:
    """Median payment over the benchmark value of the goods (trade over/under-invoicing)."""
    a = sorted(_num(r["amount"]) for r in txns)
    return round(a[len(a) // 2] / benchmark_unit_value, 3) if a and benchmark_unit_value else 0.0


def ownership_hops(edges: list[tuple[str, str]], start: str, targets: set[str], max_hops: int = 4) -> int:
    """Shortest ownership/control path from `start` to any watchlist-linked owner (0 = none within max_hops)."""
    rev = defaultdict(set)
    for owner, owned in edges:
        rev[owned].add(owner)
    frontier, seen = {start}, {start}
    for h in range(1, max_hops + 1):
        frontier = {o for n in frontier for o in rev[n]} - seen
        if frontier & targets:
            return h
        seen |= frontier
    return 0
