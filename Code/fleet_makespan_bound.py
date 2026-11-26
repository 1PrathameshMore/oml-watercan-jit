#!/usr/bin/env python3
"""
fleet_makespan_bound.py — closes (or honestly fails to close) the last vehicle of the gap.

The energetic bound says: the mandatory reserve work in the binding window [a, 18:00]
costs at least Cmin vehicle-minutes, so K >= ceil(Cmin / W). At 1.00x that gives
K >= 2 (268.8 / 137 = 1.96) while the dispatcher needs 3.

But vehicle-minutes are not fungible: the work decomposes into whole TRIPS (depot -> some
buildings -> depot) and each vehicle executes its trips sequentially inside the window. So
the real question is a MAKESPAN question, not an area question:

    over ALL capacity-feasible ways to cut the window's work into trips, AND all ways to
    assign those trips to K vehicles, is any assignment's makespan <= W ?

If the minimum achievable makespan with K vehicles exceeds W, then K vehicles cannot do it
and K+1 is forced -- a valid bound for ANY schedule, not just this heuristic.

MILP (symmetry-free, trips identified by their max-depot_t building, per vehicle k):
    y[j,k] = 1   building j is the max of a trip run by vehicle k
    z[b,j,k] = 1 building b rides on vehicle k's trip whose max is j   (only j <= b in
                 descending-depot_t order, so the max really is j)
    cost of that trip = 2*d_j*y[j,k] + sum_b fixed_b * z[b,j,k]
    load[k] = sum over its trips;  minimise max_k load[k]

LEAD-IN CONCESSION: a vehicle may leave the depot BEFORE the window opens, so its first
drive leg need not be paid inside the window. The bound is run twice -- strict (all work
inside) and with one free depot->first-building leg per vehicle (the most generous reading,
worth max(depot_t) per vehicle) -- and only claims what survives the generous version.

Usage: python fleet_makespan_bound.py inputs_real.xlsx
"""
import sys, math, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pulp
from water_jit_v3 import read_inputs, Eng
from fleet_opt_v3 import vwork_fh


def hhmm(m):
    m = int(round(m)) % 1440
    return f"{m//60:02d}:{m%60:02d}"


def binding_window(E, cons):
    """Return (a, W, bldg_cans, bldg_fhigh, n_floors) for the window with the worst
    mandatory-work / length ratio."""
    from fleet_opt_v3 import trip_fixed_cost, lb_partition_driving
    floors = E.floors; n = len(floors); V = E.V
    need = [E.night * floors[i]["people"] for i in range(n)]
    Wmin = 90.0; rcans = [1] * n; latest = [0.0] * n
    for i in range(n):
        r = floors[i]["rate"] * cons
        c = 1
        while c < 4 and (V * c - need[i]) < r * Wmin:
            c += 1
        rcans[i] = c
        latest[i] = E.del_end - ((V * c - need[i]) / r if r > 1e-9 else 0.0)
    dt = {b: E.dt[b] for b in E.bldg}
    best = None
    for a in sorted(set(round(x, 3) for x in latest)):
        if a >= E.del_end:
            continue
        idx = [i for i in range(n) if latest[i] >= a - 1e-9]
        if not idx:
            continue
        bc, bf = {}, {}
        for i in idx:
            b = floors[i]["dorm"]
            bc[b] = bc.get(b, 0) + rcans[i]
            bf[b] = max(bf.get(b, 0), floors[i]["floor"])
        fx = trip_fixed_cost(E, bc, bf)
        lb, _ = lb_partition_driving(E, bc, dt)
        W = E.del_end - a
        ratio = (fx + lb) / W
        if best is None or ratio > best[0]:
            best = (ratio, a, W, bc, bf, len(idx))
    return best[1], best[2], best[3], best[4], best[5]


