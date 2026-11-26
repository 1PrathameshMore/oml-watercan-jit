# NOTE: this script regenerates 4 of the report's figures (2.1, 6.1, 8.2, 9.2) from three
# intermediate files produced during report preparation in another working directory:
#   /root/work/out/index.html, /root/work/prof.json, /root/work/d0curves.json
# None of those three files are included in this delivery, so running this script as-is
# will fail with FileNotFoundError/PermissionError. The figures themselves are already
# embedded in OML_JIT_WaterCan_Final_Report.docx — this script is kept for transparency on
# how they were produced, not as a "re-run this to refresh" step (same situation as
# build_dash.py). To make it re-runnable, point the three open() calls below at real paths
# and regenerate prof.json/d0curves.json from the engine's own per-floor/per-day output.

import json, re, numpy as np, matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9})
NAVY='#1f3b5a'; BLUE='#5b8db8'; LBLUE='#9bb8d3'; RED='#c0392b'; GREEN='#1f6b45'; GREY='#777777'
def clean(ax):
    for s in ('top','right'): ax.spines[s].set_visible(False)
s=open('/root/work/out/index.html').read()
m=re.search(r'const DATA\s*=\s*',s); e=s.find('\n',m.end()); DATA=json.loads(s[m.end():e].rstrip().rstrip(';'))
D=DATA['dorms']; dep=DATA['depot']

# ---- Figure 2.1 campus map
fig,ax=plt.subplots(figsize=(6.2,7.0),dpi=200)
dts=[d['depot_t'] for d in D]; norm=plt.Normalize(min(dts),max(dts)); cmap=plt.cm.Blues
for d in D:
    n=len(d['floors']); msh=d['name'].startswith('MSH')
    ax.scatter(d['x'],-d['y'],s=40+28*n,marker='o' if msh else 's',c=[cmap(0.25+0.75*norm(d['depot_t']))],
               edgecolors=NAVY if d['lift'] else GREY,linewidths=1.6 if d['lift'] else 0.7,zorder=3)
    lab=d['name'].replace('DORM-','D').replace('MSH ','M')
    ax.text(d['x']+14,-d['y']+8,lab,fontsize=6.3,color='#222',zorder=4)
ax.scatter(dep['x'],-dep['y'],s=220,marker='*',c=RED,zorder=5); ax.text(dep['x']+16,-dep['y']-4,'Depot',fontsize=8,color=RED,fontweight='bold')
sm=plt.cm.ScalarMappable(cmap=cmap,norm=norm); cb=plt.colorbar(sm,ax=ax,fraction=0.035,pad=0.02); cb.set_label('Drive time from depot (min)',fontsize=8)
leg=[Line2D([],[],marker='s',ls='',mfc=LBLUE,mec=GREY,ms=8,label='Dormitory (one filter per floor)'),
     Line2D([],[],marker='o',ls='',mfc=LBLUE,mec=GREY,ms=7,label='MSH block (one filter, first floor)'),
     Line2D([],[],marker='s',ls='',mfc='white',mec=NAVY,mew=1.6,ms=8,label='Dark outline: building has a lift'),
     Line2D([],[],marker='o',ls='',mfc=LBLUE,mec=GREY,ms=11,label='Marker size: number of filters')]
ax.legend(handles=leg,fontsize=7,loc='upper center',bbox_to_anchor=(0.55,-0.01),ncol=2,frameon=False)
ax.set_xticks([]); ax.set_yticks([]); ax.set_aspect('equal')
for sp in ax.spines.values(): sp.set_color('#cccccc')
plt.tight_layout(); plt.savefig('/root/work/rep/fig/fig_campus_map.png'); plt.close()

# ---- Figure 6.1 vehicles busy through the day
P=json.load(open('/root/work/prof.json'))
fig,ax=plt.subplots(figsize=(7.5,2.9),dpi=200)
for K,col,lab in (('3',NAVY,'Three vehicles: no stock-out, every reserve met'),('2',RED,f"Two vehicles: {P['b2']} filters short of the 18:00 reserve")):
    p=np.array(P[K],float); w=15; sm=np.convolve(p,np.ones(w)/w,mode='same')
    ax.plot(np.arange(len(p))/60,sm,color=col,lw=1.3,label=lab)
