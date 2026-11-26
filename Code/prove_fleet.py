#!/usr/bin/env python3
import os
"""
prove_fleet.py — proves the fleet on the busiest wave of the steady-state day.
  * snapshots the moment with the most floors simultaneously approaching stock-out,
  * takes the most-urgent floors (<=NMAX) as a VRP-with-time-windows instance,
  * MILP: stage 1 minimise vehicles, stage 2 minimise labour (HiGHS via PuLP),
  * conflict-clique and capacity lower bounds,
  * compares with the greedy heuristic.
Day fleet >= any wave's vehicle requirement, so a proven wave bound is a proven floor on K*.
"""
import sys, math, itertools
import numpy as np, pulp

ENGINE = "scripts/water_jit_v2.py"
NMAX = 10            # floors handed to the exact MILP (kept small so it solves fast)
H = 90.0             # look-ahead window (min)

def load_engine(path_inputs):
    src = open(ENGINE).read().replace('if __name__ == "__main__":\n    main(sys.argv)', '')
    g = {}; exec(compile(src, ENGINE, "exec"), g)
    S, lift, dt, travel, floors = g["read_inputs"](path_inputs)
    g["TRAVEL"] = travel; g["HANDLING"] = float(S["handling_minutes"])
    g["C"] = g["build_C"](S, travel, floors)
    g["_UPC"] = {fl["fid"]: g["up"](S, fl["lift"], fl["floor"]) for fl in floors}
    return g, S, floors

def busiest_wave(g, S, floors, cons, K):
    """Return (snapshot floor list with deadline l_i, swap s) at the peak-demand minute,
    taking the snapshot from a K-vehicle (well-served) run so the wave is feasible."""
    r = g["simulate"](S, g["C"], floors, K, cons=cons, record=True)
    AW = float(S["active_window_hours"]) * 60.0
    best = None
    # traj[fid] = list of (t, level) every 5 min
    times = [p[0] for p in r["traj"][floors[0]["fid"]]]
    for ti, t in enumerate(times):
        due = []
        for fl in floors:
            lev = r["traj"][fl["fid"]][ti][1]
            act = ((t - fl["start"]) % 1440) < AW
            rate = fl["rate"] * cons if act else 0.0
            if rate > 1e-9:
                td = lev / rate
                reach = g["C"][0, fl["fid"]] + float(S["swap_minutes"]) + 2.0
                if reach <= td < H:                     # due soon AND still reachable
                    due.append((td, fl, lev))
        if best is None or len(due) > len(best[1]):
            best = (t, due)
    t, due = best
    due.sort(key=lambda x: x[0])
    return t, due

def wave_instance(g, S, due):
    sw = float(S["swap_minutes"])
    sub = due[:NMAX]
    fids = [0] + [fl["fid"] for _, fl, _ in sub]
    C = g["C"][np.ix_(fids, fids)]
    l = [0.0] + [max(td, g["C"][0, fl["fid"]] + 0.01) for td, fl, _ in sub]  # deadline (min from now); never below depot reach
    n = len(sub)
    return C, np.array(l), sw, n, [fl for _, fl, _ in sub]

def capacity_bound(n, Q):
    return math.ceil(n / Q)

