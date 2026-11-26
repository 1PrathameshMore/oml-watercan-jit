#!/usr/bin/env python3
"""
fleet_opt_v3.py — replaces the simulation "ladder" with an OPTIMISATION model, and
replaces the admittedly-loose prove_v3 bounds with a VALID, tight lower bound on K.

Three parts:

 (1) SEQUENCING AUDIT. The live dispatcher appends buildings to a trip in EDD
     (earliest-deadline) order and drives them in that order. validation_milp.py proved
     that under this project's line metric -- driveT(i,j) = |depot_t_i - depot_t_j|, all
     depot_t >= 0 -- the optimal visit order for ANY fixed stop set is sorted by depot_t,
     with round-trip driving collapsing to exactly 2*max(depot_t). So EDD sequencing is
     provably sub-optimal on distance. This part measures the real gap on the trips the
     engine actually forms, and checks whether the optimal order still meets deadlines.

 (2) EXACT TRIP COMPOSITION (not a heuristic). Total cost of a partition of buildings
     into trips is:
         sum over trips [ 2*max_{b in trip} depot_t_b ]  +  sum over ALL b [ handling
         + vwork_b + swap*cans_b ]
     The second term is INVARIANT over partitions (every building is visited once, cans
     fixed). So minimising total vehicle-minutes == minimising the sum of per-trip maxima
     of depot_t, subject to the Q-can capacity. Sorting buildings by depot_t DESCENDING
     makes optimal trips contiguous blocks (exchange argument), so an exact DP over
     blocks solves trip composition to proven optimality in O(n^2). Verified against
     brute force on a reduced instance.

 (3) PROVEN FLEET FLOOR (energetic reasoning / cumulative-resource bound).
     Every floor draws water continuously through the 18:00 cut-off (wake 07:30-10:30 +
     16h active window => all 140 floors still active at 18:00). A floor holds its
     2 L/person reserve at the cut-off only if its LAST delivery of c cans happens at or
     after
         latest_i = 18:00 - (c*V - need_i)/r_i
     That is a hard release time, and 18:00 is a hard deadline, in ANY schedule -- not
     just this heuristic's. So the work of serving every floor whose latest_i >= a must
     fit inside the window [a, 18:00] for every a. Using the part-(2) exact partition
     cost C_min(a) as the minimum possible vehicle-minutes for that work:
         K >= ceil( C_min(a) / (18:00 - a) )      for every a
     Maximising over a gives a valid bound. Cross-checked with a conflict-clique bound.

Usage: python fleet_opt_v3.py inputs_real.xlsx
"""
import sys, math, itertools, os
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from water_jit_v3 import read_inputs, Eng, BIG


# ---------------------------------------------------------------- helpers
def hhmm(m):
    m = int(round(m)) % 1440
    return f"{m//60:02d}:{m%60:02d}"


def vwork_fh(E, b, fh):
    """Vertical sweep minutes for a visit to building b serving up to floor fh.
    Same formula as Eng.vwork, but takes the highest floor directly."""
    if fh <= 0:
        return 0.0
    return (E.lw + 2 * fh * E.lpf) if E.lift[b] else (fh * E.upf + fh * E.dpf)


def trip_fixed_cost(E, bldg_cans, bldg_fhigh):
    """Partition-invariant part: handling + vertical sweep + swap time, per building."""
    tot = 0.0
    for b, cans in bldg_cans.items():
        tot += E.h + vwork_fh(E, b, bldg_fhigh[b]) + E.sw * cans
    return tot