ax.axvspan(14,18,color='#f3e6cf',zorder=0); ax.text(14.1,3.15,'reserve top-up period',fontsize=7,color='#8a5a12')
ax.axvspan(0,6,color='#eeeeee',zorder=0); ax.axvspan(18,24,color='#eeeeee',zorder=0)
ax.text(1,3.15,'no deliveries',fontsize=7,color='#555'); ax.text(19,3.15,'no deliveries',fontsize=7,color='#555')
ax.set_xlim(0,24); ax.set_ylim(0,3.5); ax.set_xticks(range(0,25,2)); ax.set_xticklabels([f'{h:02d}:00' for h in range(0,25,2)],fontsize=7)
ax.set_ylabel('Vehicles on the road\n(15-min average)'); ax.legend(fontsize=7,frameon=False,loc='upper left',bbox_to_anchor=(0.0,0.88))
clean(ax); plt.tight_layout(); plt.savefig('/root/work/rep/fig/fig_fleet_profile.png'); plt.close()

# ---- Figure 8.2 Day 0 progression
C=json.load(open('/root/work/d0curves.json'))
fig,(a1,a2)=plt.subplots(1,2,figsize=(7.5,2.9),dpi=200,gridspec_kw={'width_ratios':[1,1.35]})
L=C['1']['loads']; idx=np.arange(1,len(L)+1)
a1.bar(idx,L,color=[NAVY if x==15 else BLUE for x in L]); a1.axhline(15,color=RED,ls='--',lw=0.9); a1.text(0.6,15.4,'capacity 15',fontsize=7,color=RED)
for i,x in zip(idx,L): a1.text(i,x-1.6,str(x),ha='center',fontsize=7,color='white')
a1.set_xticks(idx); a1.set_xlabel('Trip (longest first)'); a1.set_ylabel('Cans on the trip'); a1.set_ylim(0,17.5); a1.set_title('(a) Load per Clarke-Wright trip',fontsize=8.5); clean(a1)
for K,col in (('1',NAVY),('2',BLUE),('3',LBLUE)):
    ev=sorted(C[K]['ev']); t=[0]+[x[0]/60 for x in ev]; c=np.cumsum([0]+[x[1] for x in ev])
    mk=C[K]['mk']; a2.step(t,c,where='post',color=col,lw=1.5,label=f"{K} vehicle{'s' if K!='1' else ''}: done in {int(mk//60)} h {int(round(mk%60)):02d} min")
a2.set_xlabel('Hours from start'); a2.set_ylabel('Filters holding 20 L'); a2.set_ylim(0,150); a2.set_xlim(0,8)
a2.legend(fontsize=7,frameon=False,loc='lower right'); a2.set_title('(b) Filters filled over time',fontsize=8.5); clean(a2)
plt.tight_layout(); plt.savefig('/root/work/rep/fig/fig_day0_progress.png'); plt.close()

# ---- Figure 9.2 monthly cost comparison
fig,ax=plt.subplots(figsize=(7.0,2.8),dpi=200)
grp=['Base consumption\n(3.5 L/person/day)','1.25x consumption\n(4.375 L/person/day)']; o1=[170285,223070]; o2=[140277,175718]
x=np.arange(2); w=0.34
b1=ax.bar(x-w/2,[v/1000 for v in o1],w,color=LBLUE,label='Option 1: three permanent vehicles')
b2=ax.bar(x+w/2,[v/1000 for v in o2],w,color=NAVY,label='Option 2: two permanent + contract vehicle from 15:30')
for bars,vals in ((b1,o1),(b2,o2)):
    for b,v in zip(bars,vals): ax.text(b.get_x()+b.get_width()/2,v/1000+3,f'Rs {v:,}',ha='center',fontsize=7)
for i in range(2): ax.text(x[i]+w/2,o2[i]/2000,f'-{100*(o1[i]-o2[i])/o1[i]:.1f}%',ha='center',color='white',fontsize=8,fontweight='bold')
ax.set_xticks(x); ax.set_xticklabels(grp,fontsize=8); ax.set_ylabel('Monthly crew cost (Rs thousand)'); ax.set_ylim(0,260)
ax.legend(fontsize=7,frameon=False,loc='upper left'); clean(ax)
plt.tight_layout(); plt.savefig('/root/work/rep/fig/fig_cost_compare.png'); plt.close()
print('done')
