# %% [markdown]
# # 1. Routes, stops and sequence efficiency
#
# Amazon Last Mile Routing Research Challenge (2021), CC BY-NC 4.0. A documented subset: the first 389 routes of
# the training set (17 delivery stations in Los Angeles, Seattle, Boston, Chicago and Austin, Jul-Aug 2018) with
# their packages and the sequence drivers actually drove. Travel-time matrices were not downloaded, so distances are
# straight-line and travel time is estimated (x1.35 road factor, 24 km/h).

# %%
import json
import os

import matplotlib.pyplot as plt
import pandas as pd

from lastmile.query import ROOT, run_sql

os.chdir(ROOT)  # the notebook runs from notebooks/; data paths are relative to the project
s = json.loads(open("data/marts/summary.json").read())
pd.Series({k: s[k] for k in ("routes", "stops", "packages", "stations", "median_stops_per_route",
                             "median_packages_per_route", "median_minutes_per_stop", "service_share")})

# %%
routes = pd.read_parquet("data/marts/fact_routes.parquet")
fig, axes = plt.subplots(1, 2, figsize=(10, 3.5))
routes.stops.plot.hist(bins=30, ax=axes[0], color="#0288D1", title="Stops per route")
routes.minutes_per_stop.plot.hist(bins=30, ax=axes[1], color="#0288D1", title="Estimated minutes per stop (service + travel)")
plt.tight_layout(); plt.show()

# %%
routes.groupby("station_code")[["stops", "packages", "km_per_stop", "minutes_per_stop", "capacity_utilisation"]].median().round(2)

# %% [markdown]
# ## Sequence deviation
# How much longer is the driver's actual sequence than a greedy nearest-neighbour tour from the station? The greedy
# tour ignores roads, one-way streets and customer constraints, so it is a yardstick, not an optimum. Excess zone
# switches count how often a route re-enters a zone it already served.

# %%
eff = run_sql("01_route_efficiency.sql")
eff

# %%
fig, ax = plt.subplots(figsize=(8, 3.5))
for score, g in routes[routes.route_score != "Low"].groupby("route_score"):
    ax.hist(g.sequence_deviation * 100, bins=30, alpha=0.55, label=f"{score} ({len(g)} routes)")
ax.set(xlabel="Actual distance vs nearest-neighbour tour (%)", title="Routes Amazon rated High stay closer to the compact tour")
ax.legend(); plt.show()
print(f"median deviation {s['median_sequence_deviation']:.1%}; routes shorter than the greedy tour: {s['share_routes_shorter_than_nn']:.1%}")
