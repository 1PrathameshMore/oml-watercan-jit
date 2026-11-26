#!/usr/bin/env python3
import os
"""
Tests a step-function fleet: 2 permanent vehicles all day + a 3rd vehicle
hired only for a contiguous contract window [T_on, T_off=delivery cutoff].
Sweeps T_on to find the latest (cheapest) start time that still clears the
day with 0 in-window stockouts and 0 reserve failures -- same feasibility
bar as the full 3-vehicle fleet.
"""
import sys, math, json
import numpy as np
sys.path.insert(0, ".")
from water_jit_v3 import read_inputs, Eng, BIG

def simulate_contract(E, T_on, cons=1.0, days=1, warm=False):
    """3 vehicles; vehicle idx 2 only becomes available for dispatch at T_on
    (every day, if days>1), and must be back at depot (or simply done) by
    end of day -- we don't force an early recall, it just stops being
    *needed* once nothing is due."""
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
    K=3
    veh=[dict(free=True, until=0.0, swaps=[], contract=False) for _ in range(K)]
    veh[2]["contract"]=True
    inr=set(); dry=0.0; eve_dry=0.0; labour=0.0; labour_by_veh=[0.0]*K; peak=0
    served_eve=set(); eve_need_final=set(); lvl_cut={}
    v2_busy_minutes=0.0
    for T in range(1440*days):
        t=T%1440
        if t==0:
            dry=0.0; eve_dry=0.0; labour=0.0; labour_by_veh=[0.0]*K; peak=0
            served_eve=set(); eve_need_final={}; lvl_cut={}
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
                if v["contract"] and t < T_on:
                    continue  # not on contract yet
                if not v["free"] or not bld_due: continue
                order=sorted(bld_due, key=lambda b: min(dl for dl,_ in bld_due[b]))
                clock=0.0; last="DEPOT"; cap=E.Q; stops=[]
                def plan(i):
                    if i in res_now:
                        c=rcans[i]; return c, c*V
                    return 1, V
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
                        clock=arr+vis; last=b; cap-=cans
                        for fid in fids:
                            inr.add(fid)
                            if fid in res_now: served_eve.add(fid)
                if not stops: continue
                until=T+clock+E.drive(last,"DEPOT")
                v["free"]=False; v["until"]=until; v["swaps"]=stops
                labour+=(until-T); labour_by_veh[vi]+=(until-T)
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
    return dict(dry=dry, eve_dry=eve_dry, buf_fail=buf_fail, peak=peak,
                labour=labour, labour_by_veh=labour_by_veh)

def mins_to_hhmm(m):
    m=int(round(m)); return f"{m//60:02d}:{m%60:02d}"

def main():
    path = sys.argv[1] if len(sys.argv)>1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Data", "inputs_real.xlsx")
    S, lift, dt, travel, floors = read_inputs(path)
    E = Eng(S, travel, floors)

    for label, days in (("DAY-0", 1), ("STEADY STATE (6-day warm-up)", 6)):
        print(f"\n=== {label} ===")
        for cons in (1.0, 1.25):
            # sweep T_on from delivery start to delivery end in 15-min steps,
            # find the LATEST T_on (= fewest contract minutes) that is feasible
            best = None
            for T_on in range(int(E.del_start), int(E.del_end)+1, 15):
                r = simulate_contract(E, T_on, cons=cons, days=days)
                feasible = (r["dry"] < 0.5 and r["buf_fail"] == 0)
                if feasible:
                    best = (T_on, r)
            # also show the all-day-contract (T_on = del_start) baseline for reference
            r_full = simulate_contract(E, int(E.del_start), cons=cons, days=days)
            print(f"\n cons={cons:.2f}x  (vehicle-3 all day from {mins_to_hhmm(E.del_start)}: "
                  f"dry={r_full['dry']:.0f} buf_fail={r_full['buf_fail']} "
                  f"eve_dry={r_full['eve_dry']:.0f})")
            if best:
                T_on, r = best
                v3_minutes = r["labour_by_veh"][2]
                contract_span = E.del_end - T_on
                print(f"  latest feasible contract start: {mins_to_hhmm(T_on)}  "
                      f"(contract window {mins_to_hhmm(T_on)}-{mins_to_hhmm(E.del_end)} "
                      f"= {contract_span/60:.2f}h on the clock)")
                print(f"  vehicle-3 actually busy: {v3_minutes/60:.2f}h  "
                      f"(dry={r['dry']:.0f}, buf_fail={r['buf_fail']}, eve_dry={r['eve_dry']:.0f})")
                print(f"  vehicle 1+2 labour: {(r['labour']-v3_minutes)/60:.2f}h; "
                      f"total fleet labour: {r['labour']/60:.2f}h "
                      f"(vs full 3-vehicle-all-day labour from earlier run)")
            else:
                print("  NOT FEASIBLE at any contract start within the delivery window -- "
                      "2 permanent + 1 contract vehicle cannot clear this cons level.")

if __name__ == "__main__":
    main()
