#!/usr/bin/env python3
import os
"""
Item 2 of 4 (S10 facility location): is the depot where it should be?

We only have REAL measured depot-to-building travel times (depot_t) for the
CURRENT depot location (the project owner's Google-Maps figures). To test
alternative depot sites we need a distance metric that works for ANY
candidate point, so we:

  1. Calibrate a straight-line-to-minutes scale k from the 45 known
     (euclidean pixel distance, depot_t minutes) pairs at the CURRENT depot
     (least squares through the origin: depot_t ~ k * dist).
  2. Solve the continuous weighted 1-median (Weiszfeld's algorithm) over the
     45 building (x,y) positions, weighted by each building's resident
     count -- the people actually generating demand -- to find the location
     that minimizes total person-weighted travel distance.
  3. Estimate depot_t' at every building from the NEW location using the
     SAME calibration k (an estimate, not a measurement -- flagged as such).
  4. Recompute the Day-0 cost model (both the sequential-fill build and the
     Clarke-Wright build from the previous step) with the new depot_t', so
     the comparison is apples-to-apples against the already-reported 463 /
     449 veh-min baseline.

This is a genuine facility-location analysis, not a cosmetic map move --
but it rests on a modeled distance scale, not new ground survey, and that
limitation is reported, not hidden.
"""
import json, itertools, math

D = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dash_DATA.json")))
P = D["params"]
dorms = {d["name"]: d for d in D["dorms"]}
depot0 = (D["depot"]["x"], D["depot"]["y"])
Q = P["cap"]

names = list(dorms.keys())
pts = {n: (dorms[n]["x"], dorms[n]["y"]) for n in names}
pop = {n: sum(f["people"] for f in dorms[n]["floors"]) for n in names}
dt = {n: dorms[n]["depot_t"] for n in names}

def dist(a, b):
    return math.hypot(a[0]-b[0], a[1]-b[1])

# ---- 1. calibrate pixels -> minutes from the CURRENT depot's real measured times
num = sum(dt[n]*dist(depot0, pts[n]) for n in names)
den = sum(dist(depot0, pts[n])**2 for n in names)
k = num/den
pred = {n: k*dist(depot0, pts[n]) for n in names}
resid = [dt[n]-pred[n] for n in names]
sse = sum(r*r for r in resid)
sst = sum((dt[n]-sum(dt.values())/len(dt))**2 for n in names)
r2 = 1 - sse/sst
print(f"calibration: depot_t ~= {k:.5f} * pixel_dist   (through origin)")
print(f"fit quality: R^2 = {r2:.3f} over {len(names)} buildings (line-metric already disclosed as an approximation)")

# ---- 2. weighted 1-median via Weiszfeld's algorithm
def weiszfeld(weight, start, iters=500, eps=1e-9):
    x, y = start
    for _ in range(iters):
        wsum = 0.0; sx = 0.0; sy = 0.0; moved = False
        for n in names:
            px, py = pts[n]
            d = math.hypot(x-px, y-py)
            if d < eps:
                return (px, py)  # optimum collapses onto a demand point
            w = weight[n]/d
            wsum += w; sx += w*px; sy += w*py
        nx, ny = sx/wsum, sy/wsum
        if math.hypot(nx-x, ny-y) < 1e-7:
            x, y = nx, ny
            break
        x, y = nx, ny
    return (x, y)

depot_star = weiszfeld(pop, depot0)
print(f"\ncurrent depot (schematic coords): {depot0}")
print(f"1-median depot (people-weighted): ({depot_star[0]:.1f}, {depot_star[1]:.1f})")
print(f"shift: {dist(depot0, depot_star):.1f} px  (~{k*dist(depot0, depot_star):.2f} min at the calibrated scale)")

def weighted_total(weight, loc):
    return sum(weight[n]*dist(loc, pts[n]) for n in names)

wt0 = weighted_total(pop, depot0)
wt1 = weighted_total(pop, depot_star)
print(f"\nperson-weighted total distance -- current depot: {wt0:.0f} px-people")
print(f"person-weighted total distance -- 1-median depot: {wt1:.0f} px-people   ({100*(1-wt1/wt0):.1f}% lower)")

# ---- 3. estimated new depot_t at every building from the candidate site
dt_new = {n: k*dist(depot_star, pts[n]) for n in names}

