"""Shared code for the flood-risk-weighted p-median shelter study (Pinellas County, FL).

Notation follows the paper:
    w_i   flood-risk-weighted demand of block group (BG) i, w_i = P_i * phi_i
    d_ij  network travel time (minutes) from BG i to candidate shelter j
    p     number of shelters opened
    J(S)  sum_i w_i * min_{j in S} d_ij, the total flood-risk-weighted travel
          burden (person-minutes) when every BG uses its nearest open shelter

Every notebook in ../notebooks imports this module.
"""

from __future__ import annotations

import math
import random
import time
from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
RESULTS_DIR = Path(__file__).resolve().parents[1] / "results"

# Seven-tier FEMA NFHL multipliers phi (Table 2)
TIER_MULTIPLIER = {
    "VE/V — Coastal High Hazard": 1.00,
    "AE Floodway":                1.00,
    "AE Coastal Floodplain":      0.85,
    "AE/A — 100-yr Floodplain":   0.80,
    "AH/AO — Shallow Flooding":   0.50,
    "X Shaded — 500-yr":          0.20,
    "X Unshaded / Minimal":       0.05,
}


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------
def load_inputs(data_dir: str | Path = DATA_DIR):
    """Read the demand weights, the travel-time matrix and the candidate shelters.

    Returns (demand, W, D, shelters):
        demand    DataFrame, one row per populated BG (733 rows)
        W         array of w_i (length 733)
        D         733 x 25 array of d_ij in minutes; column j is shelter SID j
        shelters  DataFrame of the 25 candidate shelters, in SID order
    """
    data_dir = Path(data_dir)
    demand = pd.read_csv(data_dir / "demand_nodes.csv", dtype={"GEOID": str}, keep_default_na=False)
    matrix = pd.read_csv(data_dir / "distance_matrix_network.csv", index_col="GEOID_JOIN",
                         dtype={"GEOID_JOIN": str})
    shelters = pd.read_csv(data_dir / "shelters.csv")

    if len(demand) != 733 or matrix.shape != (733, 25) or len(shelters) != 25:
        raise ValueError("Expected 733 block groups and 25 candidate shelters.")
    if not (matrix.index == demand["GEOID"]).all():
        raise ValueError("Rows of the travel-time matrix are not in the same order as demand_nodes.csv.")
    if not (shelters["SID"].to_numpy() == np.arange(25)).all():
        raise ValueError("shelters.csv must list SIDs 0-24 in order (the matrix column order).")

    W = demand["WEIGHTED_DEMAND"].to_numpy(float)
    D = matrix.to_numpy(float)
    return demand, W, D, shelters


def results_dir(name: str) -> Path:
    """Folder results/<name>/ for a notebook's output files (created if needed)."""
    out = RESULTS_DIR / name
    out.mkdir(parents=True, exist_ok=True)
    return out


def sid_label(S) -> str:
    """Shelter set as text, e.g. 'S0 S1 S8'."""
    return " ".join(f"S{j}" for j in sorted(S))


# ---------------------------------------------------------------------------
# Objective
# ---------------------------------------------------------------------------
def objective(S, W, D) -> float:
    """J(S): total flood-risk-weighted travel burden (person-minutes)."""
    return float(np.dot(W, D[:, list(S)].min(axis=1)))


def nearest_assignment(S, D):
    """Assigned shelter (SID) and travel time for every BG under shelter set S."""
    S = sorted(S)
    k = D[:, S].argmin(axis=1)
    return np.asarray(S)[k], D[np.arange(len(D)), np.asarray(S)[k]]


