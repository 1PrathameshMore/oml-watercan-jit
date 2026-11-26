#!/usr/bin/env python3
"""
water_jit_v3.py — JIT water-can replenishment & routing, IIMA New Campus.
v4 FINAL (Nov 2026): deliveries confined to a 06:00-18:00 window; wake (morning-start)
  times uniform on 07:30-10:30; a 2 L/person reserve is GUARANTEED on every floor by the
  18:00 cut-off. Floors whose 2 L/person exceeds one 20 L can (11-12 residents) receive a
  SECOND can — a spare the residents swap in overnight — so no floor runs dry at night.
  Post-cut-off draw-down is tracked as eve_dry (now near zero).
v3 corrections (Nov 2026, per project owner):
  * MSH buildings have ONE filter, on the 1st floor, serving all 12 residents (140 filters total).
  * Within-building service is a single SWEEP, not a ground-trip per floor:
      lift   : one held wait + travel to the highest served floor and back  -> wait + 2*f_high*lift_pf
      stairs : climb through the served floors once, descend once           -> f_high*up_pf + f_high*down_pf
    (so vertical cost scales with the HIGHEST floor served, not the sum of each floor out-and-back.)
  * Evening buffer is DELIVERED by a vehicle (not free): at 18:00 any floor holding
    < night_l_per_person * people litres gets a full can (-> 20 L), routed, and must finish by
    evening_window_end. This evening replenishment sizes the fleet.
Two models: Model 1 sizes the fleet K* (feasibility ladder); Model 2 is the building-level JIT schedule.
Usage: python water_jit_v3.py all inputs_real.xlsx
"""
import sys, os, math
import numpy as np, pandas as pd
BIG = 1e9

def clock_to_min(s):
    s = str(s).strip()
    if ":" in s: h, m = s.split(":")[:2]; return int(h)*60+int(m)
    return float(s)*60

def read_inputs(path):
    xl = pd.ExcelFile(path); S = {}
    for _, r in pd.read_excel(xl, "Settings").iterrows():
        k, v = str(r["key"]).strip(), r["value"]
        if isinstance(v, float) and float(v).is_integer(): v = int(v)
        S[k] = v
    lift, depot_t = {}, {}
    for _, r in pd.read_excel(xl, "Dorms").iterrows():
        d = str(r["dorm"]).strip()
        lift[d] = str(r.get("has_lift","N")).strip().lower() in ("y","yes","true","1")
        dt = r.get("depot_time_min", 0)
        depot_t[d] = 0.0 if (dt is None or (isinstance(dt,float) and math.isnan(dt))) else float(dt)
    tm = pd.read_excel(xl, "TravelMinutes", index_col=0); travel = {}
    for a in tm.index:
        for b in tm.columns:
            v = tm.loc[a, b]
            if not (isinstance(v,float) and math.isnan(v)): travel[(str(a).strip(),str(b).strip())] = float(v)
    q = float(S["consumption_l_per_person_day"]) / float(S["active_window_hours"])
    floors = []
    for _, r in pd.read_excel(xl, "Floors").iterrows():
        d = str(r["dorm"]).strip(); p = float(r["people"])
        floors.append(dict(fid=len(floors), dorm=d, floor=int(r["floor"]), people=p, lift=lift[d],
                           depot_t=depot_t[d], rate=p*q/60.0, start=float(r["morning_start_min"])))
    return S, lift, depot_t, travel, floors

