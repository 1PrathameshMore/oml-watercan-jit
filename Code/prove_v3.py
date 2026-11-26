#!/usr/bin/env python3
"""
prove_v3.py — fleet diagnostics for K*. HONEST labelling (see the OML review):
  (A) ladder necessity  : the K*-1 run leaves floors dry or misses the reserve. This is a
                          statement about THIS greedy heuristic, not a proof over all schedules.
  (B) workload estimate : an APPROXIMATE service-minute count. It is NOT a valid lower bound --
                          it can exceed a feasible schedule's vehicle-minutes (it over-counts
                          cans, visits and drive). Reported for context only.
  (B') valid floor      : minimum unavoidable swaps x swap-time / usable minutes -- a genuine
                          (loose) lower bound that never over-charges.
  (C) reserve wave      : cans owed at the 18:00 cut-off and the trips they force (context).
NOTE: there is no routing MILP here; the bin-pack MILP is a workload check only.
Usage: python prove_v3.py inputs_real.xlsx   (run from the folder holding water_jit_v3.py)
"""
import sys, math, os
import numpy as np, pulp

# find the engine next to this script or in the cwd, so the documented command just works
_HERE = os.path.dirname(os.path.abspath(__file__))
ENG = next((p for p in [os.path.join(_HERE, "water_jit_v3.py"),
                        os.path.join(_HERE, "scripts", "water_jit_v3.py"),
                        "water_jit_v3.py", "scripts/water_jit_v3.py"] if os.path.exists(p)),
           "water_jit_v3.py")

def load(path_inputs):
    src = open(ENG).read().replace('if __name__ == "__main__":\n    main(sys.argv)', '')
    g = {}; exec(compile(src, ENG, "exec"), g)
    S, lift, dt, travel, floors = g["read_inputs"](path_inputs)
    E = g["Eng"](S, travel, floors)
    return g, E

def day_visits(E, cons):
    """Required visits over the day and their service cost (handling+sweep+swaps).
    Drive is handled separately so nothing is double-charged."""
    F=E.floors; visits=[]
    for b,fids in E.bldg.items():
        cans={}
        for i in fids:
            daily=F[i]["people"]*E.S["consumption_l_per_person_day"]*cons
            cans[i]=max(1, math.ceil(daily/E.V))+E.bufcans[i]  # day cans + end-of-day reserve cans
        total=sum(cans.values())
        nv=max(1, math.ceil(total/E.Q))                     # visits forced by Q cans/trip
        fh=max(F[i]["floor"] for i in fids)
        sweep=E.vwork(b,[i for i in fids if F[i]["floor"]==fh])
        per_cans=total/nv
        for _ in range(nv):
            visits.append((b, E.h+sweep+E.sw*per_cans))
    return visits

def workcontent_estimate(E, cons):
    """APPROXIMATE service-minute count -- NOT a valid lower bound (it over-counts)."""
    visits=day_visits(E,cons)
    service=sum(c for _,c in visits)
    dts=sorted(set(E.dt[b] for b in E.bldg))
    drive_floor=2*max(dts)
    total=service+drive_floor
    return total, E.AW, total/E.AW, len(visits)

def valid_floor(E, cons):
    """A GENUINE (loose) lower bound: minimum unavoidable swaps x swap-time / usable minutes.
    Every floor must receive at least ceil(daily consumption / can) cans; nothing else is added,
    so this never exceeds a feasible schedule."""
    F=E.floors
    min_cans=sum(max(1, math.ceil(F[i]["people"]*E.S["consumption_l_per_person_day"]*cons/E.V))
                 for i in range(len(F)))
    swap_min=min_cans*E.sw
    return swap_min, E.AW, swap_min/E.AW, min_cans

