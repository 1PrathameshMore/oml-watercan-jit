#!/usr/bin/env python3
import os
"""
month_report.py -- runs the (fixed, two-pass-sequenced) v3 dispatch engine continuously
for a full month (no per-day reset of accumulators), producing:
  * a per-day breakdown (Day 1 = cold start, all cans full; Days 2+ = settling toward steady state)
  * month totals: labour-minutes per vehicle, total deliveries (swap events), total cans delivered,
    in-window dry minutes, reserve failures -- all genuinely accumulated across 1440*days minutes,
    not a single day's number multiplied by days.
  * an optional "contract vehicle" mode: the LAST vehicle only dispatches from `contract_start`
    (minutes-of-day) onward, every day -- used to cost Option 2 (2 permanent + 1 peak-only
    contractor) against Option 1 (K full-time vehicles) over the whole month.

This mirrors water_jit_v3.simulate()'s dispatch logic exactly (including the Nov-2026 two-pass
EDD-select / depot_t-resequence fix), just without the daily reset -- so Day-1 of this function's
output is bit-identical to water_jit_v3.simulate(E, K, cons, days=1).
"""
import sys, math
import numpy as np
sys.path.insert(0, ".")
from water_jit_v3 import read_inputs, Eng, BIG

def simulate_month(E, K, cons=1.0, days=30, contract_start=None):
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
    inr=set()
    tot_labour=[0.0]*K; tot_deliveries=0; tot_cans=0.0; tot_dry=0.0; tot_eve_dry=0.0
    served_eve=set(); eve_need_final=set(); lvl_cut={}
    day_start=dict(labour=[0.0]*K, deliveries=0, cans=0.0, dry=0.0, eve_dry=0.0)
    day_rows=[]
    span=[[None,None] for _ in range(K)]   # [first_dispatch_t, last_return_t] within the current day

    def close_day(buf_fail):
        day_rows.append(dict(
            day=len(day_rows)+1,
            labour=sum(tot_labour)-sum(day_start["labour"]),
            labour_by_veh=[tot_labour[i]-day_start["labour"][i] for i in range(K)],
            deliveries=tot_deliveries-day_start["deliveries"],
            cans=tot_cans-day_start["cans"],
            dry=tot_dry-day_start["dry"],
            eve_dry=tot_eve_dry-day_start["eve_dry"],
            buf_fail=buf_fail,
            # per-vehicle [first dispatch, last return] minute-of-day span (None = not used that day)
            span=[list(s) for s in span]))

    for T in range(1440*days):
        t=T%1440
        if t==0:
            if T>0:
                close_day(len(eve_need_final))
            day_start=dict(labour=list(tot_labour), deliveries=tot_deliveries,
                            cans=tot_cans, dry=tot_dry, eve_dry=tot_eve_dry)
            served_eve=set(); eve_need_final=set(); lvl_cut={}
            span=[[None,None] for _ in range(K)]
        for v in veh:
            if not v["free"]:
                keep=[]
                for (ta,fid,kind,amt) in v["swaps"]:
                    if T>=ta:
                        # reserve top-up: cans are added to the water already on the floor;
                        # ordinary stock-out swap: the empty can is replaced by a full one
                        lvl[fid] = lvl[fid]+amt if kind=="add" else amt
                        inr.discard(fid)
                    else: keep.append((ta,fid,kind,amt))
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
            if E.eve<=t<E.del_end and i not in served_eve:
                r=F[i]["rate"]*cons
                proj=lvl[i]-r*max(0.0, E.del_end-t)
                if proj<need[i]-1e-6:
                    due[i]=min(due.get(i, BIG), max(0.1, E.del_end-t)); res_now.add(i)
        if due and E.del_start<=t<E.del_end:
            bld_due={}
            for fid,dl in due.items(): bld_due.setdefault(F[fid]["dorm"], []).append((dl,fid))
            for vi,v in enumerate(veh):
                if contract_start is not None and vi==K-1 and t<contract_start: continue
                if not v["free"] or not bld_due: continue
                order=sorted(bld_due, key=lambda b: min(dl for dl,_ in bld_due[b]))
                clock=0.0; last="DEPOT"; cap=E.Q; selected=[]
                def plan(i):
                    if i in res_now:                   # night-reserve top-up: whole cans added to the current level
                        proj=lvl[i]-F[i]["rate"]*cons*max(0.0, E.del_end-t)
                        c=max(1, math.ceil((need[i]-proj)/V-1e-9)); return c, ("add", c*V)
                    return 1, ("set", V)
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
                    if arr+vis<=mind+1e-6 or not selected:
                        selected.append((b,fids,cans,tgt))
                        clock=arr+vis; last=b; cap-=cans
                        for fid in fids:
                            inr.add(fid)
                            if fid in res_now: served_eve.add(fid)
                if not selected: continue
                selected.sort(key=lambda s: E.dt[s[0]])
                clock=0.0; last="DEPOT"; stops=[]
                for b,fids,cans,tgt in selected:
                    arr=clock+E.drive(last,b)
                    vis=E.h+E.vwork(b,fids)+sw*cans
                    for fid in fids:
                        v_t=T+arr+vis; stops.append((v_t,fid)+tgt[fid])
                        tot_deliveries+=1; tot_cans+=round(tgt[fid][1]/V)
                    clock=arr+vis; last=b
                until=T+clock+E.drive(last,"DEPOT")
                v["free"]=False; v["until"]=until; v["swaps"]=stops; tot_labour[vi]+=(until-T)
                if span[vi][0] is None: span[vi][0]=t
                span[vi][1]=t+clock+E.drive(last,"DEPOT")
                bld_due={b:[(dl,fid) for dl,fid in lst if fid not in inr] for b,lst in bld_due.items()}
                bld_due={b:l for b,l in bld_due.items() if l}
        for i in range(n):
            r=rate(i,t)
            if r>0:
                lvl[i]-=r
                if lvl[i]<0:
                    if E.del_start<=t<E.del_end: tot_dry+=1
                    else: tot_eve_dry+=1
                    lvl[i]=0.0
    close_day(len(eve_need_final))
    return dict(tot_labour=tot_labour, tot_labour_sum=sum(tot_labour), tot_deliveries=tot_deliveries,
                tot_cans=tot_cans, tot_dry=tot_dry, tot_eve_dry=tot_eve_dry, day_rows=day_rows)