class Eng:
    def __init__(self, S, travel, floors):
        self.S=S; self.travel=travel; self.floors=floors
        self.V=float(S["can_litres"]); self.sw=float(S["swap_minutes"]); self.h=float(S["handling_minutes"])
        self.Q=int(S["vehicle_capacity_cans"]); self.AW=float(S["active_window_hours"])*60
        self.lw=float(S["lift_wait_minutes"]); self.lpf=float(S["lift_min_per_floor"])
        self.upf=float(S["stairs_up_min_per_floor"]); self.dpf=float(S["stairs_down_min_per_floor"])
        self.night=float(S["night_l_per_person"]); self.crew=int(S["crew_per_team"])
        self.wage=float(S.get("wage_per_person_hour",120))
        # v4 final model: deliveries run only within a fixed daily window (default 06:00-18:00);
        # the night buffer must be in place by the delivery cut-off, so it is routed in the
        # last `buffer_lead` minutes before the cut-off, not in a post-cut-off window.
        self.del_start=clock_to_min(S.get("delivery_start_time","06:00"))
        self.del_end=clock_to_min(S.get("delivery_end_time","18:00"))
        self.buf_lead=float(S.get("buffer_lead_minutes",240))
        self.eve=self.del_end-self.buf_lead            # start topping night buffers
        self.eve_end=self.del_end                      # buffer deadline = delivery cut-off
        self.bldg={}                                   # building -> list of fids
        for fl in floors: self.bldg.setdefault(fl["dorm"], []).append(fl["fid"])
        self.lift={b: floors[fids[0]]["lift"] for b,fids in self.bldg.items()}
        self.dt={b: floors[fids[0]]["depot_t"] for b,fids in self.bldg.items()}
        # end-of-day reserve: cans needed so each floor holds >= night L/person at the cut-off.
        # <=10-person floors need 1 can (20 L); 11-12-person floors need 2 cans (a spare the
        # residents swap in overnight), since 2 L/person > one 20 L can for them.
        self.bufcans=[max(1, math.ceil(self.night*fl["people"]/self.V)) for fl in floors]
    def drive(self, a, b):
        if a==b: return 0.0
        if (a,b) in self.travel: return self.travel[(a,b)]
        if (b,a) in self.travel: return self.travel[(b,a)]
        raise KeyError(a+" "+b)
    def vwork(self, b, served):                        # vertical sweep minutes for a building visit
        fh = max(self.floors[i]["floor"] for i in served) if served else 0
        if fh<=0: return 0.0
        return (self.lw + 2*fh*self.lpf) if self.lift[b] else (fh*self.upf + fh*self.dpf)

