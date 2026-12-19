"""Adaptive crime in Mesa: laundering organisations that learn which evasion pattern survives monitoring, and a bank monitor that adds rules (an arms race).

What this is: a small Mesa model (Agent + Model + DataCollector) in which each organisation holds value estimates for the twin's evasion patterns
(plain, structuring-below-threshold, split hops, long dwell) and picks one epsilon-greedily each cycle; the monitor applies the KB's scenario logic
(structuring band, rapid movement, fan-in) and catches an organisation with a pattern-dependent probability. Caught organisations lose their cycle's proceeds
and their value estimate for that pattern falls. At step SWITCH the monitor adds a rule that targets the currently dominant pattern.
What this is NOT: calibrated to real enforcement, or to the twin's ledger. Detection probabilities are stated assumptions (below), so the result shows
that the mechanism (learning organisations plus a responsive monitor) produces a shift in strategy mix and a lower survival advantage of the control,
not that real launderers behave this way. Run: `python -m validation.adaptive`."""
from __future__ import annotations

import json
from collections import defaultdict
import statistics
from pathlib import Path

import mesa

PATTERNS = ["plain", "structuring", "split_hops", "long_dwell"]
# probability the monitor catches a cycle using this pattern, before and after the extra rule (assumptions, order follows the twin's evasion levels)
DETECT = {"plain": 0.55, "structuring": 0.30, "split_hops": 0.25, "long_dwell": 0.12}
RULE_PENALTY = 0.45                      # added detection probability against the targeted pattern once the new rule is live
PROCEEDS = 1.0
EPS, LR = 0.10, 0.15


class Org(mesa.Agent):
    def __init__(self, model, adaptive: bool):
        super().__init__(model)
        self.adaptive = adaptive
        self.q = {p: 0.5 for p in PATTERNS}
        self.alive_cycles = 0
        self.choice = "plain"

    def step(self):
        m = self.model
        rng = m.random
        if self.adaptive and rng.random() > EPS:
            self.choice = max(self.q, key=lambda p: (self.q[p], rng.random()))
        else:
            self.choice = rng.choice(PATTERNS)
        p = DETECT[self.choice]
        if m.rule_target == self.choice:
            p = min(0.95, p + RULE_PENALTY)
        caught = rng.random() < p
        reward = 0.0 if caught else PROCEEDS
        self.q[self.choice] += LR * (reward - self.q[self.choice])
        m.cycles += 1
        m.caught += caught
        m.window.append((self.choice, caught))


class Arena(mesa.Model):
    def __init__(self, seed: int, n_orgs: int = 60, adaptive: bool = True, switch: int = 150):
        super().__init__(rng=seed)
        self.cycles = self.caught = 0
        self.rule_target: str | None = None
        self.switch = switch
        self.window: list = []
        self.t = 0
        for _ in range(n_orgs):
            Org(self, adaptive)
        self.datacollector = mesa.DataCollector(model_reporters={"detect_rate": lambda m: statistics.mean(c for _, c in m.window) if m.window else 0.0})

    def step(self):
        self.window = []
        self.agents.shuffle_do("step")
        if self.t == self.switch:                       # monitor reacts: new rule aimed at the most used pattern in the last window
            share = {p: sum(1 for c, _ in self.window if c == p) for p in PATTERNS}
            self.rule_target = max(share, key=share.get)
        self.datacollector.collect(self)
        self.t += 1

    def mix(self):
        n = max(1, len(self.window))
        return {p: round(sum(1 for c, _ in self.window if c == p) / n, 3) for p in PATTERNS}


def run(seed: int, adaptive: bool, steps: int = 300, switch: int = 150) -> dict:
    a = Arena(seed, adaptive=adaptive, switch=switch)
    pre = post = None
    mix_pre = mix_post = None
    for _ in range(steps):
        a.step()
        if a.t == switch:
            pre, mix_pre = a.datacollector.get_model_vars_dataframe()["detect_rate"].iloc[switch - 40:switch].mean(), a.mix()
    df = a.datacollector.get_model_vars_dataframe()["detect_rate"]
    post = df.iloc[-40:].mean()
    mix_post = a.mix()
    return {"adaptive": adaptive, "target": a.rule_target, "detect_pre": float(pre), "detect_post": float(post), "mix_pre": mix_pre, "mix_post": mix_post,
            "overall_detect": float(df.mean())}


def main(seeds: int = 20, out: str = "twin/results/adaptive-crime.json"):
    res = {"seeds": seeds, "assumptions": {"detect": DETECT, "rule_penalty": RULE_PENALTY, "eps": EPS, "lr": LR},
           "note": "Stated-assumption toy arms race in Mesa; shows mechanism, not calibrated enforcement.", "runs": {"adaptive": [], "control": []}}
    for s in range(1, seeds + 1):
        res["runs"]["adaptive"].append(run(s, True))
        res["runs"]["control"].append(run(s, False))
    summ = {}
    for k, rs in res["runs"].items():
        summ[k] = {"overall_detect": round(statistics.mean(r["overall_detect"] for r in rs), 4),
                   "detect_pre_switch": round(statistics.mean(r["detect_pre"] for r in rs), 4),
                   "detect_post_switch": round(statistics.mean(r["detect_post"] for r in rs), 4),
                   "target_share_before": round(statistics.mean(r["mix_pre"][r["target"]] for r in rs), 3),
                   "target_share_after": round(statistics.mean(r["mix_post"][r["target"]] for r in rs), 3)}
    res["summary"] = summ
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps(summ, indent=1))
    return res


if __name__ == "__main__":
    main()