def min_makespan(E, bldg_cans, bldg_fhigh, K, leadin=False, tl=300):
    """Minimum achievable makespan serving this building set with K vehicles, over all
    trip compositions and assignments. leadin=True gives each vehicle one free
    depot->first-building leg (worth up to max depot_t)."""
    dt = {b: E.dt[b] for b in E.bldg}
    names = sorted(bldg_cans, key=lambda b: -dt[b])
    n = len(names)
    d = [dt[b] for b in names]
    c = [bldg_cans[b] for b in names]
    fixed = [E.h + vwork_fh(E, names[b], bldg_fhigh[names[b]]) + E.sw * c[b] for b in range(n)]
    V = range(K)
    p = pulp.LpProblem("makespan", pulp.LpMinimize)
    y = {(j, k): pulp.LpVariable(f"y_{j}_{k}", cat="Binary") for j in range(n) for k in V}
    z = {(b, j, k): pulp.LpVariable(f"z_{b}_{j}_{k}", cat="Binary")
         for b in range(n) for j in range(b + 1) for k in V}
    T = pulp.LpVariable("T", lowBound=0)
    p += T
    for b in range(n):
        p += pulp.lpSum(z[b, j, k] for j in range(b + 1) for k in V) == 1
    for k in V:
        for j in range(n):
            p += z[j, j, k] == y[j, k]
            p += pulp.lpSum(c[b] * z[b, j, k] for b in range(j, n)) <= E.Q * y[j, k]
            for b in range(j, n):
                p += z[b, j, k] <= y[j, k]
    # relief: one free depot->first leg per vehicle, bounded by the largest depot_t it touches
    relief = {}
    for k in V:
        if leadin:
            relief[k] = pulp.LpVariable(f"r_{k}", lowBound=0)
            # the free leg cannot exceed the max depot_t of a trip this vehicle actually runs
            p += relief[k] <= pulp.lpSum(d[j] * y[j, k] for j in range(n))
            p += relief[k] <= max(d) if d else 0
        else:
            relief[k] = 0
    for k in V:
        load = (2.0 * pulp.lpSum(d[j] * y[j, k] for j in range(n))
                + pulp.lpSum(fixed[b] * z[b, j, k] for b in range(n) for j in range(b + 1)))
        p += T >= load - relief[k]
    p.solve(pulp.PULP_CBC_CMD(msg=0, timeLimit=tl))
    return pulp.value(T), pulp.LpStatus[p.status]


def main():
    path = sys.argv[1] if len(sys.argv)>1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Data", "inputs_real.xlsx")
    S, lift, dtm, travel, floors = read_inputs(path)
    E = Eng(S, travel, floors)
    ladder = {1.0: 3, 1.25: 3, 1.5: 4}
    for cons in (1.0, 1.25, 1.5):
        a, W, bc, bf, nf = binding_window(E, cons)
        print("=" * 76)
        print(f"consumption {cons:.2f}x   binding window [{hhmm(a)}, 18:00]  W = {W:.0f} min")
        print(f"  mandatory: {nf} floors, {sum(bc.values())} cans, {len(bc)} buildings")
        kl = ladder[cons]
        for K in range(1, kl + 1):
            ms_s, st_s = min_makespan(E, bc, bf, K, leadin=False, tl=180)
            ms_l, st_l = min_makespan(E, bc, bf, K, leadin=True, tl=180)
            ok_s = "FITS" if ms_s <= W + 1e-6 else "CANNOT FIT"
            ok_l = "FITS" if ms_l <= W + 1e-6 else "CANNOT FIT"
            print(f"  K={K}: min makespan strict {ms_s:7.1f} [{st_s}] {ok_s:10s} | "
                  f"with lead-in relief {ms_l:7.1f} [{st_l}] {ok_l}")
            if ms_l <= W + 1e-6:
                print(f"       -> K={K} is NOT excluded; proven floor stops here")
                break
        else:
            print(f"       -> every K < {kl} excluded => K >= {kl} PROVEN "
                  f"(matches the ladder's K*={kl})")


if __name__ == "__main__":
    main()