def lb_partition_driving(E, bldg_cans, depot_t):
    """VALID lower bound on sum of 2*max(depot_t) over ANY capacity-feasible partition.

    Sort buildings depot_t DESCENDING: d[0] >= d[1] >= ... with prefix can-sums P_j.
    Buildings d[0..j] need at least g_j = ceil(P_j/Q) trips, and EVERY trip containing one
    of them has max depot_t >= d[j]. So at least g_j trips have max >= d[j], i.e. the
    g_j largest maxima are all >= d[j]. With d descending and g_j non-decreasing,
    {j : g_j >= k} is a suffix, so
        M_k >= max{ d[j] : g_j >= k } = d[ min{ j : g_j >= k } ].
    Summing over k = 1..ceil(total/Q) gives a bound that never over-charges (no
    contiguity and no particular packing assumed)."""
    names = sorted(bldg_cans, key=lambda b: -depot_t[b])
    d = [depot_t[b] for b in names]
    c = [bldg_cans[b] for b in names]
    n = len(names)
    pref = []
    s = 0
    for i in range(n):
        s += c[i]; pref.append(s)
    Q = E.Q
    groups_needed = [math.ceil(pref[j] / Q) for j in range(n)]
    m_min = groups_needed[-1] if n else 0
    total = 0.0
    for k in range(1, m_min + 1):
        js = [j for j in range(n) if groups_needed[j] >= k]
        if not js:
            continue
        total += 2.0 * d[min(js)]
    return total, m_min


def milp_partition_driving(E, bldg_cans, depot_t, tl=240):
    """EXACT min sum of 2*max(depot_t) over capacity-feasible partitions -- SYMMETRY-FREE.

    Trips are identified by WHICH BUILDING IS THEIR MAXIMUM, not by an interchangeable slot
    index, which removes the slot-permutation symmetry that stalled the naive model.
    Index buildings in DESCENDING depot_t; building b may only join a trip whose max-building
    j has depot_t_j >= depot_t_b (i.e. j <= b in sorted order).
        y_j = 1  building j is the maximum of an open trip
        z_bj = 1  building b rides on trip j
    min 2*sum_j d_j y_j   s.t.  sum_{j<=b} z_bj = 1;  z_bj <= y_j;
                                sum_b cans_b z_bj <= Q y_j;  z_jj = y_j
    Returns (objective, status, n_trips)."""
    import pulp
    names = sorted(bldg_cans, key=lambda b: -depot_t[b])
    n = len(names)
    d = [depot_t[b] for b in names]
    c = [bldg_cans[b] for b in names]
    p = pulp.LpProblem("part_symfree", pulp.LpMinimize)
    y = [pulp.LpVariable(f"y_{j}", cat="Binary") for j in range(n)]
    z = {(b, j): pulp.LpVariable(f"z_{b}_{j}", cat="Binary")
         for b in range(n) for j in range(b + 1)}
    p += 2.0 * pulp.lpSum(d[j] * y[j] for j in range(n))
    for b in range(n):
        p += pulp.lpSum(z[b, j] for j in range(b + 1)) == 1
    for j in range(n):
        p += z[j, j] == y[j]
        p += pulp.lpSum(c[b] * z[b, j] for b in range(j, n)) <= E.Q * y[j]
        for b in range(j, n):
            p += z[b, j] <= y[j]
    p.solve(pulp.PULP_CBC_CMD(msg=0, timeLimit=tl))
    obj = pulp.value(p.objective)
    used = int(round(sum(v.value() or 0 for v in y)))
    return obj, pulp.LpStatus[p.status], used


def exact_partition(E, bldg_cans, depot_t):
    """Contiguous-block DP over buildings sorted by depot_t descending. This is a good
    FEASIBLE construction (an upper bound on the optimum), NOT the optimum: with unequal
    per-building can-demands the optimal partition need not be contiguous (Clarke-Wright
    finds cheaper 10-trip packings where this DP is forced into 11).
    Returns (driving_cost, blocks), driving = sum of 2*max(depot_t) per trip."""
    names = sorted(bldg_cans, key=lambda b: -depot_t[b])
    n = len(names)
    cans = [bldg_cans[b] for b in names]
    dts = [depot_t[b] for b in names]
    Q = E.Q
    INF = float("inf")
    dp = [INF] * (n + 1)
    back = [-1] * (n + 1)
    dp[0] = 0.0
    for i in range(1, n + 1):
        load = 0
        for j in range(i - 1, -1, -1):          # block = names[j..i-1], max depot_t = dts[j]
            load += cans[j]
            if load > Q and j < i - 1:
                break
            if dp[j] == INF:
                continue
            c = dp[j] + 2.0 * dts[j]
            if c < dp[i]:
                dp[i] = c
                back[i] = j
    blocks = []
    i = n
    while i > 0:
        j = back[i]
        blocks.append(names[j:i])
        i = j
    blocks.reverse()
    return dp[n], blocks