# ---------------------------------------------------------------------------
# p-median model (Section 3.2): objective (4), constraints (5)-(6),
# y_ij <= x_j, and binary x_j, y_ij
# ---------------------------------------------------------------------------
def build_pmedian(W, D, p: int, name: str = "pmedian"):
    """PuLP model of the p-median problem: x_j = 1 if shelter j is open,
    y_ij = 1 if node i is assigned to shelter j. For 733 BGs and 25 shelters this
    gives 18,350 binary variables and 19,059 constraints."""
    import pulp
    n, m = D.shape
    model = pulp.LpProblem(name, pulp.LpMinimize)
    x = [pulp.LpVariable(f"x_{j}", cat="Binary") for j in range(m)]
    y = [[pulp.LpVariable(f"y_{i}_{j}", cat="Binary") for j in range(m)] for i in range(n)]
    model += pulp.lpSum(W[i] * D[i, j] * y[i][j] for i in range(n) for j in range(m))
    model += pulp.lpSum(x) == p, "open_p"
    for i in range(n):
        model += pulp.lpSum(y[i]) == 1, f"assign_{i}"
        for j in range(m):
            model += y[i][j] <= x[j], f"link_{i}_{j}"
    return model, x


def solve_pmedian(W, D, p: int):
    """Solve the p-median problem exactly with PuLP/CBC (Section 3.3.1).

    CBC runs with a relative MIP gap of 0. Returns dict(objective, selected,
    solve_time, status); the objective is J of the selected shelters.
    """
    import pulp
    model, x = build_pmedian(W, D, p, name=f"pmedian_p{p}")
    t0 = time.perf_counter()
    model.solve(pulp.PULP_CBC_CMD(msg=False, gapRel=0.0))
    solve_time = time.perf_counter() - t0
    status = pulp.LpStatus[model.status]
    if status != "Optimal":
        raise RuntimeError(f"p = {p}: solver status {status}")
    selected = sorted(j for j in range(D.shape[1]) if x[j].value() > 0.5)
    return {"objective": objective(selected, W, D), "selected": selected,
            "solve_time": solve_time, "status": status}


def write_lp(W, D, p: int, path: str | Path, name: str = "pmedian") -> Path:
    """Write the p-median model as a CPLEX LP file (Sections 3.3.2 and 3.3.3).

    Variables are x_j and y_i_j; the objective coefficient of y_i_j is w_i * d_ij.
    Constraints: open_p (eq. 5), assign_i (eq. 6) and link_i_j (y_ij <= x_j).
    """
    n, m = D.shape
    L = [f"\\Problem name: {name}", f"\\Demand nodes: {n} | Candidates: {m} | p = {p}",
         f"\\Variables: {m + n * m}, Constraints: {1 + n + n * m}", "", "Minimize", " obj:"]
    terms = [f"{W[i] * D[i, j]:.6f} y_{i}_{j}" for i in range(n) for j in range(m)]
    L += [("  " if k == 0 else "  + ") + " + ".join(terms[k:k + 6]) for k in range(0, len(terms), 6)]
    L += ["", "Subject To", " open_p: " + " + ".join(f"x_{j}" for j in range(m)) + f" = {p}"]
    L += [f" assign_{i}: " + " + ".join(f"y_{i}_{j}" for j in range(m)) + " = 1" for i in range(n)]
    L += [f" link_{i}_{j}: y_{i}_{j} - x_{j} <= 0" for i in range(n) for j in range(m)]
    L += ["", "Bounds"] + [f" 0 <= x_{j} <= 1" for j in range(m)]
    L += [f" 0 <= y_{i}_{j} <= 1" for i in range(n) for j in range(m)]
    ys = [f"y_{i}_{j}" for i in range(n) for j in range(m)]
    L += ["", "Binary", " " + " ".join(f"x_{j}" for j in range(m))]
    L += [" " + " ".join(ys[k:k + 10]) for k in range(0, len(ys), 10)]
    L += ["", "End"]
    Path(path).write_text("\n".join(L))
    return Path(path)


def solve_lp_cplex(path: str | Path):
    """Read an LP file and solve it with CPLEX default settings, as the CPLEX
    Interactive Optimizer does with `read` and `optimize`.

    Needs the `cplex` Python package; its Community Edition solves models of up to
    1,000 variables and 1,000 constraints. Returns dict(objective, selected, status).
    """
    import cplex
    c = cplex.Cplex(str(path))
    for stream in (c.set_log_stream, c.set_results_stream, c.set_warning_stream):
        stream(None)
    c.solve()
    values = dict(zip(c.variables.get_names(), c.solution.get_values()))
    selected = sorted(int(v[2:]) for v, x in values.items() if v.startswith("x_") and x > 0.5)
    return {"objective": c.solution.get_objective_value(), "selected": selected,
            "status": c.solution.get_status_string()}