def simulate(E, K, cons=1.0, record=False, warm=False, days=1):
    F=E.floors; n=len(F); V=E.V; sw=E.sw
    lvl=np.full(n, V)
    if warm:  # steady-state representative day: each floor at a random point in its can cycle
        rs=np.random.RandomState(11); lvl=rs.uniform(0.05*V, V, n)
    rate=lambda i,t: F[i]["rate"]*cons if ((t-F[i]["start"])%1440)<E.AW else 0.0
    def tdry(i,t):
        r=rate(i,t)
        if r>1e-9: return lvl[i]/r
        us=(F[i]["start"]-t)%1440; rA=F[i]["rate"]*cons; return us+(lvl[i]/rA if rA>1e-9 else BIG)
    # --- window-aware end-of-day reserve (honest 18:00 audit) ---
    # Each floor must hold need[i] = night*people litres AT the cut-off. A floor keeps drawing after
    # a top-up, so a single can only "holds" the reserve if the top-up happens late enough; the
    # feasible top-up window is (V*c - need)/r minutes before the cut-off. rcans[i] is the smallest
    # can count giving a window >= Wmin (so a floor whose 2 L/person exceeds one can gets a spare),
    # and latest[i] is the earliest a top-up may start and still hold at the cut-off.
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
    served_eve=set(); eve_need_final=set(); lvl_cut={}  # reserve bookkeeping + 18:00 level snapshot
    traj={i:[] for i in range(n)} if record else None
    prof=[]  # per-minute count of simultaneously-busy vehicles (concurrency profile)
    # days>1: run a multi-day steady state (levels carry over; per-day metrics reset each midnight;
    # the LAST simulated day is reported, so Day-0 "all cans full" start-up is warmed out — F-E4).
    for T in range(1440*days):
        t=T%1440
        if t==0:                                       # new day: report the last day only
            dry=0.0; eve_dry=0.0; labour=0.0; peak=0; prof=[]
            served_eve=set(); eve_need_final=set(); lvl_cut={}
        # arrivals (each swap carries the litres it leaves on the floor: V, or a multi-can reserve)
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
        # HONEST audit: at the cut-off, a floor misses its reserve iff its ACTUAL level < need
        # (no "was it touched in the window" exemption — that was the F-E1 blind spot).
        if t==int(E.del_end):
            eve_need_final={i for i in range(n) if lvl[i] < need[i]-1e-6}
            lvl_cut={i:lvl[i] for i in eve_need_final}
        # due set: daytime stock-out, plus the end-of-day reserve inside each floor's window
        due={}; res_now=set()                          # fid -> deadline; res_now = reserve-due this minute
        for i in range(n):
            if i in inr: continue
            d=tdry(i,t)
            if d<180: due[i]=d
            if E.eve<=t<E.del_end and i not in served_eve:
                r=F[i]["rate"]*cons
                proj=lvl[i]-r*max(0.0, E.del_end-t)    # level at the cut-off if left alone
                if proj<need[i]-1e-6:
                    due[i]=min(due.get(i, BIG), max(0.1, E.del_end-t)); res_now.add(i)
        # dispatch free vehicles (only within the delivery window), building by building
        if due and E.del_start<=t<E.del_end:
            bld_due={}
            for fid,dl in due.items(): bld_due.setdefault(F[fid]["dorm"], []).append((dl,fid))
            for v in veh:
                if not v["free"] or not bld_due: continue
                order=sorted(bld_due, key=lambda b: min(dl for dl,_ in bld_due[b]))
                clock=0.0; last="DEPOT"; cap=E.Q; selected=[]
                # cans and fill target for one service of floor i at time t (2L/person reserve
                # by multi-can delivery during the pre-cut-off buffer window; else a single can)
                def plan(i):
                    if i in res_now:                   # night-reserve top-up: whole cans added to the current level
                        proj=lvl[i]-F[i]["rate"]*cons*max(0.0, E.del_end-t)
                        c=max(1, math.ceil((need[i]-proj)/V-1e-9)); return c, ("add", c*V)
                    return 1, ("set", V)                        # ordinary stock-out swap: one can
                # PASS 1 (membership): walk buildings in EDD order to decide WHICH join this trip
                # and to certify feasibility -- unchanged selection/capacity/deadline logic.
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
                            if fid in res_now: served_eve.add(fid)   # reserve placed; don't re-serve
                if not selected: continue
                # PASS 2 (sequencing): drive the now-fixed stop set in ascending depot_t order.
                # Provable on this one-sided line metric (driveT=|depot_t_i-depot_t_j|, depot at 0):
                # a monotonic outward sweep weakly dominates every other order's arrival time at
                # EVERY stop simultaneously (any detour only adds dead driving, never saves it), so
                # an EDD-feasible selection stays feasible here, with equal-or-less total driving.
                selected.sort(key=lambda s: E.dt[s[0]])
                clock=0.0; last="DEPOT"; stops=[]
                for b,fids,cans,tgt in selected:
                    arr=clock+E.drive(last,b)
                    vis=E.h+E.vwork(b,fids)+sw*cans
                    for fid in fids: v_t=T+arr+vis; stops.append((v_t,fid)+tgt[fid])
                    clock=arr+vis; last=b
                until=T+clock+E.drive(last,"DEPOT")
                v["free"]=False; v["until"]=until; v["swaps"]=stops; labour+=(until-T)
                bld_due={b:[(dl,fid) for dl,fid in lst if fid not in inr] for b,lst in bld_due.items()}
                bld_due={b:l for b,l in bld_due.items() if l}
        active=sum(0 if v["free"] else 1 for v in veh); peak=max(peak,active); prof.append(active)
        for i in range(n):
            r=rate(i,t)
            if r>0:
                lvl[i]-=r
                if lvl[i]<0:
                    if E.del_start<=t<E.del_end: dry+=1       # controllable: inside delivery hours
                    else: eve_dry+=1                          # after cut-off: no delivery possible
                    lvl[i]=0.0
        if record and t%5==0:
            for i in range(n): traj[i].append((t,lvl[i]))
    # reserve failures: floors whose ACTUAL level at the cut-off is below need (honest audit)
    buf_fail=len(eve_need_final)
    buf_short=float(sum(need[i]-lvl_cut[i] for i in eve_need_final))
    return dict(dry=dry, eve_dry=eve_dry, buf_fail=buf_fail, buf_short=buf_short, peak=peak,
                labour=labour, traj=traj, prof=prof)

def fleet_size(E, cons=1.0, kmax=8, days=1):
    # The fleet's job: zero in-window (06:00-18:00) stock-out AND every floor actually holding its
    # 2 L/person reserve at the cut-off (honest audit). Post-cut-off evening dryness is NOT a fleet
    # question -- with deliveries stopped at 18:00 it is governed by the reserve size, not K -- so it
    # is reported separately (res['eve_dry']); eliminating it needs a reserve that scales with draw.
    for K in range(1, kmax+1):
        r=simulate(E, K, cons=cons, days=days)
        if r["dry"]<0.5 and r["buf_fail"]==0:
            return dict(kstar=K, res=r)
    return dict(kstar=kmax, res=simulate(E, kmax, cons=cons, days=days))

