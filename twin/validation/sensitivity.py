"""Global sensitivity (Sobol, SALib) of the Mesa-hosted twin to its behavioural parameters, run with mesa.batch_run."""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import mesa
import numpy as np
from SALib.analyze import sobol
from SALib.sample import sobol as sobol_sample

sys.path.insert(0, str(Path(__file__).parent))
from mesa_twin import TwinModel  # noqa: E402

from fintwin.calibrate import BENFORD  # noqa: E402
from fintwin.world import Config, build_world  # noqa: E402

DAYS, N = 60, 500
_W = {}
PROBLEM = {"num_vars": 8, "names": ["p2p_per_month", "cash_base", "cash_exclusion", "informal_base", "tenant_share",
                                     "migrant_share", "biz_supplier_per_month", "bill_frac"],
           "bounds": [[0.5, 3.0], [0.4, 2.4], [1.0, 4.0], [0.05, 0.30], [0.1, 0.5], [0.02, 0.10], [0.5, 4.0], [0.02, 0.10]]}


def _world():
    if "w" not in _W:
        _W["w"] = build_world(Config(seed=3, n_persons=N, days=DAYS))
    return _W["w"]


def _summ(m):
    c = Counter(f for *_, f in m.txns)
    n = len(m.txns)
    ben = Counter(int(f"{a:.6e}"[0]) for _, s, t, a, f in m.txns if f in ("ACH", "wire") and a >= 1)
    nb = sum(ben.values()) or 1
    mad = float(np.mean([abs(ben.get(k, 0) / nb - BENFORD[k - 1]) for k in range(1, 10)]))
    deg = defaultdict(set)
    for _, s, t, a, f in m.txns:
        if s != t:
            deg[s].add(t)
            deg[t].add(s)
    d = np.array([len(v) for v in deg.values()] or [1])
    return dict(total=n, cash_share=(c["cash_withdrawal"] + c["cash_deposit"]) / max(1, n), benford_mad=mad,
                deg_ratio=float(np.percentile(d, 99) / max(1, np.median(d))))


class SensModel(TwinModel):
    def __init__(self, rng=None, **params):
        super().__init__(_world(), seed=int(rng or 0), params=params)
        self.running = True
        self.dc2 = mesa.DataCollector(model_reporters={k: (lambda m, k=k: _summ(m)[k]) for k in ("total", "cash_share", "benford_mad", "deg_ratio")})

    def step(self):
        super().step()
        if self.day >= DAYS:
            self.running = False
            self.dc2.collect(self)


def main(base=256, out="twin/results/mesa-sensitivity.json"):
    X = sobol_sample.sample(PROBLEM, base, calc_second_order=False)
    rows = []
    for i, x in enumerate(X):
        params = dict(zip(PROBLEM["names"], map(float, x)))
        m = SensModel(rng=1000 + i, **params)
        for _ in range(DAYS):
            m.step()
        df = m.dc2.get_model_vars_dataframe().iloc[-1]
        rows.append({k: float(df[k]) for k in ("total", "cash_share", "benford_mad", "deg_ratio")})
    res = {"design": f"Sobol (Saltelli), base={base}, {len(X)} runs, n={N}, days={DAYS}", "indices": {}}
    for k in rows[0]:
        y = np.array([r[k] for r in rows])
        s = sobol.analyze(PROBLEM, y, calc_second_order=False, print_to_console=False)
        res["indices"][k] = {n: {"S1": round(float(a), 3), "S1_conf": round(float(ca), 3), "ST": round(float(b), 3), "ST_conf": round(float(cb), 3)}
                               for n, a, ca, b, cb in zip(PROBLEM["names"], s["S1"], s["S1_conf"], s["ST"], s["ST_conf"])}
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