# ---------------------------------------------------------------------------
# Demand aggregation for CPLEX Community Edition (Section 3.3.2), eqs. (7)-(8)
# ---------------------------------------------------------------------------
def kmeans(X, k: int, n_iter: int = 100, seed: int = 42):
    """k-means clustering (Lloyd, 1982) of BG coordinates X (latitude, longitude).

    Returns the cluster label of each BG. The seed fixes the starting centres,
    so the 38 clusters used in the paper are reproduced.
    """
    rng = np.random.default_rng(seed)
    centers = [X[rng.integers(len(X))]]
    for _ in range(k - 1):
        d2 = np.array([min(np.sum((x - c) ** 2) for c in centers) for x in X])
        centers.append(X[rng.choice(len(X), p=d2 / d2.sum())])
    centers = np.array(centers)
    labels = np.zeros(len(X), dtype=int)
    for _ in range(n_iter):
        new = np.sqrt(((X[:, None] - centers[None]) ** 2).sum(axis=2)).argmin(axis=1)
        if np.all(new == labels):
            break
        labels = new
        for c in range(k):
            if (labels == c).any():
                centers[c] = X[labels == c].mean(axis=0)
    return labels


def aggregate(W, D, labels):
    """Cluster demand W_c = sum_{i in c} w_i (eq. 7) and travel time
    D_cj = sum_{i in c} w_i d_ij / sum_{i in c} w_i (eq. 8), so W_c * D_cj keeps the
    BGs' weighted travel burden (eq. 9)."""
    k = labels.max() + 1
    Wc = np.array([W[labels == c].sum() for c in range(k)])
    Dc = np.array([(W[labels == c, None] * D[labels == c]).sum(axis=0) / Wc[c] for c in range(k)])
    return Wc, Dc


# ---------------------------------------------------------------------------
# Heuristic baselines (Section 3.5)
# ---------------------------------------------------------------------------
def greedy_add(W, D, p: int):
    """Greedy add: start from the best single shelter and add, one at a time,
    the candidate that lowers J the most, until p shelters are open."""
    C = W[:, None] * D
    S, best = [], np.full(len(D), np.inf)
    for _ in range(p):
        cand = [j for j in range(D.shape[1]) if j not in S]
        j = cand[int(np.argmin([np.minimum(best, C[:, j]).sum() for j in cand]))]
        S.append(j)
        best = np.minimum(best, C[:, j])
    return sorted(S)


def interchange(W, D, S0):
    """Teitz-Bart interchange: from S0, swap an open shelter with a closed candidate
    whenever the swap lowers J; stop when no single swap improves it."""
    S, cur = list(S0), objective(S0, W, D)
    improved = True
    while improved:
        improved = False
        for o in list(S):
            for c in range(D.shape[1]):
                if c in S:
                    continue
                T = [c if s == o else s for s in S]
                v = objective(T, W, D)
                if v < cur - 1e-9:
                    S, cur, improved = T, v, True
                    break
            if improved:
                break
    return sorted(S)


