#!/usr/bin/env python3
import os
"""
Clarke-Wright savings algorithm for the Day-0 full-provisioning problem
(every one of the 140 floors needs one 20L can delivered, vehicle capacity
Q=15 cans), compared against the dashboard's current greedy (depot-time-
sorted, sequential bin-pack) construction -- same cost model, same data,
so the two are directly comparable.

Cost model is ported 1:1 from build_dash.py's driveT()/vwork()/day0Est():
  driveT(a,b)   = |depot_t_a - depot_t_b|           (line-metric travel)
  vwork(lift,h) = lift_wait + 2*h*lift_pf            if lift
                = h*up_pf + h*down_pf                if stairs
  route cost    = sum over stops in visit order of
                     driveT(prev,stop) + handling + vwork(lift,maxfloor) + swap*cans
                   + driveT(last,"DEPOT")
"""
import json, itertools

D = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dash_DATA.json")))
P = D["params"]
dorms = {d["name"]: d for d in D["dorms"]}
Q = P["cap"]  # 15

def vwork(lift, fh):
    if fh <= 0:
        return 0.0
    if lift:
        return P["lift_wait"] + 2 * fh * P["lift_pf"]
    return fh * P["up_pf"] + fh * P["down_pf"]

def driveT(a, b):
    if a == b:
        return 0.0
    if a == "DEPOT":
        return dorms[b]["depot_t"]
    if b == "DEPOT":
        return dorms[a]["depot_t"]
    return abs(dorms[a]["depot_t"] - dorms[b]["depot_t"])

def dorm_demand(name):
    return len(dorms[name]["floors"])          # 1 can per floor, day-0

def dorm_fhmax(name):
    return max(f["floor"] for f in dorms[name]["floors"])

def route_cost(seq):
    """seq: ordered list of dorm names visited by one vehicle in one trip (whole-dorm demand)."""
    c, last = 0.0, "DEPOT"
    for b in seq:
        c += driveT(last, b) + P["handling"] + vwork(dorms[b]["lift"], dorm_fhmax(b)) + P["swap"] * dorm_demand(b)
        last = b
    c += driveT(last, "DEPOT")
    return c

def route_cost_floors(seq):
    """seq: ordered list of (dorm_name, floor_list) -- scopes vwork/swap to only the floors
    actually carried on THIS visit, so a dorm split across two trips is charged correctly
    (fixes a bug in an earlier version of this script that used each dorm's FULL floor
    count/max-floor at every occurrence, double/triple-counting split dorms' cost)."""
    c, last = 0.0, "DEPOT"
    for b, fl in seq:
        fh = max(f["floor"] for f in fl)
        c += driveT(last, b) + P["handling"] + vwork(dorms[b]["lift"], fh) + P["swap"] * len(fl)
        last = b
    c += driveT(last, "DEPOT")
    return c

all_dorms = list(dorms.keys())
total_demand = sum(dorm_demand(n) for n in all_dorms)
print(f"dorms={len(all_dorms)}  total floors(=cans)={total_demand}  Q={Q}  capacity-bound trips={-(-total_demand//Q)}")

# ---------------------------------------------------------------- baseline: current dashboard greedy
# Ported 1:1 from build_dash.py's live day0Est(): bin-pack individual FLOORS (not whole dorms) in
# depot_t order, so a dorm can be split across two trips; each trip is costed on only the floors it
# actually carries for a split dorm (matches the dashboard engine exactly).
def greedy_day0():
    order = sorted(all_dorms, key=lambda n: dorms[n]["depot_t"])
    trips, cur, cc = [], [], 0
    for name in order:
        for f in dorms[name]["floors"]:
            if cc == Q:
                trips.append(cur); cur = []; cc = 0
            cur.append((name, f)); cc += 1
    if cur:
        trips.append(cur)
    seqs = []
    for tr in trips:
        byb = {}
        for name, f in tr:
            byb.setdefault(name, []).append(f)
        bs = sorted(byb.keys(), key=lambda n: dorms[n]["depot_t"])
        seqs.append([(b, byb[b]) for b in bs])
    costs = [route_cost_floors(s) for s in seqs]
    seqs_names = [[b for b, _ in s] for s in seqs]
    return seqs_names, costs

greedy_seqs, greedy_costs = greedy_day0()
print(f"\n--- greedy (current dashboard) ---")
print(f"trips={len(greedy_seqs)}  total_cost={sum(greedy_costs):.1f} min  max_trip_cost={max(greedy_costs):.1f} min")

# ---------------------------------------------------------------- Clarke-Wright savings construction
# Atomic demands: every dorm's full floor-count (1-6) fits inside Q=15 on its own, so (unlike the
# greedy above) no dorm is ever split mid-visit across two trips -- a strictly more realistic policy.
def clarke_wright():
    routes = {n: [n] for n in all_dorms}       # dorm -> its current route (list), route identity = id(list) via wrapper
    demand = {n: dorm_demand(n) for n in all_dorms}
    route_of = {n: n for n in all_dorms}       # dorm -> route-key (one of the dorm names used as the route's id)
    route_demand = dict(demand)

    savings = []
    for i, j in itertools.combinations(all_dorms, 2):
        s = driveT("DEPOT", i) + driveT("DEPOT", j) - driveT(i, j)
        savings.append((s, i, j))
    savings.sort(key=lambda x: -x[0])

    for s, i, j in savings:
        ri, rj = route_of[i], route_of[j]
        if ri == rj:
            continue
        route_i, route_j = routes[ri], routes[rj]
        # Only endpoints of a route may be joined to another route's endpoint (classic C-W rule)
        if i not in (route_i[0], route_i[-1]) or j not in (route_j[0], route_j[-1]):
            continue
        if route_demand[ri] + route_demand[rj] > Q:
            continue
        # orient both routes so i is at the end of route_i and j is at the start of route_j
        if route_i[0] == i:
            route_i = route_i[::-1]
        if route_j[-1] == j:
            route_j = route_j[::-1]
        merged = route_i + route_j
        new_key = ri
        routes[new_key] = merged
        route_demand[new_key] = route_demand[ri] + route_demand[rj]
        for name in merged:
            route_of[name] = new_key
        del routes[rj]; del route_demand[rj]

    seqs = list(routes.values())
    costs = [route_cost(s) for s in seqs]
    return seqs, costs

cw_seqs, cw_costs = clarke_wright()
print(f"\n--- Clarke-Wright (savings construction, atomic dorm demand) ---")
print(f"trips={len(cw_seqs)}  total_cost={sum(cw_costs):.1f} min  max_trip_cost={max(cw_costs):.1f} min")
print(f"trip sizes (dorms/trip): {sorted([len(s) for s in cw_seqs], reverse=True)}")
print(f"trip loads (cans/trip):  {sorted([sum(dorm_demand(n) for n in s) for s in cw_seqs], reverse=True)}")

def mk(costs, K):
    load = [0.0]*max(1,K)
    for c in sorted(costs, reverse=True):
        m = min(range(len(load)), key=lambda i: load[i])
        load[m] += c
    return max(load)

print(f"\n--- makespan comparison across fleet size K (minutes) ---")
print(f"{'K':>3}  {'greedy':>8}  {'C-W':>8}")
for K in range(1,7):
    print(f"{K:>3}  {mk(greedy_costs,K):8.1f}  {mk(cw_costs,K):8.1f}")
