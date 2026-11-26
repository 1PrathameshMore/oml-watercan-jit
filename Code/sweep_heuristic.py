#!/usr/bin/env python3
import os
"""
Sweep Heuristic (S9, Wren 1971 / Gillett & Miller 1974) applied to the Day-0
full-provisioning problem, as a THIRD construction method alongside the
existing sequential-fill baseline (463 veh-min) and Clarke-Wright (449
veh-min, item 1).

Sweep is genuinely different in kind from the other two: it clusters
buildings by their ANGULAR position around the depot in real 2D space
(not by depot_t or by savings), then solves a mini-TSP per cluster. This
is the only one of the three methods that uses the actual (x,y) campus
geometry for its construction logic rather than the 1D depot_t line.

For a fair, apples-to-apples comparison, trip COST is still evaluated
with the project's one cost model throughout -- and, since driveT is a
genuine 1-D line metric (every depot_t >= 0), the optimal visit order
for any fixed cluster is the already-proven sorted-by-depot_t order
(see the Report's S5/S6 exact check). So: Sweep decides WHICH buildings
share a trip (new logic, real geometry); sequencing within each trip uses
the same proven-optimal rule applied to greedy and Clarke-Wright. That
isolates the one thing actually being tested -- trip composition -- from
sequencing, which is already settled.
"""
import json, math

D = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dash_DATA.json")))
P = D["params"]
dorms = {d["name"]: d for d in D["dorms"]}
depot = (D["depot"]["x"], D["depot"]["y"])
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

def route_cost(cluster):
    """optimal (proven) sorted-by-depot_t sequencing cost for a fixed cluster."""
    if not cluster: return 0.0
    return 2*max(dt(n) for n in cluster) + sum(fixed_cost(n) for n in cluster)

# ---- Sweep construction: angle around the depot in real (x,y) schematic space
def angle(n):
    x, y = dorms[n]["x"], dorms[n]["y"]
    return math.atan2(y - depot[1], x - depot[0])

def sweep(start_angle=0.0):
    order = sorted(names, key=lambda n: (angle(n) - start_angle) % (2*math.pi))
    clusters, cur, cload = [], [], 0
    for n in order:
        if cload + demand(n) > Q:
            clusters.append(cur); cur, cload = [], 0
        cur.append(n); cload += demand(n)
    if cur: clusters.append(cur)
    return clusters

# Sweep's starting angle is a free choice (classical weakness of the heuristic) --
# try a spread of starting angles and report both a "first guess" and the best,
# same way the algorithm is actually used in practice (re-run from a few starts).
results = []
for k in range(12):
    start = k * (2*math.pi/12)
    clusters = sweep(start)
    total = sum(route_cost(c) for c in clusters)
    results.append((start, len(clusters), total, clusters))

results.sort(key=lambda r: r[2])
best_start, best_trips, best_total, best_clusters = results[0]
first_start, first_trips, first_total, first_clusters = next(r for r in results if abs(r[0]) < 1e-9)

print(f"dorms={len(names)}  total cans={sum(demand(n) for n in names)}  Q={Q}")
print(f"\nSweep, starting angle = 0 (first guess): {first_trips} trips, {first_total:.2f} veh-min")
print(f"Sweep, best of 12 starting angles:         {best_trips} trips, {best_total:.2f} veh-min  (start={math.degrees(best_start):.0f} deg)")
print(f"\nreference -- sequential-fill (greedy): 463 veh-min, 10 trips")
print(f"reference -- Clarke-Wright:             449 veh-min, 10 trips")

print(f"\nbest-sweep trip breakdown:")
for c in sorted(best_clusters, key=lambda c: -route_cost(c)):
    cans = sum(demand(n) for n in c)
    print(f"  cost={route_cost(c):6.2f}  cans={cans:2d}  dorms={sorted(c, key=dt)}")
