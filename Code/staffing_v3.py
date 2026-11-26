#!/usr/bin/env python3
"""
staffing_v3.py — tests the step-function staffing idea:
  one permanent vehicle + a second hired at a contract hourly rate only when needed.
Reads the per-minute concurrency profile from the v3 engine (K=2 base run), finds the
windows where the 2nd vehicle is actually busy, and prices flat-2 vs 1+contract.
Usage: python staffing_v3.py inputs_real.xlsx
"""
import sys
import os
_HERE=os.path.dirname(os.path.abspath(__file__))
ENG=next((p for p in [os.path.join(_HERE,"water_jit_v3.py"),os.path.join(_HERE,"scripts","water_jit_v3.py"),
                      "water_jit_v3.py","scripts/water_jit_v3.py"] if os.path.exists(p)),"water_jit_v3.py")
src=open(ENG).read().replace('if __name__ == "__main__":\n    main(sys.argv)','')
g={}; exec(compile(src,ENG,"exec"),g)
path=sys.argv[1] if len(sys.argv)>1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Data", "inputs_real.xlsx")
S,lift,dt,travel,floors=g["read_inputs"](path); E=g["Eng"](S,travel,floors)

def hhmm(m): m=int(m)%1440; return f"{m//60:02d}:{m%60:02d}"

def windows(prof, level):
    """contiguous [start,end) minutes where busy-count >= level."""
    out=[]; st=None
    for t,a in enumerate(prof):
        if a>=level and st is None: st=t
        if a<level and st is not None: out.append((st,t)); st=None
    if st is not None: out.append((st,len(prof)))
    return out

cons=1.0
WARM = "--warm" in sys.argv
r=g["simulate"](E,2,cons=cons,record=True,warm=WARM); prof=r["prof"]
print(f"[{'STEADY-STATE representative day (warm start)' if WARM else 'DAY-0 start (all floors full at their morning time)'}]\n")
busy1=sum(1 for a in prof if a>=1)           # minutes at least one vehicle busy
busy2=sum(1 for a in prof if a>=2)           # minutes the 2nd vehicle is also busy
w2=windows(prof,2)
# merge windows separated by a short gap (<=30 min) — a contract crew stays on-site across a lull
def merge(ws,gap=30):
    if not ws: return []
    m=[list(ws[0])]
    for s,e in ws[1:]:
        if s-m[-1][1]<=gap: m[-1][1]=e
        else: m.append([s,e])
    return [(s,e) for s,e in m]
w2m=merge(w2,30)

print(f"=== Concurrency profile, base load (K*=2), from {hhmm(0)} over the day ===")
print(f"minutes >=1 vehicle busy : {busy1:4d}  ({busy1/60:.1f} h)")
print(f"minutes >=2 vehicles busy: {busy2:4d}  ({busy2/60:.1f} h)   <- the 2nd vehicle's real workload")
first2=next((t for t,a in enumerate(prof) if a>=2),None)
last2 =next((t for t in range(len(prof)-1,-1,-1) if prof[t]>=2),None)
if first2 is not None:
    print(f"2nd vehicle first needed  : {hhmm(first2)}")
    print(f"2nd vehicle last needed   : {hhmm(last2)}")
    print(f"span across which it is on : {hhmm(first2)}-{hhmm(last2)}  ({(last2-first2)/60:.1f} h clock span)")
print(f"\nraw 2-vehicle windows (>=30-min gaps merged): "
      + ", ".join(f"{hhmm(s)}-{hhmm(e)} ({(e-s)/60:.1f}h)" for s,e in w2m))

# ---- cost models ----
WAGE=E.wage; CREW=E.crew
# permanent vehicle: paid for the operating span (first to last minute any vehicle is busy)
op_start=next((t for t,a in enumerate(prof) if a>=1),0)
op_end  =next((t for t in range(len(prof)-1,-1,-1) if prof[t]>=1),len(prof))
perm_h=(op_end-op_start)/60
# flat 2 vehicles: both paid the full operating span
flat2_cost = 2*CREW*perm_h*WAGE
# step: 1 permanent for the span + 2nd at contract.
#   (a) pay-by-busy-hour (ideal marginal)
c2_busy_h=busy2/60
#   (b) pay-by-block: contract crew engaged across merged windows, min 4h block each, 1.25x premium
PREMIUM=1.25; MIN_BLOCK=4.0
block_h=sum(max(MIN_BLOCK,(e-s)/60) for s,e in w2m)
step_a = CREW*perm_h*WAGE + CREW*c2_busy_h*WAGE*PREMIUM
step_b = CREW*perm_h*WAGE + CREW*block_h*WAGE*PREMIUM
print(f"\n=== Daily labour cost (crew {CREW}, Rs{WAGE:.0f}/person-h) ===")
print(f"permanent vehicle paid for operating span {hhmm(op_start)}-{hhmm(op_end)} = {perm_h:.1f} h")
print(f"A) flat two vehicles, both full span                         : Rs{flat2_cost:,.0f}/day")
print(f"B) step: 1 permanent + 2nd by busy-hour ({c2_busy_h:.1f}h @{PREMIUM:.2f}x)        : Rs{step_a:,.0f}/day"
      f"   (saves Rs{flat2_cost-step_a:,.0f})")
print(f"C) step: 1 permanent + 2nd by contract block ({block_h:.1f}h @{PREMIUM:.2f}x, min {MIN_BLOCK:.0f}h): Rs{step_b:,.0f}/day"
      f"   (saves Rs{flat2_cost-step_b:,.0f})")

# hour-by-hour histogram of vehicles busy
print("\n=== Vehicles busy by hour (share of each hour at 0 / 1 / 2 busy) ===")
for h in range(6,24):
    seg=prof[h*60:(h+1)*60]
    if not seg: continue
    a0=sum(1 for x in seg if x==0); a1=sum(1 for x in seg if x==1); a2=sum(1 for x in seg if x>=2)
    bar="#"*round(a2/60*20)
    print(f" {h:02d}:00  2-busy {a2:2d}m | {bar:<20s} (1-busy {a1:2d}m, idle {a0:2d}m)")
