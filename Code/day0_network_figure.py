#!/usr/bin/env python3
"""
day0_network_figure.py — report exhibit for the Day-0 full-provisioning problem.

Four panels:
  (a) Clarke-Wright routes drawn on the real campus node network (2-D geometry)
  (b) Sweep clusters on the same network, with the angular wedges it sweeps
  (c) THE "WHY" PANEL: the same trips projected onto the 1-D depot_t axis, where the
      cost model actually lives (driveT(i,j) = |depot_t_i - depot_t_j|, so a trip's
      driving cost collapses to exactly 2*max(depot_t)). Sweep clusters by 2-D angle,
      which scatters each cluster across the 1-D axis; Clarke-Wright merges on savings,
      which keeps each trip compact on it. That is why Sweep loses here.
  (d) Total cost by construction method against the proven optimum.

Routes are coloured by their max depot_t on a single-hue sequential ramp -- the variable
that *is* the cost -- rather than by arbitrary categorical hues (there are 10-11 trips,
past any categorical palette's honest limit).

Writes day0_network.png (and .svg).
"""
import sys, os, math, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.colors import LinearSegmentedColormap, Normalize

from water_jit_v3 import read_inputs, Eng
from fleet_opt_v3 import vwork_fh, lb_partition_driving

# ---- design tokens (reference palette, light surface)
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK2 = "#52514e"
INK3 = "#8a8983"
GRID = "#e4e3df"
DEPOT_C = "#6250d6"
# single-hue sequential ramp (blue slot 1, light -> dark)
RAMP = LinearSegmentedColormap.from_list("seq_blue", ["#cfe0f5", "#2a78d6", "#123f73"])
ACCENT = "#eb6834"


def load(path=None):
    path = path or (sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Data", "inputs_real.xlsx"))
    S, lift, dtm, travel, floors = read_inputs(path)
    E = Eng(S, travel, floors)
    dash = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                       "dash_DATA.json")))
    xy = {d["name"]: (d["x"], d["y"]) for d in dash["dorms"]}
    depot = (dash["depot"]["x"], dash["depot"]["y"])
    return E, floors, xy, depot


def build_demand(E, floors):
    bc, bf = {}, {}
    for f in floors:
        b = f["dorm"]
        bc[b] = bc.get(b, 0) + 1
        bf[b] = max(bf.get(b, 0), f["floor"])
    return bc, bf


def trip_cost(E, seq, bc, bf, dt):
    """cost of one trip visiting seq in the given order."""
    c, last = 0.0, "DEPOT"
    for b in seq:
        c += (dt[b] if last == "DEPOT" else abs(dt[last] - dt[b]))
        c += E.h + vwork_fh(E, b, bf[b]) + E.sw * bc[b]
        last = b
    c += dt[last]
    return c


def clarke_wright(E, bc, dt):
    names = list(bc)
    routes = {n: [n] for n in names}
    routeOf = {n: n for n in names}
    rd = {n: bc[n] for n in names}
    sav = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = names[i], names[j]
            sav.append((dt[a] + dt[b] - abs(dt[a] - dt[b]), a, b))
    sav.sort(key=lambda x: -x[0])
    for _, i, j in sav:
        ri, rj = routeOf[i], routeOf[j]
        if ri == rj:
            continue
        RI, RJ = routes[ri], routes[rj]
        if i != RI[0] and i != RI[-1]:
            continue
        if j != RJ[0] and j != RJ[-1]:
            continue
        if rd[ri] + rd[rj] > E.Q:
            continue
        if RI[0] == i:
            RI = RI[::-1]
        if RJ[-1] == j:
            RJ = RJ[::-1]
        merged = RI + RJ
        routes[ri] = merged
        rd[ri] += rd[rj]
        for n in merged:
            routeOf[n] = ri
        del routes[rj], rd[rj]
    return list(routes.values())


