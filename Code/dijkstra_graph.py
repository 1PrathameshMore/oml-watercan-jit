#!/usr/bin/env python3
import os
"""
Item 3 of 4 (S7 shortest path): replace the line-metric dorm-to-dorm
approximation (driveT(i,j) = |depot_t_i - depot_t_j|) with real multi-hop
shortest-path distances over a walkway graph.

Why not just use raw Euclidean distance between every pair (what the failed
1-median attempt tried)? Because that already proved weak: straight-line
distance FROM THE DEPOT explains only R^2~=0.17 of the real measured
depot_t values -- real travel on this campus is circuitous, not radial.

Instead: build a k-nearest-neighbour PLANAR GRAPH over the 46 nodes (45
buildings + depot) in the verified schematic coordinate space, weight each
LOCAL edge by calibrated pixel distance, and run Dijkstra. Multi-hop
shortest paths should recover real-world circuity that a single straight
line cannot -- but this is only trustworthy if it is VALIDATED: Dijkstra's
depot-to-building distances must correlate much better with the 45 real
measured depot_t values than raw Euclidean did. If they don't, this
approach gets reported as a failure too, not quietly dropped.

Limitation disclosed up front: edges are k-nearest-neighbour connectivity,
not digitized from the photo's actual paved paths -- a further-refinement
opportunity (manual path tracing), not attempted here given how unreliable
manual pixel-reading proved earlier in this project.
"""
import json, math, heapq

D = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dash_DATA.json")))
dorms = {d["name"]: d for d in D["dorms"]}
depot0 = (D["depot"]["x"], D["depot"]["y"])
names = list(dorms.keys())
pts = {**{n: (dorms[n]["x"], dorms[n]["y"]) for n in names}, "DEPOT": depot0}
real_dt = {n: dorms[n]["depot_t"] for n in names}
all_nodes = names + ["DEPOT"]

def dist(a, b): return math.hypot(a[0]-b[0], a[1]-b[1])

# ---- baseline being replaced: raw euclidean straight-line, globally calibrated (same k as before)
num = sum(real_dt[n]*dist(depot0, pts[n]) for n in names)
den = sum(dist(depot0, pts[n])**2 for n in names)
k_global = num/den

def r2(pred, actual):
    mu = sum(actual.values())/len(actual)
    sse = sum((actual[n]-pred[n])**2 for n in actual)
    sst = sum((actual[n]-mu)**2 for n in actual)
    return 1 - sse/sst

euclid_pred = {n: k_global*dist(depot0, pts[n]) for n in names}
print(f"baseline (raw euclidean from depot, calibrated k={k_global:.5f} min/px): R^2 = {r2(euclid_pred, real_dt):.3f}")

# ---- build k-NN graph (undirected, symmetric) over all 46 nodes
def knn_graph(k):
    adj = {n: [] for n in all_nodes}
    for n in all_nodes:
        d2 = sorted((dist(pts[n], pts[m]), m) for m in all_nodes if m != n)[:k]
        for dd, m in d2:
            adj[n].append((m, dd)); adj[m].append((n, dd))
    # dedupe
    for n in adj:
        seen = {}
        for m, dd in adj[n]:
            if m not in seen or dd < seen[m]:
                seen[m] = dd
        adj[n] = list(seen.items())
    return adj

def dijkstra(adj, src):
    INF = float("inf")
    dd = {n: INF for n in all_nodes}; dd[src] = 0.0
    pq = [(0.0, src)]
    while pq:
        d_u, u = heapq.heappop(pq)
        if d_u > dd[u]: continue
        for v, w in adj[u]:
            nd = d_u + w
            if nd < dd[v]:
                dd[v] = nd; heapq.heappush(pq, (nd, v))
    return dd

best = None
for k in (3,4,5,6,8,10):
    adj = knn_graph(k)
    pixel_dist = dijkstra(adj, "DEPOT")
    # check connectivity
    if any(math.isinf(pixel_dist[n]) for n in names):
        print(f"k={k}: graph disconnected, skipping"); continue
    # calibrate pixel-graph-distance -> minutes using the SAME through-origin approach
    num2 = sum(real_dt[n]*pixel_dist[n] for n in names)
    den2 = sum(pixel_dist[n]**2 for n in names)
    kk = num2/den2
    pred = {n: kk*pixel_dist[n] for n in names}
    score = r2(pred, real_dt)
    print(f"k={k:2d}-NN graph: calibrated R^2 = {score:.3f}  (scale {kk:.5f} min/px-equivalent)")
    if best is None or score > best[0]:
        best = (score, k, adj, pixel_dist, kk)

print(f"\nbest: k={best[1]}-NN graph, R^2={best[0]:.3f} vs raw-euclidean R^2={r2(euclid_pred, real_dt):.3f}")
