"""Double-oracle / PSRO core for the attacker-defender game (Lanctot et al. 2017; McMahan et al. 2003).

Payoff A[i, j] = evasion achieved by attacker strategy i against defender strategy j (attacker maximises, defender minimises).
Nothing here assumes the game has a stable solution: `run` records exploitability and cross-generation payoffs each round
so non-convergence is visible, and the meta-solver is only used to decide which opponent mixture each oracle best-responds to.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import linprog


def solve_zero_sum(A: np.ndarray):
    """Row player maximises x^T A y. Returns (value, x, y) by LP (exact)."""
    A = np.asarray(A, float)
    m, n = A.shape
    shift = 1.0 - A.min()                                # make every entry positive
    B = A + shift
    # row: min sum u  s.t. B^T u >= 1, u >= 0  ->  value = 1/sum(u)
    r = linprog(np.ones(m), A_ub=-B.T, b_ub=-np.ones(n), bounds=(0, None), method="highs")
    u = r.x
    v = 1.0 / u.sum()
    x = u * v
    c = linprog(-np.ones(n), A_ub=B, b_ub=np.ones(m), bounds=(0, None), method="highs")
    w = c.x
    y = w / w.sum()
    return float(v - shift), x, y


def exploitability(A_full: np.ndarray, x: np.ndarray, y: np.ndarray):
    """Attacker's and defender's regrets against the meta-strategy pair, measured on a (possibly larger) payoff matrix."""
    val = float(x @ A_full @ y)
    att_gain = float((A_full @ y).max() - val)           # what a best-responding attacker gains over the meta value
    def_gain = float(val - (x @ A_full).min())           # what a best-responding defender saves
    return val, att_gain, def_gain


def run(attack_br, defend_br, payoff, init_attack, init_defend, generations: int, log=print):
    """attack_br(defender_mixture: list[(strategy, p)]) -> new attacker strategy
    defend_br(attacker_mixture: list[(strategy, p)])   -> new defender strategy
    payoff(attacker, defender) -> float evasion in [0, 1].  Returns history dicts."""
    att, dfn = [init_attack], [init_defend]
    A = np.array([[payoff(init_attack, init_defend)]])
    hist = []
    for g in range(1, generations + 1):
        v, x, y = solve_zero_sum(A)
        a_new = attack_br(list(zip(dfn, y)))
        d_new = defend_br(list(zip(att, x)))
        # extend the matrix with the new rows and columns (new vs every old, new vs new)
        att2, dfn2 = att + [a_new], dfn + [d_new]
        A2 = np.zeros((len(att2), len(dfn2)))
        A2[:len(att), :len(dfn)] = A
        for j, d in enumerate(dfn2):
            A2[len(att), j] = payoff(a_new, d)
        for i, a in enumerate(att):
            A2[i, len(dfn)] = payoff(a, d_new)
        A, att, dfn = A2, att2, dfn2
        val_new, x2, y2 = solve_zero_sum(A)
        # regret of the PREVIOUS meta-strategies against the new best responses = exploitability the oracles found
        xp, yp = np.r_[x, 0.0], np.r_[y, 0.0]
        gain_att = float(A[-1, :] @ yp) - float(xp @ A[:, :] @ yp)          # new attacker vs old defender mixture, minus old value
        gain_def = float(xp @ A @ yp) - float(xp @ A[:, -1])                # old attacker mixture vs new defender, saves this much
        # cross-generation: does the newest attack beat the oldest defender, and the newest defender the oldest attack?
        rec = {"gen": g, "value_before": v, "value_after": val_new, "attacker_gain": gain_att, "defender_gain": gain_def,
               "exploitability": max(gain_att, 0.0) + max(gain_def, 0.0),
               "newest_attack_vs_first_defender": float(A[-1, 0]), "first_attack_vs_newest_defender": float(A[0, -1]),
               "newest_attack_vs_newest_defender": float(A[-1, -1]), "matrix_size": list(A.shape)}
        hist.append(rec)
        log(f"gen {g}: value {val_new:.3f}  exploitability {rec['exploitability']:.3f}  new-atk/old-def {A[-1,0]:.3f}  old-atk/new-def {A[0,-1]:.3f}")
    return {"history": hist, "payoff": A.tolist(), "attackers": att, "defenders": dfn}


def cyclicity(A: np.ndarray) -> float:
    """Share of strategy pairs (generations s<t) where the newer attacker beats the older defender yet the older attacker
    beats the newer defender: a rock-paper-scissors signature. 0 = transitive progress, higher = cycling."""
    n = min(A.shape)
    tot = cyc = 0
    for s in range(n):
        for t in range(s + 1, n):
            tot += 1
            cyc += (A[t, s] > A[s, s] and A[s, t] > A[t, t])
    return cyc / tot if tot else 0.0
