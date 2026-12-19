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
