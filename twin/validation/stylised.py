"""Out-of-sample stylised-fact tests on lawful baseline output of both engines. These are qualitative regularities reported
for real transaction data (human timing is bursty with heavy-tailed inter-event times, weekday seasonality, heavy-tailed
degree and amounts); none of them is a parameter the generators were given."""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from dock import metrics, run_pair  # noqa: E402


def burstiness(rows):
    """Goh-Barabasi B = (sigma - mu) / (sigma + mu) of per-account inter-event times (accounts with >= 8 outgoing events);
    Poisson gives B ~ 0, bursty human activity gives B > 0."""
    ev = defaultdict(list)
    for d, s, t, a, f in rows:
        if s != t or f != "cash_deposit":
            ev[s].append(d)
    bs = []
    for v in ev.values():
        if len(v) >= 8:
            iet = np.diff(np.sort(v))
            iet = iet[iet > 0]
            if len(iet) >= 6 and iet.mean() > 0:
                bs.append((iet.std() - iet.mean()) / (iet.std() + iet.mean()))
    return float(np.mean(bs)), len(bs)


def hill(x, frac=0.05):
    x = np.sort(np.asarray(x, float))[::-1]
    k = max(20, int(len(x) * frac))
    return float(1 + k / np.sum(np.log(x[:k] / x[k])))


def main(seeds=4, n=3000, days=150, out="twin/results/stylised-facts.json"):
    res = {"engines": {}}
    for eng in ("custom", "mesa"):
        res["engines"][eng] = dict(burstiness=[], weekday_cv=[], deg_hill=[], amt_hill=[])
    for s in range(1, seeds + 1):
        w, cr, mr, *_ = run_pair(s, n, days)
        for eng, rows in (("custom", cr), ("mesa", mr)):
            m = metrics(w, rows, days)
            e = res["engines"][eng]
            e["burstiness"].append(burstiness(rows)[0])
            wk = np.array(m["wk"])
            e["weekday_cv"].append(float(wk.std() / wk.mean()))
            e["deg_hill"].append(hill(np.concatenate([m["od"], m["idg"]]).astype(float)))
            e["amt_hill"].append(hill(np.concatenate([m["amts"]["ACH"], m["amts"]["wire"]])))
    for eng, e in res["engines"].items():
        for k in list(e):
            e[k] = round(float(np.mean(e[k])), 4)
    res["expectations"] = {
        "burstiness": "real human activity: B clearly > 0 (heavy-tailed inter-event times); Poisson process: B ~ 0",
        "weekday_cv": "real payment flows: visible weekday effect (CV across weekdays well above sampling noise ~0.01); flat: ~0",
        "deg_hill": "payment networks are heavy-tailed; finite tail exponent expected, not a Gaussian-like fall-off",
        "amt_hill": "amount tails heavier than lognormal body alone is common; informational"}
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
