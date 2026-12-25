# %% [markdown]
# # 2. Failed and late stops, and what drives long service times

# %%
import json
import os

import matplotlib.pyplot as plt
import pandas as pd

from lastmile.query import ROOT, run_sql

os.chdir(ROOT)
s = json.loads(open("data/marts/summary.json").read())
pk = pd.read_parquet("data/marts/fact_packages.parquet")
print(f"failed (attempted or rejected): {s['failed_rate']:.2%} of packages; "
      f"{s['share_packages_with_window']:.1%} of packages carry a delivery time window")

# %% [markdown]
# ## Failed deliveries by zone

# %%
run_sql("02_failed_by_zone.sql")

# %%
st = pk.groupby("station_code").agg(packages=("package_id", "size"), failed=("is_failed", "mean")).sort_values("failed")
ax = (100 * st.failed).plot(kind="barh", figsize=(8, 4.5), color="#0288D1")
ax.set(xlabel="Failed deliveries (%)", title="Failure rates differ more by station than by zone")
plt.show()

# %% [markdown]
# ## Late against time windows (estimated)
# Arrival time is estimated as departure + straight-line travel (road factor 1.35, 24 km/h) + planned service time at
# earlier stops. The dataset has no actual arrival timestamps, so this is a screening estimate, not a measured rate.

# %%
w = pk[pk.has_window]
print(f"estimated late: {w.est_late.mean():.1%} of {len(w):,} windowed packages; "
      f"median lateness when late {w.loc[w.est_late, 'est_minutes_late'].median():.0f} min")
w.groupby("station_code").est_late.mean().sort_values(ascending=False).head(8).round(3)

# %% [markdown]
# ## Drivers of long service times
# Planned service seconds per stop, log-scaled, regressed on packages, parcel volume and whether any package has a
# time window, with station fixed effects (robust errors). Coefficients on logs read as elasticities.

# %%
drivers = pd.read_parquet("data/marts/service_time_drivers.parquet")
drivers.round(4)

# %%
c = drivers.set_index("term").coef
print(f"doubling packages at a stop -> service time x{2 ** c['log_packages']:.2f}; "
      f"a time-window package -> x{pow(2.718281828, c['tw']):.2f}; R^2 {s['drivers_r2']:.2f}")
run_sql("03_stop_service_time.sql")
