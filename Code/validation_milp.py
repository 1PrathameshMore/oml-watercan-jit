#!/usr/bin/env python3
import os
"""
Item 4 of 4 (S5 MILP / S6 TSP): a validation-scale EXACT optimization,
honestly scoped. A full-day exact VRPTW MILP is intractable at this
problem's size (NP-hard, time-indexed, 45 nodes x dynamic demand) -- not
attempted, consistent with what the report already says. Instead: formulate
ONE well-defined sub-decision exactly and compare it to what the Clarke-
Wright heuristic (item 1) actually chose for that same decision.

CLOSED-FORM FIRST (worth proving, not just coding): because driveT(i,j) =
|depot_t_i - depot_t_j| is a genuine 1-D LINE metric and every depot_t >= 0
(the depot sits at one end, t=0), the optimal visit order for ANY fixed
subset of stops, starting and ending at the depot, is sorted order by
depot_t -- and the resulting round-trip driving cost collapses to exactly
2 * max(depot_t over the subset). This is proven below by direct
verification against the route-cost function (not assumed), and it means
trip SEQUENCING is already exactly optimal throughout this project --
the only real combinatorial question left is trip COMPOSITION: which
dorms should share a trip.

THE SNAPSHOT: Clarke-Wright's largest Day-0 trip used exactly 15 cans
(full capacity) across 10 dorms, costing 61.0 veh-min -- the single most
expensive trip in its solution. Exact question: among ALL 45 dorms
(unconstrained by what the other trips need), is there a cheaper way to
fill a single 15-can trip? Solved exactly via MILP (PuLP/CBC).
"""
import json, itertools, pulp

D = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dash_DATA.json")))
P = D["params"]
dorms = {d["name"]: d for d in D["dorms"]}
names = list(dorms.keys())
Q = int(P["cap"])

def vwork(lift, fh):
    if fh <= 0: return 0.0
    if lift: return P["lift_wait"] + 2*fh*P["lift_pf"]
    return fh*P["up_pf"] + fh*P["down_pf"]

def demand(n): return len(dorms[n]["floors"])
def fhmax(n): return max(f["floor"] for f in dorms[n]["floors"])
def dt(n): return dorms[n]["depot_t"]
def fixed_cost(n): return P["handling"] + vwork(dorms[n]["lift"], fhmax(n)) + P["swap"]*demand(n)

def route_cost_sorted(subset):
    """actual route cost model (ported 1:1), stops visited in depot_t-sorted order."""
    seq = sorted(subset, key=dt)
    c, last_t = 0.0, 0.0
    for n in seq:
        c += abs(last_t - dt(n)) + fixed_cost(n)
        last_t = dt(n)
    c += abs(last_t - 0.0)
    return c

# ---- verify the closed form against the real cost function, incl. a few random/reordered subsets
import random
random.seed(0)
print("verifying closed form  cost = 2*max(depot_t) + sum(fixed_cost)  against the route-cost model:")
ok = True
for trial in range(8):
    subset = random.sample(names, random.randint(3, 10))
    actual = route_cost_sorted(subset)
    closed = 2*max(dt(n) for n in subset) + sum(fixed_cost(n) for n in subset)
    match = abs(actual-closed) < 1e-9
    ok &= match
    print(f"  subset size {len(subset):2d}: sorted-order cost {actual:7.3f}  closed-form {closed:7.3f}  {'OK' if match else 'MISMATCH'}")
    # also confirm sorted order beats a few random re-orderings (sequencing optimality)
    for _ in range(5):
        perm = subset[:]; random.shuffle(perm)
        c2, last_t = 0.0, 0.0
        for n in perm:
            c2 += abs(last_t-dt(n)) + fixed_cost(n); last_t = dt(n)
        c2 += abs(last_t-0.0)
        assert c2 >= actual - 1e-9, "sorted order was NOT optimal -- closed form wrong"
print("closed form and sequencing-optimality both verified." if ok else "CLOSED FORM DID NOT MATCH -- do not trust results below.")

# ---- the actual Clarke-Wright trip being validated (from the Clarke-Wright run, item 1)
# re-derive it here directly so the comparison is self-contained
def clarke_wright():
    routes = {n: [n] for n in names}; route_of = {n: n for n in names}
    route_demand = {n: demand(n) for n in names}
    def driveT(a, b):
        if a == b: return 0.0
        if a == "DEPOT": return dt(b)
        if b == "DEPOT": return dt(a)
        return abs(dt(a)-dt(b))
    savings = sorted(((driveT("DEPOT", i)+driveT("DEPOT", j)-driveT(i, j), i, j)
                       for i, j in itertools.combinations(names, 2)), key=lambda x: -x[0])
    for s, i, j in savings:
        ri, rj = route_of[i], route_of[j]
        if ri == rj: continue
        ri_route, rj_route = routes[ri], routes[rj]
        if i not in (ri_route[0], ri_route[-1]) or j not in (rj_route[0], rj_route[-1]): continue
        if route_demand[ri]+route_demand[rj] > Q: continue
        if ri_route[0] == i: ri_route = ri_route[::-1]
        if rj_route[-1] == j: rj_route = rj_route[::-1]
        merged = ri_route + rj_route
        routes[ri] = merged; route_demand[ri] += route_demand[rj]
        for n in merged: route_of[n] = ri
        del routes[rj]; del route_demand[rj]
    return list(routes.values())

cw_routes = clarke_wright()
cw_costed = sorted(((route_cost_sorted(r), r) for r in cw_routes), key=lambda x: -x[0])
worst_cost, worst_route = cw_costed[0]
worst_cans = sum(demand(n) for n in worst_route)
print(f"\nClarke-Wright's most expensive trip: {len(worst_route)} dorms, {worst_cans} cans, cost {worst_cost:.3f} veh-min")
print(f"  dorms: {worst_route}")

# ---- exact MILP: best possible single 15-can trip from ALL 45 dorms (unconstrained by the other 9 trips)
prob = pulp.LpProblem("best_single_trip", pulp.LpMinimize)
x = {n: pulp.LpVariable(f"x_{n}", cat="Binary") for n in names}
z = pulp.LpVariable("z_max_depot_t", lowBound=0)
prob += 2*z + pulp.lpSum(x[n]*fixed_cost(n) for n in names)
prob += pulp.lpSum(x[n]*demand(n) for n in names) == worst_cans   # same load as the trip being checked
for n in names:
    prob += z >= dt(n)*x[n] - 1000*(1-x[n])  # z >= dt(n) only when x[n]=1 (bigM relax when 0)... actually z>=dt(n) when x=1 is enough since z>=0 is fine when x=0
    prob += z >= dt(n)*x[n]
status = prob.solve(pulp.PULP_CBC_CMD(msg=0))
assert pulp.LpStatus[status] == "Optimal", pulp.LpStatus[status]
best_cost = pulp.value(prob.objective)
best_set = [n for n in names if x[n].value() > 0.5]
print(f"\nMILP-exact best single {worst_cans}-can trip (chosen freely from all 45 dorms): cost {best_cost:.3f} veh-min")
print(f"  dorms: {sorted(best_set, key=dt)}")
gap = 100*(1 - best_cost/worst_cost)
print(f"\nClarke-Wright's trip vs the MILP-exact best possible {worst_cans}-can trip: {worst_cost:.3f} -> {best_cost:.3f} veh-min  ({gap:.1f}% gap)")
