"""Docking (Axtell et al. 1996): do two independent implementations of the same conceptual model give the same
distributions? Same population per seed; behaviour differs by implementation; compare to the within-engine noise floor."""
from __future__ import annotations

import json
import math
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy import stats

sys.path.insert(0, str(Path(__file__).parent))
from mesa_twin import TwinModel  # noqa: E402

from fintwin.calibrate import BENFORD, gini, spearman  # noqa: E402
from fintwin.world import Config, build_world, run_baseline  # noqa: E402

FORMATS = ["ACH", "DD", "wire", "card_purchase", "cash_deposit", "cash_withdrawal"]


def rows_custom(w):
    return [(t["ts"], t["src_account"], t["dst_account"], t["amount"], t["payment_format"]) for t in w.led.txns], None


def run_pair(seed: int, n: int, days: int, params=None):
    cfg = Config(seed=seed, n_persons=n, days=days)
    w = build_world(cfg)
    t0 = time.time()
    mm = TwinModel(w, seed=seed * 101 + 1, params=params)
    mm.run(days)
    t_mesa = time.time() - t0
    mesa_rows, st_m = mm.settled()
    t0 = time.time()
    run_baseline(w)
    t_cust = time.time() - t0
    st_c = dict(w.settlement_stats)
    from fintwin.model import EPOCH
    cust_rows = [((datetime_to_day(t["ts"], EPOCH)), t["src_account"], t["dst_account"], t["amount"], t["payment_format"]) for t in w.led.txns]
    # same-population replicates (engine rng only) give the noise floor for 'same model, same population'
    mrep = TwinModel(w, seed=seed * 101 + 7, params=params)
    mrep.run(days)
    w.led.txns = []
    w.led._n = 0
    w.cfg.seed = seed + 5000
    run_baseline(w)
    cust_rep = [((datetime_to_day(t["ts"], EPOCH)), t["src_account"], t["dst_account"], t["amount"], t["payment_format"]) for t in w.led.txns]
    w.cfg.seed = seed
    mm.rep_rows = (cust_rep, mrep.settled()[0])
    mm.stats = (st_c, st_m)
    return w, cust_rows, mesa_rows, t_cust, t_mesa, mm


