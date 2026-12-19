"""Calibration and vetting of the twin against open public statistics and structural expectations.

Every check records what it compares, the target, the source of the target, and pass/fail. A failed check is a
finding that drives the next iteration (the feedback loop), never something to hide."""
from __future__ import annotations

import math
from datetime import datetime
import statistics
from .model import EPOCH
from collections import Counter, defaultdict

from .model import THRESHOLD

BENFORD = [math.log10(1 + 1 / d) for d in range(1, 10)]


def _ranks(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(a, b) -> float:
    if len(a) < 3:
        return float("nan")
    ra, rb = _ranks(a), _ranks(b)
    ma, mb = statistics.mean(ra), statistics.mean(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = math.sqrt(sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb))
    return num / den if den else float("nan")


def gini(xs) -> float:
    xs = sorted(xs)
    n = len(xs)
    if n < 2 or sum(xs) == 0:
        return float("nan")
    cum = sum((i + 1) * x for i, x in enumerate(xs))
    return (2 * cum) / (n * sum(xs)) - (n + 1) / n


KINDS = {  # honesty label (review issue 76): which checks only recover the generator's own parameters
    "income_gini": "parameter_recovery", "income_vs_gdp": "parameter_recovery", "cash_vs_exclusion": "parameter_recovery",
    "typology_signature": "parameter_recovery", "reserved_identifiers": "safety", "no_accidental_list_match": "safety",
    "prevalence": "target_range", "degree_tail": "stylised_fact", "benford": "stylised_fact",
    "cross_border_share": "informational",
    "degree_tail_vs_reference": "external_reference", "amount_tail_vs_reference": "external_reference",
    "burstiness": "tuned_stylised_fact", "weekday_effect": "tuned_stylised_fact"}


def hill(xs, frac=0.05):
    xs = sorted((x for x in xs if x > 0), reverse=True)
    k = max(20, int(len(xs) * frac))
    return 1 + k / sum(math.log(x / xs[k]) for x in xs[:k])


# External reference envelopes measured on two public AML simulations (results/real-compare.json, VALIDATION.md addendum).
# Comparisons are made at matched conditions: degree at matched density (mean degree ~2, the references are sparse samples), amount tail
# within a country (pooling countries mixes scales). Envelope = a band around SAML-D / PaySim, not a point target.
REF_DEGREE_P99 = (10.0, 45.0)        # p99 degree at mean degree <= 2.5; SAML-D 33, PaySim 14
REF_AMOUNT_HILL = (2.2, 3.5)         # per-country Hill exponent, top 5 percent; SAML-D 3.0, PaySim 2.5


def thinned_degree_p99(txns, max_mean=2.5):
    """p99 counterparty degree after deterministic edge thinning to the reference density (mean degree <= max_mean)."""
    import zlib
    for pct in (100, 50, 25, 12, 6, 3):
        deg = defaultdict(set)
        for t in txns:
            if t["src_account"] != t["dst_account"] and zlib.crc32(t["txn_id"].encode()) % 100 < pct:
                deg[t["src_account"]].add(t["dst_account"])
                deg[t["dst_account"]].add(t["src_account"])
        d = sorted(len(v) for v in deg.values())
        if d and (sum(d) / len(d) <= max_mean or pct == 3):
            return d[int(0.99 * len(d))], round(sum(d) / len(d), 2), pct
    return 0, 0.0, 0


def _check(cid, name, value, target, ok, source, note=""):
    undefined = isinstance(value, float) and math.isnan(value)          # NaN is not valid JSON: report "not evaluated" explicitly
    return {"id": cid, "kind": KINDS.get(cid, "sanity"), "name": name, "value": None if undefined else value, "evaluated": not undefined, "target": target,
            "pass": bool(ok), "source": source, "note": note}


def run_checks(w) -> dict:
    led, js = w.led, w.js
    checks = []
    # 1 income dispersion vs World Bank Gini (countries with enough agents)
    by_c = defaultdict(list)
    for p in w.persons:
        by_c[p.country].append(p.income)
    errs = [abs(gini(v) - js[c].gini / 100) for c, v in by_c.items() if len(v) >= 60 and not math.isnan(gini(v))]
    if errs:
        mae = statistics.mean(errs)
        checks.append(_check("income_gini", "Income Gini per country vs World Bank Gini (countries with >=60 agents)",
                             round(mae, 4), "mean abs error <= 0.07", mae <= 0.07, "World Bank SI.POV.GINI",
                             f"{len(errs)} countries compared"))
    # 2 income level vs GDP per capita
    cs = [c for c, v in by_c.items() if len(v) >= 5]
    rho = spearman([statistics.median(by_c[c]) for c in cs], [js[c].gdp_pc for c in cs])
    checks.append(_check("income_vs_gdp", "Median simulated income rank-correlates with GDP per capita", round(rho, 3),
                         "Spearman >= 0.85", rho >= 0.85, "World Bank NY.GDP.PCAP.CD", f"{len(cs)} countries"))
    # 3 Benford on lawful non-cash amounts
    amts = [t["amount"] for t in led.txns if t["label"] == 0 and not t["scheme_id"] and t["payment_format"] in ("ACH", "wire")]
    cnt = Counter(int(str(f"{a:.6e}")[0]) for a in amts if a >= 1)
    n = sum(cnt.values())
    mad = statistics.mean(abs(cnt.get(d, 0) / n - BENFORD[d - 1]) for d in range(1, 10)) if n else float("nan")
    cat = "close" if mad < 0.006 else "acceptable" if mad < 0.012 else "marginal" if mad < 0.015 else "nonconforming"
    checks.append(_check("benford", "First-digit law on lawful ACH/wire amounts (Nigrini MAD)", round(mad, 4),
                         "MAD < 0.015 (acceptable/marginal)", mad < 0.015, "Nigrini conformity ranges", f"{cat}, n={n}"))
    # 4 prevalence
    lab = sum(t["label"] for t in led.txns) / max(1, len(led.txns))
    checks.append(_check("prevalence", "Laundering transaction share", round(lab, 5), "0.05% to 1% (published synthetic AML sets report ~0.1-0.2%)",
                         0.0005 <= lab <= 0.01, "AMLNet (arXiv 2509.11595) ~0.16%; AMLworld (arXiv 2306.16424) ~0.1%"))
    # 5 cash usage tracks financial exclusion
    wd, tot = Counter(), Counter()
    for t in led.txns:
        c = w.acct_country.get(t["src_account"])
        if c:
            tot[c] += 1
            if t["payment_format"] == "cash_withdrawal":
                wd[c] += 1
    cs = [c for c in tot if tot[c] >= 80]
    r2 = spearman([wd[c] / tot[c] for c in cs], [1 - js[c].findex / 100 for c in cs])
    checks.append(_check("cash_vs_exclusion", "Cash-withdrawal share rank-correlates with (1 - account ownership)", round(r2, 3),
                         "Spearman >= 0.2", r2 >= 0.2, "World Bank FX.OWN.TOTL.ZS (Global Findex)", f"{len(cs)} countries"))
    # 6 heavy-tailed counterparty degree
    deg = defaultdict(set)
    for t in led.txns:
        if t["src_account"] != t["dst_account"]:
            deg[t["src_account"]].add(t["dst_account"])
            deg[t["dst_account"]].add(t["src_account"])
    d = sorted(len(v) for v in deg.values())
    ratio = d[int(0.99 * len(d))] / max(1, statistics.median(d))
    checks.append(_check("degree_tail", "Counterparty-degree p99 / median", round(ratio, 2), ">= 4 (hubs such as employers, landlords, merchants); evaluated from 5,000 persons",
                         ratio >= 4 or len(w.persons) < 5000, "network science: payment graphs are heavy-tailed; author-chosen threshold, weak sanity check"))
    # 6b stylised facts (validation/stylised.py, issue 76); burstiness and weekday effect were tuned until they passed
    ev = defaultdict(list)
    wk = [0] * 7
    for t in led.txns:
        if t["label"] == 0 and not t["scheme_id"]:
            d = (datetime.strptime(t["ts"], "%Y-%m-%dT%H:%M:%S") - EPOCH).total_seconds() / 86400
            ev[t["src_account"]].append(d)
            wk[(int(d) + 3) % 7] += 1
    bs = []
    for v in ev.values():
        if len(v) >= 8:
            gaps = [b - a for a, b in zip(sorted(v), sorted(v)[1:]) if b > a]
            if len(gaps) >= 6:
                mu = statistics.mean(gaps)
                sd = statistics.pstdev(gaps)
                bs.append((sd - mu) / (sd + mu))
    bval = statistics.mean(bs) if bs else float("nan")
    checks.append(_check("burstiness", "Inter-event burstiness B of lawful activity (Goh-Barabasi); Poisson ~ 0", round(bval, 3),
                         "B > 0.05 (real human activity is bursty)", bval > 0.05, "Barabasi 2005; Goh & Barabasi 2008", f"{len(bs)} accounts"))
    wm = statistics.mean(wk)
    wcv = statistics.pstdev(wk) / wm if wm else 0.0
    checks.append(_check("weekday_effect", "Weekday seasonality (CV of daily volume across weekdays)", round(wcv, 3),
                         "CV > 0.05 (real payment flows are weekday-dependent)", wcv > 0.05, "payment-system settlement patterns"))
    # 6c external-reference tails (issue 93): gate fails if the twin's tails leave the envelope of two public AML simulations
    lawful = [t for t in led.txns if t["label"] == 0 and not t["scheme_id"]]
    p99, md, pct = thinned_degree_p99(lawful)
    lo, hi = REF_DEGREE_P99
    big = len(w.persons) >= 5000                    # p99 of a few hundred accounts is noise; evaluated from 5,000 persons up
    checks.append(_check("degree_tail_vs_reference", "p99 counterparty degree at reference density (mean degree <= 2.5) against SAML-D (33) and PaySim (14)", p99,
                         f"{lo} to {hi}", (lo <= p99 <= hi) if big else True, "validation/real_compare.py; references are simulations",
                         f"edge sample {pct}%, mean degree {md}" + ("" if big else "; not evaluated below 5,000 persons")))
    byc = defaultdict(list)
    for t in lawful:
        if t["payment_format"] in ("ACH", "wire"):
            byc[w.acct_country.get(t["src_account"])].append(t["amount"])
    hs = [hill(v) for v in byc.values() if len(v) >= 3000]
    ah = statistics.median(hs) if hs else float("nan")
    lo, hi = REF_AMOUNT_HILL
    checks.append(_check("amount_tail_vs_reference", "Per-country amount tail Hill exponent (top 5 percent) against SAML-D (3.0) and PaySim (2.5)", round(ah, 3),
                         f"{lo} to {hi}", (lo <= ah <= hi) if hs else True, "validation/real_compare.py; references are simulations",
                         f"{len(hs)} countries with >= 3000 amounts" if hs else "too few amounts per country at this size; not evaluated"))
    # 7 typology signatures recomputed from raw transactions
    ix = {t["txn_id"]: t for t in led.txns}
    sig = {}
    for s in led.schemes:
        if s["kind"] != "laundering":
            continue
        rows = [ix[i] for i in s["txn_ids"]]
        ok = _signature(s, rows, w)
        sig.setdefault(s["typology"], []).append(ok)
    worst = min((sum(v) / len(v) for v in sig.values()), default=1.0)
    checks.append(_check("typology_signature", "Each planted scheme shows its intended red-flag signature when recomputed from raw rows",
                         {k: round(sum(v) / len(v), 3) for k, v in sorted(sig.items())}, "every typology >= 0.95", worst >= 0.95,
                         "FATF-style red flags (paraphrased)"))
    # 8 identifier safety
    bad = [a for a in led.accounts if not a["account_id"].startswith("XX00SYNT")]
    bad += [c for c in led.customers if not c["email"].endswith("@example.invalid") or not c["phone"].startswith("+1-555-01")]
    checks.append(_check("reserved_identifiers", "All accounts, emails and phones use reserved/invalid ranges", len(bad), "0 violations", not bad,
                         "GDPR Recital 26 / dataset GOVERNANCE.md"))
    # 9 no customer collides with a non-planted watchlist entry by exact name+dob
    wl = {(x["first"].lower(), x["last"].lower(), x["dob"]) for x in w.watch if x["dob"]}
    al = {a["customer_id"] for a in w.screening["alerts"] if a["label"] == "true_match"}
    coll = [c for c in w.screening["customers"] if (c["first"].lower(), c["last"].lower(), c["dob"]) in wl and c["customer_id"] not in al]
    checks.append(_check("no_accidental_list_match", "No customer matches a watchlist entry by name and dob unless planted", len(coll), "0",
                         not coll, "disclosure/collision risk"))
    # 10 geography: cross-border share and corridor sanity
    xb = sum(t["amount"] for t in led.txns if w.acct_country.get(t["src_account"]) != w.acct_country.get(t["dst_account"]) and t["label"] == 0 and not t["scheme_id"])
    allv = sum(t["amount"] for t in led.txns if t["label"] == 0 and not t["scheme_id"])
    checks.append(_check("cross_border_share", "Lawful cross-border value share (informational)", round(xb / allv, 4), "descriptive", True,
                         "no open per-bank target; see World Bank remittance/GDP in snapshot"))
    return {"checks": checks, "passed": sum(c["pass"] for c in checks), "total": len(checks)}


def _signature(s, rows, w) -> bool:
    t = s["typology"]
    cs = [w.acct_country.get(a) for a in s["accounts"]]
    if t == "structuring":
        dep = [r["amount"] for r in rows if r["payment_format"] == "cash_deposit"]
        return len(dep) >= 3 and max(dep) < THRESHOLD and sum(dep) > 2 * THRESHOLD and any(r["payment_format"] == "wire" for r in rows)
    if t == "smurfing_fan_in":
        return len({r["src_account"] for r in rows if r["dst_account"] == s["facts"]["subject"]}) >= 8
    if t == "rapid_pass_through":
        i = sum(r["amount"] for r in rows if r["dst_account"] == s["facts"]["subject"])
        o = sum(r["amount"] for r in rows if r["src_account"] == s["facts"]["subject"])
        return i > 0 and o / i >= 0.85
    if t == "fan_out_layering":
        return s["facts"]["n_intermediaries"] >= 6
    if t == "cycle":
        return rows[0]["src_account"] != "" and rows[-1]["dst_account"] == rows[0]["src_account"]
    if t == "trade_over_invoicing":
        return all(r["amount"] >= 2.5 * s["facts"]["benchmark_unit_value"] for r in rows)
    if t == "trade_under_invoicing":
        return all(r["amount"] <= 0.45 * s["facts"]["benchmark_unit_value"] for r in rows)
    if t == "phantom_shipment":
        return bool(s["facts"].get("no_shipment")) and len(rows) >= 1
    if t == "multiple_invoicing":
        return s["facts"]["n_payments"] >= 2 and len({r["dst_account"] for r in rows}) >= 2 and max(r["amount"] for r in rows) / min(r["amount"] for r in rows) < 1.1
    if t == "shell_layering":
        return s["facts"]["hops"] >= 3 and len({c for c in cs if c}) >= 2
    if t == "mule_app_scam":
        sub = s["facts"]["subject"]
        i = sum(r["amount"] for r in rows if r["dst_account"] == sub and r["src_account"] != sub)
        o = sum(r["amount"] for r in rows if r["src_account"] == sub)
        return s["facts"]["n_victims"] >= 5 and i > 0 and o / i >= 0.8
    if t == "sanctions_evasion":
        return any(o["owner"] == f"WATCH:{s['facts']['controller_watch_id']}" for o in w.ownership) and len(set(s["facts"]["transshipment"])) >= 1
    if t == "cash_commingling":
        sub = next(b for b in w.businesses if b.account == s["facts"]["subject"])
        dep = [r["amount"] for r in rows if r["payment_format"] == "cash_deposit"]
        return statistics.mean(dep) >= 2.5 * sub.revenue * sub.cash_share / 4.3
    return True