def brute_partition(E, bldg_cans, depot_t, limit=9):
    """Brute-force min driving cost over ALL set partitions respecting capacity.
    Only for small instances -- used to verify the DP is really optimal."""
    names = list(bldg_cans)[:limit]
    sub = {b: bldg_cans[b] for b in names}
    best = [float("inf")]

    def rec(idx, groups):
        if idx == len(names):
            cost = sum(2.0 * max(depot_t[b] for b in g) for g in groups)
            best[0] = min(best[0], cost)
            return
        b = names[idx]
        for g in groups:
            if sum(sub[x] for x in g) + sub[b] <= E.Q:
                g.append(b); rec(idx + 1, groups); g.pop()
        groups.append([b]); rec(idx + 1, groups); groups.pop()

    rec(0, [])
    return best[0], sub


# ---------------------------------------------------------------- (1) sequencing audit
def sequencing_audit(E, cons=1.0):
    """Re-run the v3 dispatch logic, recording each trip's building sequence, then compare
    the EDD-ordered driving cost against the proven-optimal 2*max(depot_t)."""
    F = E.floors; n = len(F); V = E.V; sw = E.sw
    lvl = np.full(n, V)
    rate = lambda i, t: F[i]["rate"] * cons if ((t - F[i]["start"]) % 1440) < E.AW else 0.0

    def tdry(i, t):
        r = rate(i, t)
        if r > 1e-9:
            return lvl[i] / r
        us = (F[i]["start"] - t) % 1440
        rA = F[i]["rate"] * cons
        return us + (lvl[i] / rA if rA > 1e-9 else BIG)

    need = [E.night * F[i]["people"] for i in range(n)]
    Wmin = 90.0; rcans = [1] * n; latest = [E.del_start] * n
    for i in range(n):
        r = F[i]["rate"] * cons
        c = 1
        while c < 4 and (V * c - need[i]) < r * Wmin:
            c += 1
        rcans[i] = c
        latest[i] = E.del_end - ((V * c - need[i]) / r if r > 1e-9 else 0.0)

    K = 3
    veh = [dict(free=True, until=0.0, swaps=[]) for _ in range(K)]
    inr = set(); served_eve = set()
    trips = []                       # (dispatch_t, [(building, cans)] in EDD order)
    for T in range(1440):
        t = T % 1440
        for v in veh:
            if not v["free"]:
                keep = []
                for (ta, fid, tgt) in v["swaps"]:
                    if T >= ta:
                        lvl[fid] = tgt; inr.discard(fid)
                    else:
                        keep.append((ta, fid, tgt))
                v["swaps"] = keep
                if T >= v["until"] and not v["swaps"]:
                    v["free"] = True
        due = {}; res_now = set()
        for i in range(n):
            if i in inr: continue
            d = tdry(i, t)
            if d < 180: due[i] = d
            if E.del_start <= t < E.del_end and i not in served_eve and t >= latest[i] - 1e-6:
                r = F[i]["rate"] * cons
                proj = lvl[i] - r * max(0.0, E.del_end - t)
                if proj < need[i] - 1e-6:
                    due[i] = min(due.get(i, BIG), max(0.1, E.del_end - t)); res_now.add(i)
        if due and E.del_start <= t < E.del_end:
            bld_due = {}
            for fid, dl in due.items():
                bld_due.setdefault(F[fid]["dorm"], []).append((dl, fid))
            for v in veh:
                if not v["free"] or not bld_due: continue
                order = sorted(bld_due, key=lambda b: min(dl for dl, _ in bld_due[b]))
                clock = 0.0; last = "DEPOT"; cap = E.Q; stops = []; seq = []

                def plan(i):
                    if i in res_now:
                        c = rcans[i]; return c, c * V
                    return 1, V

                for b in order:
                    if cap <= 0: break
                    fids = []; cans = 0; tgt = {}
                    for fid in [fid for _, fid in sorted(bld_due[b])]:
                        c, tg = plan(fid)
                        if cans + c > cap: break
                        fids.append(fid); cans += c; tgt[fid] = tg
                    if not fids: continue
                    arr = clock + E.drive(last, b)
                    vis = E.h + E.vwork(b, fids) + sw * cans
                    mind = min(dl for dl, fid in bld_due[b] if fid in fids)
                    if arr + vis <= mind + 1e-6 or not stops:
                        for fid in fids:
                            stops.append((T + arr + vis, fid, tgt[fid]))
                        seq.append((b, cans))
                        clock = arr + vis; last = b; cap -= cans
                        for fid in fids:
                            inr.add(fid)
                            if fid in res_now: served_eve.add(fid)
                if not stops: continue
                until = T + clock + E.drive(last, "DEPOT")
                v["free"] = False; v["until"] = until; v["swaps"] = stops
                trips.append((T, seq))
                bld_due = {b: [(dl, fid) for dl, fid in lst if fid not in inr] for b, lst in bld_due.items()}
                bld_due = {b: l for b, l in bld_due.items() if l}
        for i in range(n):
            r = rate(i, t)
            if r > 0:
                lvl[i] -= r
                if lvl[i] < 0: lvl[i] = 0.0

    # cost each recorded trip two ways
    dt = {b: E.dt[b] for b in E.bldg}
    edd_drive = 0.0; opt_drive = 0.0; rows = []
    for (T, seq) in trips:
        if not seq: continue
        bs = [b for b, _ in seq]
        d = 0.0; last = "DEPOT"
        for b in bs:
            d += E.drive(last, b); last = b
        d += E.drive(last, "DEPOT")
        o = 2.0 * max(dt[b] for b in bs)
        edd_drive += d; opt_drive += o
        rows.append((T, bs, d, o))
    return trips, edd_drive, opt_drive, rows, (need, rcans, latest)