def tabu_search(W, D, S0, iterations: int = 200, seed: int = 42):
    """Tabu search on the swap neighbourhood, starting from S0.

    Each iteration makes the best admissible swap, even if it increases J.
    Shelters involved in a swap stay tabu for floor(min(p, 25 - p) / 2) + 1
    iterations (at least two), plus 0 or 1 at random for the shelter that was
    closed. A tabu swap is allowed if it improves the best-known solution
    (aspiration). Returns the best solution found.
    """
    m, p = D.shape[1], len(S0)
    if p in (0, m):
        return sorted(S0)
    rng = np.random.default_rng(seed)
    tenure = max(2, min(p, m - p) // 2 + 1)
    S = list(S0)
    best, best_S = objective(S, W, D), list(S)
    tabu_until = np.zeros(m, dtype=int)
    for it in range(1, iterations + 1):
        move, move_val = None, np.inf
        any_move, any_val = None, np.inf          # best swap ignoring tabu status
        closed = [j for j in range(m) if j not in S]
        for o in S:
            for c in closed:
                v = objective([c if s == o else s for s in S], W, D)
                if v < any_val - 1e-9:
                    any_move, any_val = (o, c), v
                is_tabu = tabu_until[c] > it or tabu_until[o] > it
                if (not is_tabu or v < best - 1e-9) and v < move_val - 1e-9:
                    move, move_val = (o, c), v
        if move is None:                          # every swap is tabu
            move, move_val = any_move, any_val
        o, c = move
        S = [c if s == o else s for s in S]
        tabu_until[o] = it + tenure + int(rng.integers(0, 2))
        tabu_until[c] = it + tenure
        if move_val < best - 1e-9:
            best, best_S = move_val, list(S)
    return sorted(best_S)


def median_time(func, *args, repeats: int = 5):
    """Run func(*args) `repeats` times; return (result, median run time in seconds)."""
    times, out = [], None
    for _ in range(repeats):
        t0 = time.perf_counter()
        out = func(*args)
        times.append(time.perf_counter() - t0)
    return out, float(np.median(times))


# ---------------------------------------------------------------------------
# Tabular Q-learning (Section 3.4, Algorithm 1, eqs. 10-11)
# ---------------------------------------------------------------------------
def q_learning(W, D, p: int, n_episodes: int = 3000, max_steps: int = 300, alpha: float = 0.10,
               gamma: float = 0.95, eps_start: float = 1.00, eps_end: float = 0.05,
               eps_decay: float = 0.997, seed: int = 42):
    """Tabular Q-learning for the p-median problem.

    State: the set of p open shelters. Action: swap one open shelter for one closed
    candidate. Reward: J(s) - J(s'), the reduction in travel burden. Exploration is
    epsilon-greedy, with epsilon multiplied by eps_decay after each episode.
    The best configuration seen during training is returned, with the best
    objective after each episode (the convergence curve).
    """
    random.seed(seed)
    np.random.seed(seed)
    m = D.shape[1]
    if not 1 <= p < m:
        raise ValueError(f"p must be between 1 and {m - 1}; at p = {m} every shelter is open.")

    Q = {}
    qval = lambda s, a: Q.get((s, a), 0.0)
    actions = lambda s: [(o, c) for o in list(s) for c in range(m) if c not in s]

    def step(s, a):
        ns = set(s)
        ns.discard(a[0])
        ns.add(a[1])
        return frozenset(ns)

    best_cfg = frozenset(random.sample(range(m), p))
    best_obj = objective(best_cfg, W, D)
    eps, best_per_episode = eps_start, []
    t0 = time.perf_counter()
    for _ in range(n_episodes):
        s = frozenset(random.sample(range(m), p))
        s_obj = objective(s, W, D)
        for _ in range(max_steps):
            acts = actions(s)
            a = random.choice(acts) if random.random() < eps else max(acts, key=lambda a: qval(s, a))
            ns = step(s, a)
            ns_obj = objective(ns, W, D)
            best_next = max((qval(ns, na) for na in actions(ns)), default=0.0)
            Q[(s, a)] = qval(s, a) + alpha * ((s_obj - ns_obj) + gamma * best_next - qval(s, a))
            s, s_obj = ns, ns_obj
            if s_obj < best_obj:
                best_obj, best_cfg = s_obj, s
        best_per_episode.append(best_obj)
        eps = max(eps_end, eps * eps_decay)
    return {"objective": best_obj, "selected": sorted(best_cfg),
            "train_time": time.perf_counter() - t0, "best_per_episode": best_per_episode}


def n_shelter_sets(p: int, m: int = 25) -> int:
    """Number of feasible shelter sets, C(m, p)."""
    return math.comb(m, p)