# ---- 4. re-run the Day-0 cost model (sequential-fill + Clarke-Wright) with new depot_t
def vwork(lift, fh):
    if fh <= 0: return 0.0
    if lift: return P["lift_wait"] + 2*fh*P["lift_pf"]
    return fh*P["up_pf"] + fh*P["down_pf"]

def mk_driveT(dtmap):
    def driveT(a, b):
        if a == b: return 0.0
        if a == "DEPOT": return dtmap[b]
        if b == "DEPOT": return dtmap[a]
        return abs(dtmap[a]-dtmap[b])
    return driveT

def dorm_fhmax(n): return max(f["floor"] for f in dorms[n]["floors"])

def route_cost_floors(seq, driveT):
    c, last = 0.0, "DEPOT"
    for b, fl in seq:
        fh = max(f["floor"] for f in fl)
        c += driveT(last, b) + P["handling"] + vwork(dorms[b]["lift"], fh) + P["swap"]*len(fl)
        last = b
    c += driveT(last, "DEPOT")
    return c

def greedy_day0(dtmap):
    driveT = mk_driveT(dtmap)
    order = sorted(names, key=lambda n: dtmap[n])
    trips, cur, cc = [], [], 0
    for name in order:
        for f in dorms[name]["floors"]:
            if cc == Q:
                trips.append(cur); cur = []; cc = 0
            cur.append((name, f)); cc += 1
    if cur: trips.append(cur)
    seqs = []
    for tr in trips:
        byb = {}
        for name, f in tr: byb.setdefault(name, []).append(f)
        bs = sorted(byb.keys(), key=lambda n: dtmap[n])
        seqs.append([(b, byb[b]) for b in bs])
    costs = [route_cost_floors(s, driveT) for s in seqs]
    return costs

def clarke_wright(dtmap):
    driveT = mk_driveT(dtmap)
    demand = {n: len(dorms[n]["floors"]) for n in names}
    routes = {n: [n] for n in names}; route_of = {n: n for n in names}; route_demand = dict(demand)
    savings = []
    for i, j in itertools.combinations(names, 2):
        savings.append((driveT("DEPOT", i)+driveT("DEPOT", j)-driveT(i, j), i, j))
    savings.sort(key=lambda x: -x[0])
    for s, i, j in savings:
        ri, rj = route_of[i], route_of[j]
        if ri == rj: continue
        route_i, route_j = routes[ri], routes[rj]
        if i not in (route_i[0], route_i[-1]) or j not in (route_j[0], route_j[-1]): continue
        if route_demand[ri]+route_demand[rj] > Q: continue
        if route_i[0] == i: route_i = route_i[::-1]
        if route_j[-1] == j: route_j = route_j[::-1]
        merged = route_i + route_j
        routes[ri] = merged; route_demand[ri] += route_demand[rj]
        for n in merged: route_of[n] = ri
        del routes[rj]; del route_demand[rj]
    costs = []
    for seq in routes.values():
        c, last = 0.0, "DEPOT"
        for b in seq:
            fh = dorm_fhmax(b)
            c += driveT(last, b) + P["handling"] + vwork(dorms[b]["lift"], fh) + P["swap"]*demand[b]
            last = b
        c += driveT(last, "DEPOT")
        costs.append(c)
    return costs

g0 = greedy_day0(dt);      cw0 = clarke_wright(dt)
g1 = greedy_day0(dt_new);  cw1 = clarke_wright(dt_new)

print(f"\n--- Day-0 cost, current depot (re-verified baseline) ---")
print(f"sequential-fill: {sum(g0):.1f} veh-min ({len(g0)} trips)   Clarke-Wright: {sum(cw0):.1f} veh-min ({len(cw0)} trips)")
print(f"\n--- Day-0 cost, 1-median depot (estimated depot_t') ---")
print(f"sequential-fill: {sum(g1):.1f} veh-min ({len(g1)} trips)   Clarke-Wright: {sum(cw1):.1f} veh-min ({len(cw1)} trips)")
print(f"\ncombined effect (relocate depot + Clarke-Wright) vs today's sequential-fill/current-depot baseline:")
print(f"  {sum(g0):.1f} -> {sum(cw1):.1f} veh-min  ({100*(1-sum(cw1)/sum(g0)):.1f}% lower)")