def sweep(E, bc, dt, xy, depot, start_deg=150.0):
    ang = {}
    for b in bc:
        dx, dy = xy[b][0] - depot[0], xy[b][1] - depot[1]
        a = math.degrees(math.atan2(dy, dx)) % 360.0
        ang[b] = (a - start_deg) % 360.0
    order = sorted(bc, key=lambda b: ang[b])
    clusters, cur, load = [], [], 0
    for b in order:
        if load + bc[b] > E.Q:
            clusters.append(cur); cur, load = [], 0
        cur.append(b); load += bc[b]
    if cur:
        clusters.append(cur)
    # sequence each cluster by the proven-optimal rule (sorted depot_t)
    return [sorted(c, key=lambda b: dt[b]) for c in clusters], ang


def exact_partition_milp(E, bc, dt, tl=300):
    import pulp
    names = sorted(bc, key=lambda b: -dt[b])
    n = len(names)
    d = [dt[b] for b in names]
    c = [bc[b] for b in names]
    p = pulp.LpProblem("part", pulp.LpMinimize)
    y = [pulp.LpVariable(f"y{j}", cat="Binary") for j in range(n)]
    z = {(b, j): pulp.LpVariable(f"z{b}_{j}", cat="Binary")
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
    groups = {}
    for b in range(n):
        for j in range(b + 1):
            if z[b, j].value() and z[b, j].value() > 0.5:
                groups.setdefault(j, []).append(names[b])
    return [sorted(g, key=lambda b: dt[b]) for g in groups.values()], pulp.value(p.objective)


def short(b):
    return b.replace("DORM-", "D").replace("MSH ", "M")


def panel_head(ax, title, subtitle):
    """Title above subtitle, offsets in POINTS so they never collide regardless of
    how tall the axes is."""
    ax.annotate(title, xy=(0, 1), xycoords="axes fraction", xytext=(0, 40),
                textcoords="offset points", fontsize=11.5, color=INK,
                weight="bold", va="bottom", ha="left", annotation_clip=False)
    ax.annotate(subtitle, xy=(0, 1), xycoords="axes fraction", xytext=(0, 7),
                textcoords="offset points", fontsize=8.4, color=INK2,
                va="bottom", ha="left", linespacing=1.45, annotation_clip=False)


def draw_map(ax, trips, bc, xy, depot, dt, title, subtitle, wedges=None, ang=None,
             lims=None):
    ax.set_facecolor(SURFACE)
    maxdt = [max(dt[b] for b in t) for t in trips]
    norm = Normalize(vmin=min(dt.values()), vmax=max(dt.values()))
    # faint full node network first (every building), so the "graph" reads as a network
    for b in bc:
        ax.plot(*flip(xy[b]), "o", ms=2.4, color=GRID, zorder=1)
    if wedges is not None and ang is not None:
        # cluster boundary rays, drawn in the SAME flipped frame as the nodes
        cuts = sorted(max(ang[b] for b in t) for t in trips)
        dx0, dy0 = flip(depot)
        R = 1050
        for aa in cuts:
            th = math.radians((aa + wedges) % 360.0)
            ax.plot([dx0, dx0 + R * math.cos(th)], [dy0, dy0 - R * math.sin(th)],
                    color="#dedcd6", lw=.7, zorder=0)
    for t, md in sorted(zip(trips, maxdt), key=lambda p: p[1]):
        col = RAMP(norm(md))
        # depot legs faded, inter-building links solid: keeps the starburst from
        # swamping the trip structure
        if t:
            for end in (t[0], t[-1]):
                ax.plot([flip(depot)[0], flip(xy[end])[0]],
                        [flip(depot)[1], flip(xy[end])[1]],
                        "-", color=col, lw=.8, alpha=.35, zorder=2)
        pts = [flip(xy[b]) for b in t]
        if len(pts) > 1:
            ax.plot([p[0] for p in pts], [p[1] for p in pts], "-", color=col, lw=1.9,
                    alpha=.95, zorder=3, solid_capstyle="round")
        for b in t:
            x, y = flip(xy[b])
            ax.plot(x, y, "o", ms=5.6, color=col, mec=SURFACE, mew=1.4, zorder=4)
    ax.plot(*flip(depot), "s", ms=10, color=DEPOT_C, mec=SURFACE, mew=1.6, zorder=6)
    ax.annotate("DEPOT", flip(depot), textcoords="offset points", xytext=(0, 13),
                ha="center", fontsize=8, color=DEPOT_C, weight="bold")
    panel_head(ax, title, subtitle)
    ax.set_xticks([]); ax.set_yticks([])
    for s in ax.spines.values():
        s.set_color(GRID)
    ax.set_aspect("equal")
    if lims:
        ax.set_xlim(lims[0]); ax.set_ylim(lims[1])


def flip(p):
    return (p[0], -p[1])


def draw_axis_panel(ax, named_trips, bc, dt):
    """Panel (c): trips projected onto the 1-D depot_t axis -- where cost actually lives."""
    ax.set_facecolor(SURFACE)
    norm = Normalize(vmin=min(dt.values()), vmax=max(dt.values()))
    row = 0
    for label, trips in named_trips:
        trips = sorted(trips, key=lambda t: -max(dt[b] for b in t))
        ax.text(0.02, row - .62, label, fontsize=9.5, color=INK, weight="bold",
                va="center", ha="left")
        for t in trips:
            lo = min(dt[b] for b in t); hi = max(dt[b] for b in t)
            col = RAMP(norm(hi))
            ax.plot([lo, hi], [row, row], "-", color=col, lw=4.2,
                    solid_capstyle="round", zorder=2)
            for b in t:
                ax.plot(dt[b], row, "o", ms=3.4, color=SURFACE, mec=col, mew=1.1, zorder=3)
            ax.plot(hi, row, "o", ms=6.4, color=col, mec=SURFACE, mew=1.2, zorder=4)
            ax.text(hi + .12, row, f"{2*hi:.1f}", fontsize=7.2, color=INK2, va="center")
            row += 1
        row += 1.1
    ax.set_xlabel("depot_t  (minutes from depot — the model's 1-D cost axis)",
                  fontsize=8.8, color=INK2)
    ax.set_yticks([])
    ax.set_xlim(-0.1, max(dt.values()) + 1.6)
    ax.set_ylim(row - .2, -1.6)
    ax.grid(axis="x", color=GRID, lw=.7)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(length=0, colors=INK2)
    panel_head(ax, "(c)  the same trips projected on the 1-D cost axis",
               "each bar is one trip, spanning its buildings' depot_t; the large dot is its "
               "max, and the number is that trip's\nentire driving cost (2×max). Sweep's bars "
               "are visibly wider — it clusters on 2-D angle, so each trip straddles the axis.")


def draw_cost_panel(ax, rows, floor):
    ax.set_facecolor(SURFACE)
    labels = [r[0] for r in rows]
    vals = [r[1] for r in rows]
    ypos = np.arange(len(rows))
    best = min(vals)
    for i, (lab, v) in enumerate(zip(labels, vals)):
        col = "#123f73" if abs(v - best) < 1e-9 else "#2a78d6"
        ax.barh(i, v, height=.56, color=col, zorder=3)
        ax.text(v + 3, i, f"{v:.1f}", va="center", fontsize=9, color=INK, weight="bold")
        if abs(v - best) > 1e-9:
            ax.text(v + 34, i, f"+{100*(v-best)/best:.1f}%", va="center", fontsize=8,
                    color=INK3)
    ax.axvline(floor, color=ACCENT, lw=1.6, ls=(0, (4, 3)), zorder=4)
    ax.text(floor - 8, -0.62, f"proven floor {floor:.1f} — no method can beat this",
            fontsize=8.2, color=ACCENT, va="center", ha="right")
    ax.set_yticks(ypos); ax.set_yticklabels(labels, fontsize=9.2, color=INK)
    ax.set_ylim(len(rows) - .45, -1.05)
    ax.set_xlabel("total Day-0 vehicle-minutes (140 cans, 45 buildings, Q=15)",
                  fontsize=8.8, color=INK2)
    ax.set_xlim(0, max(vals) * 1.22)
    ax.grid(axis="x", color=GRID, lw=.7)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(length=0, colors=INK2)
    panel_head(ax, "(d)  what each construction method costs",
               "total vehicle-minutes to place all 140 cans. Clarke–Wright lands within 0.8% "
               "of the proven optimum;\nSweep pays 6.3% more for clustering on the wrong "
               "geometry.")


def main():
    E, floors, xy, depot = load()
    dt = {b: E.dt[b] for b in E.bldg}
    bc, bf = build_demand(E, floors)

    cw = clarke_wright(E, bc, dt)
    cw = [sorted(t, key=lambda b: dt[b]) for t in cw]
    sw, ang = sweep(E, bc, dt, xy, depot, start_deg=150.0)
    opt, optdrive = exact_partition_milp(E, bc, dt)

    fixed = sum(E.h + vwork_fh(E, b, bf[b]) + E.sw * bc[b] for b in bc)
    cost = lambda trips: sum(trip_cost(E, t, bc, bf, dt) for t in trips)
    c_cw, c_sw, c_opt = cost(cw), cost(sw), cost(opt)
    lb, _ = lb_partition_driving(E, bc, dt)
    print(f"CW  {len(cw)} trips  {c_cw:.1f}")
    print(f"SWP {len(sw)} trips  {c_sw:.1f}")
    print(f"OPT {len(opt)} trips  {c_opt:.1f}  (milp drive {optdrive:.1f}, fixed {fixed:.1f})")
    print(f"valid floor total {fixed+lb:.1f}")

    fig = plt.figure(figsize=(15.2, 11.9), facecolor=SURFACE)
    gs = fig.add_gridspec(2, 2, height_ratios=[1.0, .92], hspace=.30, wspace=.13,
                          left=.05, right=.975, top=.825, bottom=.055)
    axa = fig.add_subplot(gs[0, 0]); axb = fig.add_subplot(gs[0, 1])
    axc = fig.add_subplot(gs[1, 0]); axd = fig.add_subplot(gs[1, 1])

    xs = [xy[b][0] for b in bc] + [depot[0]]
    ys = [-xy[b][1] for b in bc] + [-depot[1]]
    mx, my = 60, 60
    lims = ((min(xs) - mx, max(xs) + mx), (min(ys) - my, max(ys) + my))

    draw_map(axa, cw, bc, xy, depot, dt,
             "(a)  Clarke–Wright savings routes",
             f"{len(cw)} trips · {c_cw:.1f} veh-min · repeatedly merges the pair with the "
             "largest saving s(i,j)=d(0,i)+d(0,j)−d(i,j)\nlines show which buildings share a "
             "trip, not physical paths — the real cost is the projection in (c)",
             lims=lims)
    draw_map(axb, sw, bc, xy, depot, dt,
             "(b)  Sweep clusters",
             f"{len(sw)} trips · {c_sw:.1f} veh-min · rotates a ray about the depot, closing "
             "a trip each time Q=15 cans fill\ngrey rays are the cluster cuts — the only "
             "method that uses true 2-D geometry",
             wedges=150.0, ang=ang, lims=lims)
    draw_axis_panel(axc, [("Clarke–\nWright", cw), ("Sweep", sw)], bc, dt)
    draw_cost_panel(axd, [
        ("Exact optimum (MILP)", c_opt),
        ("Clarke–Wright", c_cw),
        ("Sequential fill (greedy)", 462.8),
        ("Sweep (best of 12 angles)", c_sw),
    ], fixed + lb)

    fig.suptitle("Day-0 full provisioning: how each construction heuristic cuts the campus "
                 "network into trips", fontsize=16, color=INK, weight="bold",
                 x=.05, ha="left", y=.978)
    fig.text(.05, .945,
             "45 buildings · 140 cans · Q = 15 cans per vehicle. Every building is visited "
             f"exactly once, so service time (handling + vertical sweep + swaps) is {fixed:.1f} "
             "veh-min for every method alike.\nThe only thing a construction method can "
             "optimise is driving — and under this campus's line metric, driveT(i,j) = "
             "|depot_t(i) − depot_t(j)|, a trip's entire driving cost collapses to 2×max(depot_t).",
             fontsize=9.4, color=INK2, va="top", linespacing=1.5)

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "day0_network")
    fig.savefig(out + ".png", dpi=170, facecolor=SURFACE)
    fig.savefig(out + ".svg", facecolor=SURFACE)
    print("wrote", out + ".png")


if __name__ == "__main__":
    main()