def datetime_to_day(ts, EPOCH):
    from datetime import datetime
    return (datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S") - EPOCH).total_seconds() / 86400


def metrics(w, rows, days):
    by = defaultdict(list)
    for d, s, t, a, f in rows:
        by[f].append(a)
    cnt = {f: len(by[f]) for f in FORMATS}
    amts = {f: np.array(by[f]) for f in FORMATS}
    out_deg, in_deg = defaultdict(set), defaultdict(set)
    vol = defaultdict(float)
    for d, s, t, a, f in rows:
        if s != t:
            out_deg[s].add(t)
            in_deg[t].add(s)
        vol[s] += a
    od = np.array([len(v) for v in out_deg.values()])
    idg = np.array([len(v) for v in in_deg.values()])
    dom = np.bincount([int(d) % 30 for d, *_ in rows], minlength=30) / max(1, len(rows))
    wk = np.bincount([int(d) % 7 for d, *_ in rows], minlength=7) / max(1, len(rows))
    ben = [a for d, s, t, a, f in rows if f in ("ACH", "wire") and a >= 1]
    c = Counter(int(f"{a:.6e}"[0]) for a in ben)
    n = sum(c.values())
    mad = statistics.mean(abs(c.get(k, 0) / n - BENFORD[k - 1]) for k in range(1, 10))
    wd, tot = Counter(), Counter()
    for d, s, t, a, f in rows:
        cc = w.acct_country[s]
        tot[cc] += 1
        wd[cc] += f == "cash_withdrawal"
    cs = [x for x in tot if tot[x] >= 80]
    rho = spearman([wd[x] / tot[x] for x in cs], [1 - w.js[x].findex / 100 for x in cs])
    return dict(counts=cnt, total=len(rows), amts=amts, od=od, idg=idg, dom=dom, wk=wk, benford_mad=mad,
                vol_gini=gini(list(vol.values())), deg_ratio=float(np.percentile(np.concatenate([od, idg]), 99) / max(1, np.median(np.concatenate([od, idg])))),
                cash_vs_excl=rho)


def ks(a, b):
    return float(stats.ks_2samp(a, b).statistic)


def main(seeds=8, n=3000, days=150, out="twin/results/mesa-docking.json"):
    runs = []
    for s in range(1, seeds + 1):
        w, cr, mr, tc, tm, mm = run_pair(s, n, days)
        dr = lambda st: st.get("declined_total", 0) / max(1, st["executed"] + st.get("declined_total", 0))  # noqa: E731
        mc, mm_ = metrics(w, cr, days), metrics(w, mr, days)
        mc["decline_rate"], mm_["decline_rate"] = dr(mm.stats[0]), dr(mm.stats[1])
        runs.append(dict(custom=mc, mesa=mm_, t_custom=tc, t_mesa=tm,
                         custom_rep=metrics(w, mm.rep_rows[0], days), mesa_rep=metrics(w, mm.rep_rows[1], days)))
        print("seed", s, "custom", len(cr), "mesa", len(mr), flush=True)
    res = {"seeds": seeds, "n_persons": n, "days": days, "tests": {}}
    # 1 aggregate counts, TOST equivalence on log ratio (margin +-5%)
    for f in FORMATS + ["total"]:
        c = np.array([r["custom"]["total"] if f == "total" else r["custom"]["counts"][f] for r in runs], float)
        m = np.array([r["mesa"]["total"] if f == "total" else r["mesa"]["counts"][f] for r in runs], float)
        lr = np.log(m / c)
        se = lr.std(ddof=1) / math.sqrt(len(lr))
        mean = lr.mean()
        margin = math.log(1.05)
        t1 = (mean + margin) / se
        t2 = (margin - mean) / se
        p = max(1 - stats.t.cdf(t1, len(lr) - 1), 1 - stats.t.cdf(t2, len(lr) - 1))
        tcrit = stats.t.ppf(0.975, len(lr) - 1)
        res["tests"][f"count_{f}"] = dict(mean_ratio=round(math.exp(mean), 4), ci95_ratio=[round(math.exp(mean - tcrit * se), 4), round(math.exp(mean + tcrit * se), 4)],
                                          paired_t_p=round(float(stats.ttest_rel(m, c).pvalue), 4), tost_p_5pct=round(p, 4), equivalent=bool(p < 0.05))
    # 2 distributions: engine-vs-engine KS compared with within-engine noise floor (seed i vs seed i+1, different populations -> use mesa vs mesa seeds too)
    def pooled(key, eng, f=None):
        return np.concatenate([(r[eng]["amts"][f] if key == "amts" else r[eng][key]) for r in runs])

    def floor_test(get):
        """paired D(custom, mesa) vs same-population replicate floor D(custom, custom'); one-sided Wilcoxon: is cross-engine D larger?"""
        cross = np.array([get(r["custom"], r["mesa"]) for r in runs])
        fl = np.array([0.5 * (get(r["custom"], r["custom_rep"]) + get(r["mesa"], r["mesa_rep"])) for r in runs])
        p = float(stats.wilcoxon(cross - fl, alternative="greater").pvalue) if np.any(cross != fl) else 1.0
        return dict(cross_engine_D=round(float(cross.mean()), 4), replicate_floor_D=round(float(fl.mean()), 4),
                    excess_D=round(float((cross - fl).mean()), 4), wilcoxon_p_cross_larger=round(p, 4), distinguishable=bool(p < 0.05))
    for f in FORMATS:
        res["tests"][f"amount_ks_{f}"] = dict(pooled_D=round(ks(pooled("amts", "custom", f), pooled("amts", "mesa", f)), 4),
                                              **floor_test(lambda a, b, f=f: ks(a["amts"][f], b["amts"][f])))
    for key in ("od", "idg"):
        res["tests"][f"{key}_degree_ks"] = floor_test(lambda a, b, key=key: ks(a[key], b[key]))
    # 3 scalar stylised facts
    margins = {"benford_mad": 0.001, "vol_gini": 0.01, "deg_ratio": 0.05, "cash_vs_excl": 0.05, "decline_rate": 0.005}   # stated tolerances (absolute; deg_ratio relative)
    for k, mg in margins.items():
        c = np.array([r["custom"][k] for r in runs])
        m = np.array([r["mesa"][k] for r in runs])
        diff = m - c if k != "deg_ratio" else (m - c) / c
        se = diff.std(ddof=1) / math.sqrt(len(diff))
        p = max(1 - stats.t.cdf((diff.mean() + mg) / se, len(diff) - 1), 1 - stats.t.cdf((mg - diff.mean()) / se, len(diff) - 1))
        res["tests"][k] = dict(custom=round(float(c.mean()), 4), mesa=round(float(m.mean()), 4), mean_diff=round(float(diff.mean()), 5),
                               tolerance=mg, tost_p=round(float(p), 4), equivalent=bool(p < 0.05),
                               paired_t_p=round(float(stats.ttest_rel(c, m).pvalue), 4))
    # 4 temporal profile
    dc, dm = np.mean([r["custom"]["dom"] for r in runs], 0), np.mean([r["mesa"]["dom"] for r in runs], 0)
    res["tests"]["day_of_month_profile"] = dict(pearson=round(float(np.corrcoef(dc, dm)[0, 1]), 4), max_abs_diff=round(float(np.abs(dc - dm).max()), 4),
                                                payday_share_custom=round(float(dc[24:28].sum()), 4), payday_share_mesa=round(float(dm[24:28].sum()), 4))
    wc, wm = np.mean([r["custom"]["wk"] for r in runs], 0), np.mean([r["mesa"]["wk"] for r in runs], 0)
    res["tests"]["weekday_profile"] = dict(custom=[round(float(x), 3) for x in wc], mesa=[round(float(x), 3) for x in wm],
                                           note="shared timing module (timing.py): agreement here is by construction, not evidence from docking")
    res["runtime_s"] = dict(custom=round(float(np.mean([r["t_custom"] for r in runs])), 3), mesa=round(float(np.mean([r["t_mesa"] for r in runs])), 3))
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