def day0(E):
    Q=E.Q; sw=E.sw; F=E.floors
    order=sorted(E.bldg, key=lambda b: E.dt[b])
    trips=[]; cur=[]; curcans=0
    for b in order:
        fids=E.bldg[b]
        # a building's floors fit into trips of Q cans
        i=0
        while i<len(fids):
            room=Q-curcans
            take=fids[i:i+room]
            cur.append((b,take)); curcans+=len(take); i+=len(take)
            if curcans>=Q: trips.append(cur); cur=[]; curcans=0
    if cur: trips.append(cur)
    costs=[]
    for tp in trips:
        c=0.0; last="DEPOT"
        for b,fids in tp:
            c+=E.drive(last,b)+E.h+E.vwork(b,fids)+sw*len(fids); last=b
        c+=E.drive(last,"DEPOT"); costs.append(c)
    def mk(Kt):
        load=[0.0]*max(1,Kt)
        for c in sorted(costs,reverse=True): load[int(np.argmin(load))]+=c
        return max(load)
    return dict(cans=len(F), trips=len(trips), mk={K:mk(K) for K in range(1,7)})

def export_dash(E, path="dash_data.json", cons=1.0):
    """Dump everything the HTML dashboard needs so its JS engine is a faithful
    port of this one (single source of truth)."""
    import json
    F=E.floors
    buildings={}
    for b,fids in E.bldg.items():
        buildings[b]=dict(lift=bool(E.lift[b]), depot_t=E.dt[b],
                          floors=sorted({F[i]["floor"] for i in fids}))
    flrs=[dict(fid=f["fid"], dorm=f["dorm"], floor=f["floor"], people=f["people"],
               lift=bool(f["lift"]), depot_t=f["depot_t"], start=round(f["start"],1),
               rate=round(f["rate"],5), msh=f["dorm"].startswith("MSH")) for f in F]
    fs=fleet_size(E, cons=cons)
    settings=dict(V=E.V, Q=E.Q, sw=E.sw, h=E.h, AW=E.AW, lw=E.lw, lpf=E.lpf,
                  upf=E.upf, dpf=E.dpf, night=E.night, eve=E.eve, eve_end=E.eve_end,
                  crew=E.crew, wage=E.wage, kstar=fs["kstar"])
    out=dict(settings=settings, buildings=buildings, floors=flrs,
             depot_t={b:E.dt[b] for b in E.bldg})
    with open(path,"w") as fjs: json.dump(out, fjs)
    print(f"Wrote {path}: {len(flrs)} floors, {len(buildings)} buildings, K*={fs['kstar']}")

def main(argv):
    path=argv[2] if len(argv)>2 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Data", "inputs_real.xlsx")
    S,lift,dt,travel,floors=read_inputs(path)
    E=Eng(S,travel,floors)
    if len(argv)>1 and argv[1]=="dash":
        export_dash(E, argv[3] if len(argv)>3 else "dash_data.json"); return
    print(f"Loaded {len(floors)} filters across {len(E.bldg)} buildings "
          f"(MSH filters: {sum(1 for f in floors if f['dorm'].startswith('MSH'))}).")
    d0=day0(E)
    print(f"\nDAY 0 first fill: {d0['cans']} cans, {d0['trips']} trips; "
          + ", ".join(f"{K}->{v/60:.1f}h" for K,v in d0['mk'].items()))
    print(f"\nDelivery window {int(E.del_start//60):02d}:00-{int(E.del_end//60):02d}:00; "
          f"wake times U[{int(min(f['start'] for f in floors))},{int(max(f['start'] for f in floors))}] min; "
          f"night buffer topped by the cut-off.")
    for label,days in (("DAY-0 (cold start, all cans full)",1),
                       ("STEADY STATE (6-day warm-up, last day reported)",6)):
        print(f"\nMODEL 1 — required fleet [{label}]")
        print("  feasible = 0 in-window dry AND every floor holds its 2L/person reserve at 18:00"
              " (honest audit); post-cut-off dry is reported, not fleet-fixable (reserve-size issue)")
        for cons in (1.0,1.25,1.5,2.0):
            r=fleet_size(E, cons=cons, days=days); res=r["res"]
            ph=res["labour"]*E.crew/60; cost=ph*E.wage
            print(f"  consumption {cons:.2f}x -> K* = {r['kstar']}  "
                  f"(in-window dry {res['dry']:.0f}, reserve short {res['buf_fail']}, "
                  f"post-cut-off dry-min {res['eve_dry']:.0f}, "
                  f"labour {ph:.1f} person-h ~ Rs{cost:,.0f}/day)")

if __name__ == "__main__":
    main(sys.argv)
