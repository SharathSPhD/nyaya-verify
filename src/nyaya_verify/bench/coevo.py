"""Attacker-defender co-evolution on the twin: PSRO over (attacker = typology mix + sophistication) vs (defender = ML model
trained on attacker-mixture worlds, review-budget alert policy). One defender family at a time is NOT assumed: the defender
oracle picks the best of the established algorithms by validation evasion against the current attacker mixture.

Attacker oracle: (mu+lambda) evolution strategy over the 14-d strategy vector, common random numbers within a generation.
Everything is measured on twin data. The commercial claim needs the SAML-D frozen check (bench.run twin2samld) on the
defenders that survive the attacker population; this module never touches external data.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from . import models as M
from .data import from_twin_txns
from .features import featurize
from .protocol import at_budget
from . import psro

TYPS = None


def typs():
    global TYPS
    if TYPS is None:
        from fintwin.typologies import ALL_TYPOLOGIES
        TYPS = list(ALL_TYPOLOGIES)
    return TYPS


def to_attack(theta: np.ndarray) -> dict:
    """theta = [13 logits, 1 sophistication logit] -> twin Config.attack."""
    z = theta[:-1] - theta[:-1].max()
    w = np.exp(z) / np.exp(z).sum()
    return {"weights": {t: float(p) for t, p in zip(typs(), w)}, "soph": float(1 / (1 + np.exp(-theta[-1])))}


class Cell:
    """Feature matrix, labels of one twin world (so every defender is scored on identical features)."""
    def __init__(self, theta, seed, size, over):
        from fintwin.release import build, config_for
        cfg = config_for(size, seed, attack=None if theta is None else to_attack(theta), **over)
        df = from_twin_txns(build(cfg).led.txns)
        self.X, self.y = featurize(df).to_numpy(), df["label"].to_numpy()


class Defender:
    def __init__(self, model, algo, params, budget):
        self.model, self.algo, self.params, self.budget = model, algo, params, budget

    def evasion(self, cell: Cell) -> float:
        b = at_budget(self.model.score(cell.X), cell.y, self.budget)
        return 1.0 - b["recall"]


def _train_worlds(thetas, seed0, size, over):
    return [Cell(t, seed0 + i, size, over) for i, t in enumerate(thetas)]


def sample_mixture(mix, rng, k):
    p = np.array([q for _, q in mix], float)
    p = p / p.sum()
    return [mix[i][0] for i in rng.choice(len(mix), size=k, p=p)]


class Game:
    def __init__(self, size="small", budget=0.01, algos=("hgb", "lightgbm", "iforest"), seed=0, over=None, k_train=3, es_pop=6,
                 es_iters=2, test_worlds=2):
        self.size, self.budget, self.algos, self.over = size, budget, algos, over or {}
        self.rng, self.k_train, self.es_pop, self.es_iters, self.test_worlds = np.random.default_rng(seed), k_train, es_pop, es_iters, test_worlds
        self._seed = 10_000 * (seed + 1)
        self.cache: dict[int, list[Cell]] = {}

    def next_seed(self, n=1):
        s = self._seed
        self._seed += n
        return s

    def cells_for(self, theta):
        """Fixed held-out test worlds of one attacker strategy (identical for every defender)."""
        key = id(theta)
        if key not in self.cache:
            s = self.next_seed(self.test_worlds)
            self.cache[key] = [Cell(None if theta is None else theta, s + i, self.size, self.over) for i in range(self.test_worlds)]
        return self.cache[key]

    def payoff(self, theta, d: Defender) -> float:
        return float(np.mean([d.evasion(c) for c in self.cells_for(theta)]))

    def defend_br(self, attack_mix):
        thetas = sample_mixture(attack_mix, self.rng, self.k_train)
        cells = _train_worlds(thetas, self.next_seed(self.k_train), self.size, self.over)
        val = _train_worlds(sample_mixture(attack_mix, self.rng, 2), self.next_seed(2), self.size, self.over)
        X, y = np.vstack([c.X for c in cells]), np.concatenate([c.y for c in cells])
        best = None
        for algo in self.algos:
            for params in M.GRIDS[algo][:: max(1, len(M.GRIDS[algo]) // 3)]:
                m = M.ZOO[algo](**params).fit(*_sub(X, y))
                d = Defender(m, algo, params, self.budget)
                ev = float(np.mean([d.evasion(c) for c in val]))
                if best is None or ev < best[0]:
                    best = (ev, d)
        return best[1]

    def attack_br(self, defender_mix):
        """(mu+lambda)-ES on theta against the defender mixture, scored on one fresh world per candidate (common seed)."""
        dim = len(typs()) + 1
        s = self.next_seed()
        pop = [self.rng.normal(0, 0.7, dim) for _ in range(self.es_pop)]
        def fit(th):
            c = Cell(th, s, self.size, self.over)
            return sum(p * d.evasion(c) for d, p in defender_mix) / sum(p for _, p in defender_mix)
        scored = [(fit(t), t) for t in pop]
        for _ in range(self.es_iters):
            scored.sort(key=lambda z: -z[0])
            parents = [t for _, t in scored[: max(2, self.es_pop // 3)]]
            kids = [parents[self.rng.integers(len(parents))] + self.rng.normal(0, 0.35, dim) for _ in range(self.es_pop)]
            scored = scored[: len(parents)] + [(fit(k), k) for k in kids]
        scored.sort(key=lambda z: -z[0])
        return scored[0][1]


def _sub(X, y, max_neg=400_000):
    pos, neg = np.flatnonzero(y == 1), np.flatnonzero(y == 0)
    if len(neg) > max_neg:
        neg = np.random.default_rng(0).choice(neg, max_neg, replace=False)
    i = np.sort(np.r_[pos, neg])
    return X[i], y[i]


def describe(theta):
    if theta is None:
        return {"kind": "baseline round-robin"}
    a = to_attack(theta)
    top = sorted(a["weights"].items(), key=lambda kv: -kv[1])[:3]
    return {"soph": round(a["soph"], 2), "top_typologies": [(k, round(v, 2)) for k, v in top]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="small"); ap.add_argument("--generations", type=int, default=8)
    ap.add_argument("--budget", type=float, default=0.01); ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--algos", default="hgb,lightgbm,iforest"); ap.add_argument("--out", default="results/bench/coevo.json")
    ap.add_argument("--es-pop", type=int, default=6); ap.add_argument("--es-iters", type=int, default=2)
    a = ap.parse_args(argv)
    g = Game(a.size, a.budget, tuple(a.algos.split(",")), a.seed, es_pop=a.es_pop, es_iters=a.es_iters)
    t0 = time.time()
    d0 = g.defend_br([(None, 1.0)])                     # generation 0: defender trained on the baseline world mix
    res = psro.run(g.attack_br, g.defend_br, g.payoff, None, d0, a.generations,
                   log=lambda m: print(f"[{time.time() - t0:5.0f}s] {m}", flush=True))
    A = np.array(res["payoff"])
    h = res["history"]
    ex = [r["exploitability"] for r in h]
    slope = float(np.polyfit(range(len(ex)), ex, 1)[0]) if len(ex) > 2 else float("nan")
    out = {"size": a.size, "budget": a.budget, "seed": a.seed, "history": h, "payoff": res["payoff"],
           "cyclicity": psro.cyclicity(A), "exploitability_slope_per_gen": slope,
           "attackers": [describe(t) for t in res["attackers"]],
           "defenders": [{"algo": d.algo, "params": d.params} for d in res["defenders"]]}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, indent=1, default=float))
    print(json.dumps({k: out[k] for k in ("cyclicity", "exploitability_slope_per_gen")}))
    return out


if __name__ == "__main__":
    main()