# ---------------------------------------------------------------------------------------------------------------------------------------------------
# Docking of the ledger-embedded adaptation (fintwin/adaptation.py) against an independent Mesa implementation of the same learning dynamics.
# The Mesa model gets the twin's organisations (portfolios) and slot counts per epoch, the learning constants (shared numbers), and per-typology detection probabilities that are
# MEASURED on a static twin run of the same seed (monitor over the whole ledger, no adaptation), so they are independent of the adaptive run they are compared with.

class MOrg(mesa.Agent):
    def __init__(self, model, oid, typologies):
        super().__init__(model)
        self.oid, self.typologies = oid, typologies
        self.qt = dict.fromkeys(typologies, None)


class MArena(mesa.Model):
    def __init__(self, seed, portfolios, slots, p_detect, fixed_p=0.0):
        from fintwin import adaptation as A
        super().__init__(rng=seed)
        self.A, self.p, self.slots, self.epoch = A, p_detect, slots, 0
        self.orgs = {oid: MOrg(self, oid, typs) for oid, typs in portfolios.items()}
        for o in self.orgs.values():
            o.qt = {t: A.Q0 for t in o.typologies}
        self.rows = []

    def step(self):
        A, rng = self.A, self.random
        made = []
        for oid, n in self.slots.get(self.epoch, {}).items():
            o = self.orgs[oid]
            for _ in range(n):
                typ = rng.choice(list(o.qt)) if rng.random() < A.EPS else max(o.qt, key=lambda t: (o.qt[t], rng.random()))
                made.append((o, typ, rng.random() < self.p.get(typ, 0.5)))
        for o, typ, caught in made:
            r = 0.0 if caught else 1.0
            for q in self.orgs.values():
                rate = A.LR if q is o else A.LR * A.SHARE
                if typ in q.qt:
                    q.qt[typ] += rate * (r - q.qt[typ])
            self.rows.append({"epoch": self.epoch, "typology": typ, "caught": int(caught)})
        self.epoch += 1


def twin_dock(size="medium", seeds=(7, 11, 13, 17, 19), mesa_reps=30, out="twin/results/adaptive-dock.json"):
    import numpy as np
    from scipy import stats

    from fintwin import adaptation as A
    from fintwin.release import build, config_for
    twin_rows, mesa_rows, ptyp_all = [], [], []
    for sd in seeds:
        static = build(config_for(size, seed=sd))
        inc = {a["account_id"]: a["monthly_income"] for a in static.led.accounts}
        alerted = A.make_default_monitor()(A._window_txns(static.led, 0, static.cfg.days + 5), inc)
        det = defaultdict(lambda: [0, 0])
        for s in static.led.schemes:
            if s["kind"] != "laundering" or s["typology"] == "sanctions_evasion":
                continue
            det[s["typology"]][1] += 1
            det[s["typology"]][0] += any(t in alerted for t in s["txn_ids"])
        p = {t: (c + 1) / (n + 2) for t, (c, n) in det.items()}          # Laplace-smoothed measured probabilities
        ptyp_all.append(p)
        ad = build(config_for(size, seed=sd, adaptive=True))
        log = [x for x in ad.adaptation["log"] if not x["fixed_slot"]]
        E = ad.adaptation["epochs"]
        twin_rows.append([float(np.mean([x["caught"] for x in log if x["epoch"] == e])) for e in range(E)])
        slots = defaultdict(lambda: defaultdict(int))
        for x in log:
            slots[x["epoch"]][x["org"]] += 1
        ports = {o.oid: list(o.typologies) for o in ad.orgs}
        reps = []
        for r in range(mesa_reps):
            m = MArena(1000 * sd + r, ports, {e: dict(v) for e, v in slots.items()}, p)
            for _ in range(E):
                m.step()
            reps.append([float(np.mean([x["caught"] for x in m.rows if x["epoch"] == e] or [0])) for e in range(E)])
        mesa_rows.append(list(np.mean(reps, 0)))
        print("seed", sd, "twin", [round(v, 2) for v in twin_rows[-1]], "mesa", [round(v, 2) for v in mesa_rows[-1]], flush=True)
    T, Mm = np.array(twin_rows), np.array(mesa_rows)
    diff = (Mm - T).ravel()
    margin = 0.10
    se = diff.std(ddof=1) / np.sqrt(len(diff))
    p = max(1 - stats.t.cdf((diff.mean() + margin) / se, len(diff) - 1), 1 - stats.t.cdf((margin - diff.mean()) / se, len(diff) - 1))
    first, last = T[:, 0].mean(), T[:, -1].mean()
    res = {"size": size, "seeds": list(seeds), "mesa_replicates": mesa_reps, "twin_detection_by_epoch": T.mean(0).round(3).tolist(), "mesa_detection_by_epoch": Mm.mean(0).round(3).tolist(),
           "mean_diff_mesa_minus_twin": round(float(diff.mean()), 4), "margin": margin, "tost_p": round(float(p), 4), "equivalent": bool(p < 0.05),
           "twin_detection_drop_first_to_last_epoch": round(float(first - last), 3), "mesa_detection_drop": round(float(Mm[:, 0].mean() - Mm[:, -1].mean()), 3),
           "measured_detection_by_typology_seed0": {k: round(v, 3) for k, v in sorted(ptyp_all[0].items())},
           "note": "learning constants shared; detection probabilities measured on a static twin run (independent of the adaptive run); style lever not modelled in Mesa (it has no measurable effect on the monitor)."}
    from pathlib import Path as _P
    _P(out).parent.mkdir(parents=True, exist_ok=True)
    _P(out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))
    return res