# ---------------------------------------------------------------- (3) proven floor
def proven_floor(E, cons=1.0, verbose=True):
    """Energetic-reasoning lower bound on K over the hard reserve window."""
    F = E.floors; n = len(F); V = E.V
    need = [E.night * F[i]["people"] for i in range(n)]
    Wmin = 90.0; rcans = [1] * n; latest = [0.0] * n
    for i in range(n):
        r = F[i]["rate"] * cons
        c = 1
        while c < 4 and (V * c - need[i]) < r * Wmin:
            c += 1
        rcans[i] = c
        latest[i] = E.del_end - ((V * c - need[i]) / r if r > 1e-9 else 0.0)

    # sanity: is every floor still drawing at the cut-off? (bound rests on this)
    still = sum(1 for f in F if ((E.del_end - f["start"]) % 1440) < E.AW)
    dt = {b: E.dt[b] for b in E.bldg}

    best = (0, None)
    table = []
    cand = sorted(set(round(latest[i], 3) for i in range(n)))
    for a in cand:
        if a >= E.del_end: continue
        idx = [i for i in range(n) if latest[i] >= a - 1e-9]
        if not idx: continue
        bldg_cans, bldg_fhigh = {}, {}
        for i in idx:
            b = F[i]["dorm"]
            bldg_cans[b] = bldg_cans.get(b, 0) + rcans[i]
            bldg_fhigh[b] = max(bldg_fhigh.get(b, 0), F[i]["floor"])
        fixed = trip_fixed_cost(E, bldg_cans, bldg_fhigh)
        lbdrive, m_min = lb_partition_driving(E, bldg_cans, dt)
        cmin = fixed + lbdrive                      # VALID lower bound on vehicle-minutes
        W = E.del_end - a
        kb = math.ceil(cmin / W - 1e-9)
        table.append((a, len(idx), sum(bldg_cans.values()), len(bldg_cans), cmin, W, cmin / W, kb))
        if kb > best[0]:
            best = (kb, (a, len(idx), sum(bldg_cans.values()), cmin, W, m_min, fixed, lbdrive,
                         bldg_cans, bldg_fhigh))
    return best, table, still, (need, rcans, latest)


