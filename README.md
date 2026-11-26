# JIT Water-Can Replenishment and Routing (IIMA New Campus)

## Folders
- `Data/inputs_real.xlsx`: all model inputs (settings, buildings, 140 filters, travel times).
- `Code/`: model and analysis scripts. `Code/dash_DATA.json` is the building layout used by the routing scripts.
- `Live_Simulator/index.html`: interactive simulator. Open it in any browser, no install needed.
- `Reports/`: final report (.docx/.pdf), `Model_Constraints.pdf` (the 22 numbered constraints), and `Algorithms_Pseudocode.pdf` (pseudocode for every heuristic/exact method/MILP in `Code/`).

## Setup
```
cd Code
pip install -r requirements.txt      # PuLP is pinned below 3; PuLP 4 changed its API
```

## Running (from the Code folder)
Every script that reads the workbook takes its path as an argument and defaults to `../Data/inputs_real.xlsx`, so it also works when called from another folder.

| Command | Produces |
|---|---|
| `python3 water_jit_v3.py all ../Data/inputs_real.xlsx` | Day-0 fill and required fleet by consumption level (argv[1] is the mode: `all` or `dash`) |
| `python3 month_report.py ../Data/inputs_real.xlsx` | 30-day run, Option 1 against Option 2 costs |
| `python3 fleet_opt_v3.py ../Data/inputs_real.xlsx` | Fleet feasibility ladder |
| `python3 fleet_makespan_bound.py ../Data/inputs_real.xlsx` | Lower bound on fleet size (uses PuLP) |
| `python3 vehicle_load_profile.py ../Data/inputs_real.xlsx` | Vehicles busy through the day |
| `python3 day0_network_figure.py ../Data/inputs_real.xlsx` | Figure 8.1 and the exact Day-0 MILP (445.7 vehicle-minutes) |
| `python3 clarke_wright_day0.py` | Clarke-Wright Day-0 trips (449.4 vehicle-minutes) |
| `python3 sweep_heuristic.py` | Sweep heuristic comparison |
| `python3 validation_milp.py` | MILP check of the largest Clarke-Wright trip |
| `python3 dijkstra_graph.py` | Road-graph distance test |
| `python3 one_median_depot.py` | Depot location test |

The five routing scripts in the last rows read `dash_DATA.json` from their own folder and take no arguments.
