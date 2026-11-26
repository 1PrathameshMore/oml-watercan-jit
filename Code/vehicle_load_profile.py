#!/usr/bin/env python3
import os
"""
Instrumented copy of water_jit_v3.simulate() that also records, per vehicle,
every delivery event (time, cans, litres) so we can plot cumulative load
(liters carried out from depot) per vehicle across the day, and also tests
K=2 explicitly to show what breaks.
"""
import sys, math, json
import numpy as np
sys.path.insert(0, ".")
from water_jit_v3 import read_inputs, Eng, BIG

def simulate_tracked(E, K, cons=1.0, warm=False):
    F=E.floors; n=len(F); V=E.V; sw=E.sw
    lvl=np.full(n, V)
    rate=lambda i,t: F[i]["rate"]*cons if ((t-F[i]["start"])%1440)<E.AW else 0.0
    def tdry(i,t):
        r=rate(i,t)
        if r>1e-9: return lvl[i]/r
        us=(F[i]["start"]-t)%1440; rA=F[i]["rate"]*cons; return us+(lvl[i]/rA if rA>1e-9 else BIG)
    need=[E.night*F[i]["people"] for i in range(n)]
    Wmin=90.0; rcans=[1]*n; latest=[E.del_start]*n
    for i in range(n):
        r=F[i]["rate"]*cons
        c=1
        while c<4 and (V*c-need[i])<r*Wmin: c+=1
        rcans[i]=c
        latest[i]=E.del_end-((V*c-need[i])/r if r>1e-9 else 0.0)
    veh=[dict(free=True, until=0.0, swaps=[]) for _ in range(K)]
    inr=set(); dry=0.0; eve_dry=0.0; labour=0.0; peak=0
    served_eve=set(); eve_need_final=set(); lvl_cut={}
    events=[]  # (vehicle_idx, dispatch_time, cans_this_trip, litres_this_trip, n_stops)
    for T in range(1440):
        t=T%1440
        for vi,v in enumerate(veh):
            if not v["free"]:
                keep=[]
                for (ta,fid,tgt) in v["swaps"]:
                    if T>=ta: lvl[fid]=tgt; inr.discard(fid)
                    else: keep.append((ta,fid,tgt))
                v["swaps"]=keep
                if T>=v["until"] and not v["swaps"]: v["free"]=True
        if t==int(E.del_end):
            eve_need_final={i for i in range(n) if lvl[i] < need[i]-1e-6}
            lvl_cut={i:lvl[i] for i in eve_need_final}
        due={}; res_now=set()
        for i in range(n):
            if i in inr: continue
            d=tdry(i,t)
            if d<180: due[i]=d
            if E.del_start<=t<E.del_end and i not in served_eve and t>=latest[i]-1e-6:
                r=F[i]["rate"]*cons
                proj=lvl[i]-r*max(0.0, E.del_end-t)
                if proj<need[i]-1e-6:
                    due[i]=min(due.get(i, BIG), max(0.1, E.del_end-t)); res_now.add(i)
        if due and E.del_start<=t<E.del_end:
            bld_due={}
            for fid,dl in due.items(): bld_due.setdefault(F[fid]["dorm"], []).append((dl,fid))
            for vi,v in enumerate(veh):
                if not v["free"] or not bld_due: continue
                order=sorted(bld_due, key=lambda b: min(dl for dl,_ in bld_due[b]))
                clock=0.0; last="DEPOT"; cap=E.Q; stops=[]
                def plan(i):
                    if i in res_now:
                        c=rcans[i]; return c, c*V
                    return 1, V
                trip_cans=0
                for b in order:
                    if cap<=0: break
                    fids=[]; cans=0; tgt={}
                    for fid in [fid for _,fid in sorted(bld_due[b])]:
                        c,tg=plan(fid)
                        if cans+c>cap: break
                        fids.append(fid); cans+=c; tgt[fid]=tg
                    if not fids: continue
                    arr=clock+E.drive(last,b)
                    vis=E.h+E.vwork(b,fids)+sw*cans
                    mind=min(dl for dl,fid in bld_due[b] if fid in fids)
                    if arr+vis<=mind+1e-6 or not stops:
                        for fid in fids: v_t=T+arr+vis; stops.append((v_t,fid,tgt[fid]))
                        clock=arr+vis; last=b; cap-=cans; trip_cans+=cans
                        for fid in fids:
                            inr.add(fid)
                            if fid in res_now: served_eve.add(fid)
                if not stops: continue
                until=T+clock+E.drive(last,"DEPOT")
                v["free"]=False; v["until"]=until; v["swaps"]=stops; labour+=(until-T)
                events.append((vi, T, trip_cans, trip_cans*V, len(stops)))
                bld_due={b:[(dl,fid) for dl,fid in lst if fid not in inr] for b,lst in bld_due.items()}
                bld_due={b:l for b,l in bld_due.items() if l}
        active=sum(0 if v["free"] else 1 for v in veh); peak=max(peak,active)
        for i in range(n):
            r=rate(i,t)
            if r>0:
                lvl[i]-=r
                if lvl[i]<0:
                    if E.del_start<=t<E.del_end: dry+=1
                    else: eve_dry+=1
                    lvl[i]=0.0
    buf_fail=len(eve_need_final)
    return dict(dry=dry, eve_dry=eve_dry, buf_fail=buf_fail, peak=peak, labour=labour, events=events)