def cheapest_feasible_contract_start(E, K, cons, days, step=15):
    """Full linear scan of every contract-vehicle start time from del_start to del_end at
    `step`-minute resolution, returning the FEASIBLE (0 dry, 0 buf_fail every day) start that
    MINIMISES option2_cost -- not the latest feasible start.

    An earlier version of this function binary-searched for the LATEST feasible start, on the
    assumption that (a) feasibility is monotonic in T_on and (b) the latest feasible start is
    also the cheapest one, since a later start books less contractor time. (a) happens to hold
    under the current inputs (verified by direct scan: infeasible only below del_start or above
    ~15:45-16:00), but (b) is FALSE: permanent-crew cost is span-based (first dispatch to last
    return), and pushing the contractor's start later can lengthen the two permanent crews' daily
    span enough to outweigh the saved contractor hours. Concretely, at base consumption, 15:45 is
    LATER and feasible but costs Rs 142,126/month, while 15:30 -- earlier, also feasible -- costs
    Rs 140,277/month, i.e. CHEAPER. The binary search above returns 15:45 and silently leaves
    Rs 1,849/month on the table; it also has no safety margin if a future input change reintroduces
    the non-monotone infeasible band this engine's greedy dispatcher can produce (see
    OML_JIT_WaterCan_Final_Report Section 9 for the mechanism). This function instead costs every
    candidate and picks the minimum, which is robust to both failure modes."""
    best = None
    for T_on in range(int(E.del_start), int(E.del_end)+1, step):
        r = simulate_month(E, K, cons=cons, days=days, contract_start=T_on)
        feas = all(d["dry"]<0.5 and d["buf_fail"]==0 for d in r["day_rows"])
        if not feas: continue
        cost2 = option2_cost(r["day_rows"], K, T_on, E)
        if best is None or cost2 < best[2]:
            best = (T_on, r, cost2)
    if best is None: return None
    T_on, r, _ = best
    return (T_on, r)