def clique_bound(C, l, s, n):
    conflict = [[False] * (n + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, n + 1):
            if i == j: continue
            # one vehicle can do i then j only if reach i, swap, reach j, swap within windows
            order_ij = C[0, i] + s <= l[i] + 1e-6 and C[0, i] + s + C[i, j] + s <= l[j] + 1e-6
            order_ji = C[0, j] + s <= l[j] + 1e-6 and C[0, j] + s + C[j, i] + s <= l[i] + 1e-6
            if not order_ij and not order_ji:
                conflict[i][j] = True
    # max clique via Bron-Kerbosch (n small)
    best = [0]
    def bk(R, Pset, X):
        if not Pset and not X:
            best[0] = max(best[0], len(R)); return
        for v in list(Pset):
            nb = {u for u in range(1, n + 1) if conflict[v][u]}
            bk(R | {v}, Pset & nb, X & nb)
            Pset = Pset - {v}; X = X | {v}
    bk(set(), set(range(1, n + 1)), set())
    return max(1, best[0])

def milp(C, l, s, n, Q, Tmax=1e4, tl=30):
    V = range(1, n + 1); nodes = range(0, n + 1)
    def solver(): return pulp.PULP_CBC_CMD(msg=0, timeLimit=tl)
    def build(stage, Kfix=None):
        p = pulp.LpProblem("wave", pulp.LpMinimize)
        x = {(i, j): pulp.LpVariable(f"x_{i}_{j}", cat="Binary") for i in nodes for j in nodes if i != j}
        T = {i: pulp.LpVariable(f"T_{i}", lowBound=0) for i in nodes}
        u = {i: pulp.LpVariable(f"u_{i}", lowBound=1, upBound=Q) for i in V}
        teams = pulp.lpSum(x[0, j] for j in V)
        if stage == 1: p += teams
        else:
            p += pulp.lpSum(C[i][j] * x[i, j] for i in nodes for j in nodes if i != j)
            p += teams == Kfix
        for i in V:
            p += pulp.lpSum(x[i, j] for j in nodes if j != i) == 1
            p += pulp.lpSum(x[j, i] for j in nodes if j != i) == 1
        p += pulp.lpSum(x[0, j] for j in V) == pulp.lpSum(x[i, 0] for i in V)
        for i in V:
            for j in V:
                if i == j: continue
                M = l[i] + s + C[i][j]
                p += T[j] >= T[i] + s + C[i][j] - M * (1 - x[i, j])
                p += u[j] >= u[i] + 1 - Q * (1 - x[i, j])
        for j in V:
            p += T[j] >= C[0][j] * x[0, j]
            p += T[j] + s <= l[j]
        return p, x
    p1, _ = build(1); p1.solve(solver())
    K = int(round(pulp.value(p1.objective)))
    p2, x = build(2, K); p2.solve(solver())
    lab = pulp.value(p2.objective)
    return K, lab, pulp.LpStatus[p2.status]

def heuristic_wave(C, l, s, n, Q):
    """Greedy load-ahead on the wave: how many vehicles to serve all before deadline."""
    remaining = set(range(1, n + 1)); K = 0
    while remaining:
        K += 1; clock = 0.0; last = 0; took = 0
        order = sorted(remaining, key=lambda i: l[i])
        for i in order:
            if took >= Q: break
            arr = clock + C[last][i]
            if arr + s <= l[i] + 1e-6:
                clock = arr + s; last = i; remaining.discard(i); took += 1
        if took == 0:  # a floor unreachable even dedicated -> still consumes a vehicle
            i = order[0]; remaining.discard(i)
    return K

def main():
    path = sys.argv[1] if len(sys.argv)>1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Data", "inputs_real.xlsx")
    g, S, floors = load_engine(path)
    Q = int(S["vehicle_capacity_cans"])
    for cons in (1.5, 2.0):
        kstar = g["fleet_size"](S, g["C"], floors, cons=cons)["kstar"]
        t, due = busiest_wave(g, S, floors, cons, kstar)
        print(f"\n(day-level K* from the simulation at {cons:.2f}x = {kstar} vehicles)")
        C, l, s, n, flset = wave_instance(g, S, due)
        cap = capacity_bound(n, Q); clq = clique_bound(C, l, s, n)
        Kh = heuristic_wave(C, l, s, n, Q)
        Km, lab, st = milp(C, l, s, n, Q)
        hh = int(t // 60); mm = int(t % 60)
        print(f"\n=== consumption {cons:.2f}x · busiest wave at {hh:02d}:{mm:02d} ===")
        print(f"  floors in wave (to MILP): {n}  (most urgent first)")
        print(f"  lower bounds  : capacity = {cap},  conflict-clique = {clq}")
        print(f"  MILP optimum  : {Km} vehicles, labour {lab:.1f} min  [{st}]")
        print(f"  greedy wave   : {Kh} vehicles")
        proven = (Km == max(cap, clq))
        print(f"  -> wave needs {Km} vehicle(s); bound {max(cap,clq)} "
              f"{'(MILP meets the lower bound => PROVEN optimal)' if proven else '(gap: bound below MILP)'}")

if __name__ == "__main__":
    main()