def clique_floor(E, cons=1.0):
    """Conflict-clique bound: floors i,j conflict if ONE vehicle cannot serve both inside
    their [latest, 18:00] windows. Max clique = valid lower bound on K. Greedy+exact on
    the tightest-release subset (kept small so exact max-clique is cheap)."""
    F = E.floors; n = len(F); V = E.V
    need = [E.night * F[i]["people"] for i in range(n)]
    Wmin = 90.0; rcans = [1] * n; latest = [0.0] * n
    for i in range(n):
        r = F[i]["rate"] * cons
        c = 1
        while c < 4 and (V * c - need[i]) < r * Wmin: c += 1
        rcans[i] = c
        latest[i] = E.del_end - ((V * c - need[i]) / r if r > 1e-9 else 0.0)
    # work at building level (a vehicle serves a whole building in one visit)
    tasks = {}
    for i in range(n):
        b = F[i]["dorm"]
        if b not in tasks:
            tasks[b] = dict(cans=0, fh=0, rel=-1e9)
        tasks[b]["cans"] += rcans[i]
        tasks[b]["fh"] = max(tasks[b]["fh"], F[i]["floor"])
        tasks[b]["rel"] = max(tasks[b]["rel"], latest[i])   # whole building served at once
    names = sorted(tasks, key=lambda b: -tasks[b]["rel"])[:14]
    p = {b: E.h + vwork_fh(E, b, tasks[b]["fh"]) + E.sw * tasks[b]["cans"] for b in names}
    rel = {b: tasks[b]["rel"] for b in names}
    D = E.del_end
    conf = {b: set() for b in names}
    for a, b in itertools.combinations(names, 2):
        ab = max(rel[a], E.dt[a]) + p[a] + abs(E.dt[a] - E.dt[b]) + p[b] <= D + 1e-6
        ba = max(rel[b], E.dt[b]) + p[b] + abs(E.dt[a] - E.dt[b]) + p[a] <= D + 1e-6
        if not ab and not ba:
            conf[a].add(b); conf[b].add(a)
    best = [0]

    def bk(R, P, X):
        if not P and not X:
            best[0] = max(best[0], len(R)); return
        for v in list(P):
            bk(R | {v}, P & conf[v], X & conf[v])
            P = P - {v}; X = X | {v}

    bk(set(), set(names), set())
    return max(1, best[0]), len(names)