def span_hours(span_pair):
    """Hours a vehicle/crew was PRESENT that day: first dispatch to last return, including any
    idle gap in between (a permanent crew sent out at 06:20 and not released until 17:40 is paid
    for that whole window, not just the minutes it was physically driving/swapping)."""
    if span_pair[0] is None: return 0.0
    return max(0.0, span_pair[1]-span_pair[0])/60.0

def option1_cost(day_rows, K, E):
    """Option 1: K permanent ('complete') crews, every day, each paid for its full daily
    presence span (not just busy minutes)."""
    return sum(span_hours(d["span"][vi])*E.crew*E.wage for d in day_rows for vi in range(K))

def option2_cost(day_rows, K, contract_start, E):
    """Option 2: K-1 permanent crews (span-costed as above) + 1 contractor paid for the fixed
    BOOKED window [contract_start, del_end] on every day of the month -- a contract vehicle is
    charged per hour from the time it is employed, not for its busy minutes within that slot."""
    perm = sum(span_hours(d["span"][vi])*E.crew*E.wage for d in day_rows for vi in range(K-1))
    booked_hrs = (E.del_end-contract_start)/60.0
    # charged per hour from the employment start every day it is booked, busy or not
    contractor = sum(booked_hrs*E.crew*E.wage for d in day_rows)
    return perm+contractor

if __name__=="__main__":
    path=sys.argv[1] if len(sys.argv)>1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Data", "inputs_real.xlsx")
    S,lift,dt,travel,floors=read_inputs(path); E=Eng(S,travel,floors)
    DAYS=30

    print(f"=== Part 1: flat K=3 fleet, feasibility check over {DAYS} days ===")
    for cons in (1.0,1.25,1.5):
        r=simulate_month(E,3,cons=cons,days=DAYS)
        feas=all(d["dry"]<0.5 and d["buf_fail"]==0 for d in r["day_rows"])
        print(f"cons={cons:.2f}x K=3 flat, {DAYS}d: feasible={feas} "
              f"labour={r['tot_labour_sum']:.0f} deliveries={r['tot_deliveries']} cans={r['tot_cans']:.0f}")

    print(f"\n=== Part 2: Option 1 (3 permanent) vs Option 2 (2 permanent + 1 contractor), {DAYS}d ===")
    print("Full linear scan of contract start times, cheapest feasible start wins (see")
    print("cheapest_feasible_contract_start docstring -- this reproduces the Decision 7")
    print("numbers in the report).\n")
    for cons in (1.0, 1.25):
        r1 = simulate_month(E, 3, cons=cons, days=DAYS)
        cost1 = option1_cost(r1["day_rows"], 3, E)
        found = cheapest_feasible_contract_start(E, 3, cons, DAYS)
        if found is None:
            print(f"cons={cons:.2f}x: Option 1 only -- no feasible contract start found for Option 2")
            continue
        T_on, r2 = found
        cost2 = option2_cost(r2["day_rows"], 3, T_on, E)
        diff = cost1 - cost2
        print(f"cons={cons:.2f}x")
        print(f"  Option 1 (3 full-time):            {r1['tot_deliveries']} deliveries, "
              f"{r1['tot_cans']:.0f} cans, Rs {cost1:,.0f}/month")
        print(f"  Option 2 (2 full-time + contractor from {T_on//60:02d}:{T_on%60:02d}): "
              f"{r2['tot_deliveries']} deliveries, {r2['tot_cans']:.0f} cans, Rs {cost2:,.0f}/month")
        verdict = "Option 2 SAVES" if diff > 0 else "Option 2 COSTS MORE by"
        print(f"  -> {verdict} Rs {abs(diff):,.0f}/month ({diff/cost1*100:+.1f}%)\n")