def main():
    path = sys.argv[1] if len(sys.argv)>1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Data", "inputs_real.xlsx")
    S, lift, dt, travel, floors = read_inputs(path)
    E = Eng(S, travel, floors)

    out = {}
    for K in (2, 3):
        r = simulate_tracked(E, K, cons=1.0)
        out[K] = r
        print(f"K={K}: dry={r['dry']:.0f}  eve_dry={r['eve_dry']:.0f}  buf_fail={r['buf_fail']}  "
              f"peak_vehicles={r['peak']}  labour_min={r['labour']:.0f}  n_trips={len(r['events'])}")
        per_veh = {}
        for vi, T, cans, lit, stops in r["events"]:
            per_veh.setdefault(vi, []).append((T, cans, lit, stops))
        for vi in sorted(per_veh):
            evs = per_veh[vi]
            total_lit = sum(e[2] for e in evs)
            print(f"   vehicle {vi}: {len(evs)} trips, {total_lit:.0f} L total")

    # Build cumulative-load series on a 15-min grid for K=3 (the chosen fleet)
    K = 3
    r = out[K]
    grid = list(range(0, 1440, 15))
    per_veh_events = {}
    for vi, T, cans, lit, stops in r["events"]:
        per_veh_events.setdefault(vi, []).append((T, lit))
    series = {}
    for vi in range(K):
        evs = sorted(per_veh_events.get(vi, []))
        cum = []
        run = 0.0; ei = 0
        for g in grid:
            while ei < len(evs) and evs[ei][0] <= g:
                run += evs[ei][1]; ei += 1
            cum.append(run)
        series[vi] = cum

    dump = dict(grid_hours=[g/60.0 for g in grid], series={str(k): v for k, v in series.items()},
                k2=dict(dry=out[2]["dry"], eve_dry=out[2]["eve_dry"], buf_fail=out[2]["buf_fail"],
                        peak=out[2]["peak"], n_trips=len(out[2]["events"])),
                k3=dict(dry=out[3]["dry"], eve_dry=out[3]["eve_dry"], buf_fail=out[3]["buf_fail"],
                        peak=out[3]["peak"], n_trips=len(out[3]["events"])))
    with open("vehicle_load_profile.json", "w") as f:
        json.dump(dump, f)
    print("\nWrote vehicle_load_profile.json")

if __name__ == "__main__":
    main()