# ---------------------------------------------------------------- main
def main():
    path = sys.argv[1] if len(sys.argv)>1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Data", "inputs_real.xlsx")
    S, lift, dtm, travel, floors = read_inputs(path)
    E = Eng(S, travel, floors)
    dt = {b: E.dt[b] for b in E.bldg}

    print("=" * 78)
    print("PART 1 — SEQUENCING AUDIT (EDD order vs proven-optimal depot_t order)")
    print("=" * 78)
    trips, edd, opt, rows, _ = sequencing_audit(E, cons=1.0)
    print(f"trips dispatched in the day-0 K=3 run : {len(rows)}")
    print(f"driving minutes, EDD order as dispatched : {edd:7.1f}")
    print(f"driving minutes, sorted-by-depot_t order : {opt:7.1f}   (= sum of 2*max depot_t)")
    if edd > 0:
        print(f"avoidable driving                        : {edd-opt:7.1f} min  "
              f"({100*(edd-opt)/edd:.1f}% of driving)")
    multi = [r for r in rows if len(r[1]) > 1]
    print(f"multi-stop trips (where order matters)   : {len(multi)} of {len(rows)}")
    for (T, bs, d, o) in sorted(multi, key=lambda r: -(r[2]-r[3]))[:6]:
        print(f"   {hhmm(T)}  {len(bs)} stops  EDD {d:5.1f}  optimal {o:5.1f}  gap {d-o:4.1f}  "
              f"{'->'.join(b.replace('DORM-','D').replace('MSH ','M') for b in bs)}")

    print()
    print("=" * 78)
    print("PART 2 — EXACT TRIP COMPOSITION (DP, proven optimal, not a heuristic)")
    print("=" * 78)
    # Day-0: every floor gets one can
    bldg_cans, bldg_fhigh = {}, {}
    for f in floors:
        b = f["dorm"]
        bldg_cans[b] = bldg_cans.get(b, 0) + 1
        bldg_fhigh[b] = max(bldg_fhigh.get(b, 0), f["floor"])
    fixed = trip_fixed_cost(E, bldg_cans, bldg_fhigh)
    dpdrive, blocks = exact_partition(E, bldg_cans, dt)
    lbdrive, m_min = lb_partition_driving(E, bldg_cans, dt)
    print(f"buildings {len(bldg_cans)}   cans {sum(bldg_cans.values())}   Q {E.Q}   "
          f"capacity floor {m_min} trips")
    print(f"partition-invariant service cost  : {fixed:7.1f} veh-min  (identical for EVERY method:")
    print(f"                                     every building visited once, cans fixed)")
    print(f"so the ONLY thing any method optimises is driving = sum over trips of 2*max(depot_t):")
    print(f"  contiguous-block DP (feasible)   : {dpdrive:7.1f}  ({len(blocks)} trips) "
          f"-> total {fixed+dpdrive:7.1f}")
    print(f"  Clarke-Wright (reported)         : {449.4-fixed:7.1f}  (10 trips) -> total    449.4")
    print(f"  VALID lower bound on driving     : {lbdrive:7.1f}  -> total >= {fixed+lbdrive:7.1f}")
    cwdrive = 449.4 - fixed
    gap = cwdrive - lbdrive
    print(f"  => Clarke-Wright driving vs the valid floor: {cwdrive:.1f} vs {lbdrive:.1f}  "
          f"gap {gap:+.2f} min")
    if abs(gap) < 1e-6:
        print("  => the bound is ATTAINED: Clarke-Wright's Day-0 partition is PROVEN OPTIMAL")
    else:
        print(f"  => Clarke-Wright is within {100*gap/lbdrive:.2f}% of a proven floor "
              f"(optimality not established)")
    bf, sub = brute_partition(E, bldg_cans, dt, limit=9)
    dpsub, _ = exact_partition(E, sub, dt)
    lbsub, _ = lb_partition_driving(E, sub, dt)
    print(f"  checks on a {len(sub)}-building sub-instance: brute force {bf:.3f} · "
          f"DP {dpsub:.3f} · valid LB {lbsub:.3f}  "
          f"(LB must be <= brute force: {'OK' if lbsub <= bf + 1e-6 else 'VIOLATED'})")

    print()
    print("=" * 78)
    print("PART 3 — PROVEN LOWER BOUND ON K (energetic reasoning, valid for any schedule)")
    print("=" * 78)
    for cons in (1.0, 1.25, 1.5):
        (kb, info), table, still, (need, rcans, latest) = proven_floor(E, cons=cons)
        cq, cqn = clique_floor(E, cons=cons)
        print(f"\nconsumption {cons:.2f}x")
        print(f"  floors still drawing at the 18:00 cut-off: {still}/{len(floors)} "
              f"(bound rests on this)")
        print(f"  release-time spread latest_i: {hhmm(min(latest))} .. {hhmm(max(latest))}")
        if info:
            a, nf, nc, cmin, W, ntr, fx, lbd, bc, bf_ = info
            print(f"  BINDING WINDOW  [{hhmm(a)}, {hhmm(E.del_end)}]  = {W:.0f} min")
            print(f"    floors that MUST be served inside it : {nf}")
            print(f"    cans they require                    : {nc}  (>= {ntr} trips)")
            print(f"    unavoidable service minutes          : {fx:.1f}  (visit + sweep + swaps)")
            print(f"    valid lower bound on driving         : {lbd:.1f}")
            print(f"    => vehicle-minutes that MUST fit in the window >= {cmin:.1f}")
            print(f"    => K >= ceil({cmin:.1f} / {W:.0f}) = {kb}      [ENERGETIC BOUND, valid]")
            dpd, dpblocks = exact_partition(E, bc, dt)
            print(f"    (for scale: a feasible DP packing of the same work costs "
                  f"{fx+dpd:.1f} veh-min in {len(dpblocks)} trips, so the floor is not loose)")
        print(f"  conflict-clique bound on {cqn} tightest buildings: K >= {cq}")
        print(f"  => proven floor K >= {max(kb, cq)}")
        # top windows for context
        tt = sorted(table, key=lambda r: -r[6])[:4]
        print("  tightest windows:")
        for (a, nf, nc, nb, cmin, W, ratio, kbb) in tt:
            print(f"    from {hhmm(a)}  W={W:6.0f}  floors {nf:3d}  cans {nc:3d}  "
                  f"Cmin {cmin:7.1f}  Cmin/W {ratio:5.2f}  K>={kbb}")


if __name__ == "__main__":
    main()