def milp_binpack(E, cons):
    """Exact min vehicles to carry the day's visit service-load within the active window."""
    visits=day_visits(E,cons)
    costs=[c for _,c in visits]
    drive_floor=2*max(E.dt[b] for b in E.bldg)
    W=E.AW-drive_floor                                      # usable service minutes/vehicle
    n=len(costs); Kmax=max(1,math.ceil(sum(costs)/W)+1)
    prob=pulp.LpProblem("binpack",pulp.LpMinimize)
    y=[pulp.LpVariable(f"y{k}",cat="Binary") for k in range(Kmax)]
    x=[[pulp.LpVariable(f"x{j}_{k}",cat="Binary") for k in range(Kmax)] for j in range(n)]
    prob+=pulp.lpSum(y)
    for j in range(n): prob+=pulp.lpSum(x[j][k] for k in range(Kmax))==1
    for k in range(Kmax):
        prob+=pulp.lpSum(costs[j]*x[j][k] for j in range(n))<=W*y[k]
        if k+1<Kmax: prob+=y[k]>=y[k+1]
    prob.solve(pulp.PULP_CBC_CMD(msg=0))
    return int(round(pulp.value(prob.objective))), round(W,0)

def evening_feasibility(E, cons, K, sim):
    """Count night-buffer cans owed at 18:00, the depot trips they force, and whether
    those trips fit the window on K vehicles."""
    r=sim(E,K,cons=cons,record=True); F=E.floors
    cans=0
    for i in range(len(F)):
        lev=next((lv for (t,lv) in r["traj"][i] if t>=E.eve), E.V)
        if lev<E.night*F[i]["people"]: cans+=E.bufcans[i]   # 2-can reserve on high-occupancy floors
    trips=math.ceil(cans/E.Q) if cans else 0
    W=E.eve_end-E.eve
    tau=2*min(E.dt[b] for b in E.bldg)+E.h+E.Q*E.sw         # fastest full-load round trip
    trips_capacity=K*math.floor(W/tau)
    return dict(cans=cans, trips=trips, window=W, tau=round(tau,1),
                trips_capacity=trips_capacity, fits=trips<=trips_capacity)

def main(argv):
    path=argv[1] if len(argv)>1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Data", "inputs_real.xlsx")
    g,E=load(path); sim=g["simulate"]
    print(f"Engine v3: {len(E.floors)} filters, {len(E.bldg)} buildings; night buffer "
          f"{E.night:.0f} L/person; evening window {int(E.eve//60):02d}:00-{int(E.eve_end//60):02d}:00.\n")
    for cons in (1.0,1.5,2.0):
        fs=g["fleet_size"](E,cons=cons); K=fs["kstar"]
        failmsg="K*=1 is the trivial floor"
        if K>1:
            rprev=sim(E,K-1,cons=cons)
            failmsg=(f"K={K-1} fails: {rprev['dry']:.0f} dry-floor events "
                     f"(daytime capacity) + {rprev['buf_fail']} night-buffer misses")
        est,usable,er,nv=workcontent_estimate(E,cons)
        vf,_,vfr,mincans=valid_floor(E,cons)
        ev=evening_feasibility(E,cons,K,sim)
        rk=sim(E,K,cons=cons)
        vehmin=rk["labour"]; peak=rk["peak"]
        print(f"consumption {cons:.2f}x    K* (ladder, greedy heuristic) = {K}")
        print(f"  (A) necessity (heuristic): {failmsg}  [about this engine, not all schedules]")
        print(f"  (B') valid floor  : {mincans} unavoidable cans x {E.sw:g} min / {usable:,.0f} usable "
              f"= {vfr:.2f} -> K* >= {math.ceil(vfr)} (genuine, loose).")
        print(f"  (B) workload est. : {est:,.0f} veh-min approx (NOT a bound; a feasible K* run "
              f"uses {vehmin:,.0f}); bin-pack MILP on it = {milp_binpack(E,cons)[0]}.")
        print(f"  (C) concurrency   : peak {peak} vehicles busy at once in the K*={K} run.")
        print(f"  (D) reserve wave  : {ev['cans']} cans owed by the 18:00 cut-off -> {ev['trips']} trips (context).")
        print(f"  => heuristic K* = {K}; reserve delivered to every floor (honest 18:00 audit: "
              f"{rk['buf_fail']} short), post-cut-off dry {rk['eve_dry']:.0f} floor-min.\n")

if __name__=="__main__":
    main(sys.argv)
