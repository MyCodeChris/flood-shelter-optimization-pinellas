# Flood-Risk-Weighted Emergency Shelter Optimization Using Reinforcement Learning and Exact p-Median Solvers

Christopher Atta Amponsah, Towfiqul Islam Khan, Chy Mansura Mehrun Mumu, Joni Downs
School of Geosciences, University of South Florida
Corresponding author: attaamponsahc@usf.edu
*Computers, Environment and Urban Systems* (under review)

This repository contains the data and code needed to reproduce the results of the paper. The study places emergency shelters in Pinellas County, Florida, with a $p$-median model in which each census block group (BG) is weighted by its population and a FEMA flood-hazard multiplier. Four methods are compared: PuLP/CBC, CPLEX Aggregated (Community Edition), CPLEX Full (full licence) and tabular Q-learning, with three heuristic baselines.

## Contents

```
data/
  demand_nodes.csv              733 populated BGs: population, flood tier, multiplier, weighted demand
  distance_matrix_network.csv   733 x 25 network travel times (minutes), BGs x candidate shelters
  shelters.csv                  25 candidate shelters (SID 0-24) with listed capacity
  area_shares.csv               share of each BG's non-water area in each flood tier
src/
  shelter_opt.py                model, solvers, heuristics and Q-learning used by all notebooks
notebooks/
  01 ... 06                     one notebook per set of results (see below)
```

## Data

| File | Contents | Source |
|---|---|---|
| `demand_nodes.csv` | `GEOID`, BG coordinates `LAT`/`LON`, `POPULATION` (2020 ACS), NFHL `FLD_ZONE`/`ZONE_SUBTY`, flood tier, multiplier $\varphi_i$ (Table 2) and weighted demand $w_i = P_i \cdot \varphi_i$ (eq. 1). Rows are in the same order as the travel-time matrix. | U.S. Census Bureau; FEMA NFHL |
| `distance_matrix_network.csv` | Travel time from each BG (rows, `GEOID_JOIN`) to each candidate shelter (columns, in SID order). | ArcGIS Pro Network Analyst (Section 2.2) |
| `shelters.csv` | `SID`, name, coordinates, facility type, the County's capacity text, and general-population and special-needs spaces. | Pinellas County Emergency Management |
| `area_shares.csv` | For each BG, the share of its non-water area in each of the seven flood tiers ($a_{iz}$ in eq. 2). | FEMA NFHL; TIGER/Line BG boundaries |

The inputs were prepared in ArcGIS Pro as described in Sections 2.2 and 3.1 of the paper. This repository starts from the prepared inputs.

## Notebooks

| Notebook | Reproduces | Run time |
|---|---|---|
| `01_exact_pulp_cbc` | Input totals (Section 2.2, Table 2), PuLP/CBC rows of Table 3, Table 4, Section 4.3, *Opt.* column of Table A.1 | about 2 minutes |
| `02_cplex_aggregated_and_full` | CPLEX Aggregated rows of Table 3, Section 4.2, *CPX-A* column of Table A.1; writes the CPLEX Full LP files | under a minute |
| `03_q_learning` | Q-learning rows of Table 3, Section 4.5; with `ALL_P = True`, the *QL* columns of Table A.1 | about 4 minutes ($p = 5, 8, 10$); 30–60 minutes ($p = 1$–$24$) |
| `04_heuristics` | *GA*, *INT* and *TS* columns of Table A.1, Section 4.8 | about a minute |
| `05_area_weighting` | Table 5 and Section 4.3 | about a minute |
| `06_p8_capacity_and_travel_time` | Table 6 (Section 4.4) and Section 4.6 | under a minute |

Each notebook prints its results next to the values reported in the paper. Results are saved as CSV files in `results/`, which is created when a notebook runs. Notebooks 02 to 04 use the optima saved by notebook 01, or solve them again if notebook 01 has not been run.

## How to run

Python 3.10 or later.

```bash
git clone https://github.com/MyCodeChris/flood-shelter-optimization-pinellas.git
cd flood-shelter-optimization-pinellas
pip install -r requirements.txt
jupyter notebook notebooks/
```

* `pulp==2.9.0` includes the CBC solver.
* `cplex` (`pip install cplex`) includes the CPLEX Community Edition, which is enough for notebook 02. Solving the CPLEX Full LP files needs a full CPLEX licence: in the CPLEX Interactive Optimizer, `read` a file and `optimize` with default settings.
* Run times depend on the computer. Objective values and selected shelters do not.

## Citation

Atta Amponsah, C., Khan, T. I., Mumu, C. M. M., & Downs, J. (2026). Flood-risk-weighted emergency shelter optimization using reinforcement learning and exact p-median solvers. *Computers, Environment and Urban Systems* (under review).

## Data sources

* U.S. Census Bureau, 2020 ACS five-year estimates and TIGER/Line BG boundaries: https://data.census.gov
* FEMA National Flood Hazard Layer: https://msc.fema.gov
* Pinellas County GIS: https://pinellas-egis.opendata.arcgis.com

## License

MIT. See `LICENSE`.
