"""Compare stylised facts of the twin's lawful layer with public AML datasets (kept local, never committed).
SAML-D (LordNR/AMLGraphX-SAML-D on HuggingFace) and PaySim are themselves synthetic or simulated from real logs, so this is
'external reference' comparison, not ground truth about real banks."""
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from stylised import hill  # noqa: E402

BEN = [math.log10(1 + 1 / d) for d in range(1, 10)]


def facts(df, ts, src, dst, amt, name):
    df = df.copy()
    d = (ts - ts.min()).dt.total_seconds() / 86400
    out = {"n": int(len(df))}
    dow = np.bincount(ts.dt.dayofweek, minlength=7).astype(float)
    out["weekday_cv"] = round(float(dow.std() / dow.mean()), 4)
    a = amt.values
    out["amount_median"] = round(float(np.median(a)), 2)
    out["amount_log_sigma"] = round(float(np.log(a[a > 0]).std()), 3)
    out["amount_hill_top5pct"] = round(hill(a[a > 0]), 3)
    first = pd.Series([int(f"{x:.6e}"[0]) for x in a[a >= 1][:500000]]).value_counts(normalize=True)
    out["benford_mad"] = round(float(np.mean([abs(first.get(k, 0) - BEN[k - 1]) for k in range(1, 10)])), 4)
    g = pd.DataFrame({"s": src.values, "t": d.values})
    cnt = g.groupby("s").size()
    big = cnt[cnt >= 8].index[:20000]
    bs = []
    for s, v in g[g.s.isin(big)].groupby("s")["t"]:
        gaps = np.diff(np.sort(v.values))
        gaps = gaps[gaps > 0]
        if len(gaps) >= 6:
            bs.append((gaps.std() - gaps.mean()) / (gaps.std() + gaps.mean()))
    out["burstiness_B"] = round(float(np.mean(bs)), 3) if bs else None
    out["accounts_for_B"] = len(bs)
    deg_o = pd.DataFrame({"s": src.values, "t": dst.values}).drop_duplicates().groupby("s").size()
    deg_i = pd.DataFrame({"s": src.values, "t": dst.values}).drop_duplicates().groupby("t").size()
    dd = np.concatenate([deg_o.values, deg_i.values])
    out["deg_p99_over_median"] = round(float(np.percentile(dd, 99) / max(1, np.median(dd))), 2)
    out["deg_hill"] = round(hill(dd.astype(float)), 3) if len(dd) > 400 else None
    return {name: out}


def main():
    res = {}
    s = pd.read_csv("/tmp/real/SAML-D.csv", nrows=3_000_000)
    s = s[s.Is_laundering == 0]
    ts = pd.to_datetime(s.Date + " " + s.Time)
    res.update(facts(s, ts, s.Sender_account, s.Receiver_account, s.Amount, "SAML-D (lawful rows, first 3M)"))
    p = pd.read_csv("/tmp/real/paysim.csv", usecols=["step", "type", "amount", "nameOrig", "nameDest", "isFraud"])
    p = p[p.isFraud == 0]
    ts = pd.Timestamp("2026-01-01") + pd.to_timedelta(p.step, unit="h")
    res.update(facts(p, ts, p.nameOrig, p.nameDest, p.amount, "PaySim (lawful rows)"))
    sys.path.insert(0, "twin/src")
    from fintwin.release import build, config_for
    w = build(config_for("medium", seed=7))
    t = pd.DataFrame([x for x in w.led.txns if x["label"] == 0 and not x["scheme_id"]])
    ts = pd.to_datetime(t.ts)
    res.update(facts(t, ts, t.src_account, t.dst_account, t.amount, "fintwin medium seed 7 (lawful rows)"))
    Path("twin/results/real-compare.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
