"""
Builds the marts from the downloaded subset: stop, package, route and zone tables, estimated arrival times and the
drivers of long service times. Writes data/marts/*.parquet and summary.json.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

from lastmile.metrics import (excess_zone_switches, haversine_km, nearest_neighbour_order, path_km, travel_minutes,
                              zone_switches)

ROOT = Path(__file__).resolve().parents[2]
RAW, MARTS = ROOT / "data" / "raw", ROOT / "data" / "marts"
FAILED = {"DELIVERY_ATTEMPTED", "REJECTED"}


def load() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    routes = json.loads((RAW / "route_data.json").read_text())
    packages = json.loads((RAW / "package_data.json").read_text())
    seqs = json.loads((RAW / "actual_sequences.json").read_text())
    r_rows, s_rows, p_rows = [], [], []
    for rid, r in routes.items():
        r_rows.append({"route_id": rid, "station_code": r["station_code"], "date": r["date_YYYY_MM_DD"],
                       "departure_time_utc": r["departure_time_utc"], "capacity_cm3": r["executor_capacity_cm3"],
                       "route_score": r["route_score"]})
        order = seqs[rid]["actual"]
        for sid, s in r["stops"].items():
            s_rows.append({"route_id": rid, "stop_id": sid, "lat": s["lat"], "lng": s["lng"], "stop_type": s["type"],
                           "zone_id": s["zone_id"] if isinstance(s["zone_id"], str) else None, "seq": order[sid]})
        for sid, pkgs in packages.get(rid, {}).items():
            for pid, p in pkgs.items():
                tw = p.get("time_window") or {}
                d = p["dimensions"]
                p_rows.append({"route_id": rid, "stop_id": sid, "package_id": pid, "scan_status": p.get("scan_status"),
                               "tw_start": tw.get("start_time_utc"), "tw_end": tw.get("end_time_utc"),
                               "planned_service_s": p["planned_service_time_seconds"],
                               "volume_cm3": d["depth_cm"] * d["height_cm"] * d["width_cm"]})
    routes = pd.DataFrame(r_rows)
    routes["departure"] = pd.to_datetime(routes.date + " " + routes.departure_time_utc)
    stops = pd.DataFrame(s_rows).sort_values(["route_id", "seq"]).reset_index(drop=True)
    pk = pd.DataFrame(p_rows)
    for c in ("tw_start", "tw_end"):
        pk[c] = pd.to_datetime(pk[c], errors="coerce")
    return routes, stops, pk


def stop_level(routes: pd.DataFrame, stops: pd.DataFrame, pk: pd.DataFrame) -> pd.DataFrame:
    agg = pk.groupby(["route_id", "stop_id"]).agg(
        packages=("package_id", "size"), service_s=("planned_service_s", "sum"), volume_cm3=("volume_cm3", "sum"),
        tw_packages=("tw_end", lambda s: int(s.notna().sum())),
        failed_packages=("scan_status", lambda s: int(s.isin(FAILED).sum()))).reset_index()
    st = stops.merge(agg, on=["route_id", "stop_id"], how="left").fillna(
        {"packages": 0, "service_s": 0, "volume_cm3": 0, "tw_packages": 0, "failed_packages": 0})
    st = st.merge(routes[["route_id", "departure", "station_code"]], on="route_id")
    # straight-line leg from the previous stop in the driver's actual order
    prev = st.groupby("route_id")[["lat", "lng"]].shift()
    st["leg_km"] = np.where(prev.lat.isna(), 0.0, haversine_km(prev.lat, prev.lng, st.lat, st.lng))
    st["leg_min"] = travel_minutes(st.leg_km)
    st["service_min"] = st.service_s / 60
    # estimated arrival = departure + travel so far + service at earlier stops
    g = st.groupby("route_id")
    st["est_arrival"] = st.departure + pd.to_timedelta(g.leg_min.cumsum() + g.service_min.cumsum() - st.service_min, "m")
    st["zone_prefix"] = st.zone_id.str.split(".").str[0]
    st["has_time_window"] = np.where(st.tw_packages > 0, "Yes", "No")
    st["packages_band"] = pd.cut(st.packages, [-1, 1, 2, 4, 1000], labels=["1", "2", "3-4", "5+"]).astype(str)
    return st


def build() -> dict:
    MARTS.mkdir(parents=True, exist_ok=True)
    routes, stops, pk = load()
    st = stop_level(routes, stops, pk)

    # package lateness against time windows, using the estimated arrival at its stop
    pk = pk.merge(st[["route_id", "stop_id", "est_arrival", "zone_id", "station_code"]], on=["route_id", "stop_id"])
    pk["is_failed"] = pk.scan_status.isin(FAILED)
    pk["has_window"] = pk.tw_end.notna()
    pk["est_late"] = pk.has_window & (pk.est_arrival > pk.tw_end)
    pk["est_minutes_late"] = np.where(pk.est_late, (pk.est_arrival - pk.tw_end).dt.total_seconds() / 60, 0.0)
    late_by_stop = pk.groupby(["route_id", "stop_id"]).agg(late_packages=("est_late", "sum")).reset_index()
    st = st.merge(late_by_stop, on=["route_id", "stop_id"], how="left").fillna({"late_packages": 0})

    drop = st[st.stop_type == "Dropoff"].copy()
    p90 = drop.service_s.quantile(0.9)
    drop["long_service"] = np.where(drop.service_s > p90, "Yes", "No")
    vol_q = drop.volume_cm3.quantile([0.25, 0.5, 0.75]).to_numpy()
    drop["volume_band"] = pd.cut(drop.volume_cm3, [-1, *vol_q, np.inf], labels=["Q1 small", "Q2", "Q3", "Q4 large"]).astype(str)

    # route efficiency: actual sequence vs a greedy nearest-neighbour tour from the station
    rows = []
    for rid, g in st.groupby("route_id", sort=False):
        g = g.sort_values("seq")
        lat, lng = g.lat.to_numpy(), g.lng.to_numpy()
        start = int(np.where(g.stop_type.to_numpy() == "Station")[0][0]) if (g.stop_type == "Station").any() else 0
        nn = nearest_neighbour_order(lat, lng, start)
        d = g[g.stop_type == "Dropoff"]
        rows.append({"route_id": rid, "stops": len(d), "packages": int(d.packages.sum()), "volume_cm3": float(d.volume_cm3.sum()),
                     "actual_km": path_km(lat, lng), "nn_km": path_km(lat[nn], lng[nn]),
                     "zone_switches": zone_switches(g.zone_id.tolist()), "excess_zone_switches": excess_zone_switches(g.zone_id.tolist()),
                     "zones": int(d.zone_id.nunique()), "service_hours": float(d.service_s.sum() / 3600),
                     "travel_hours": float(g.leg_min.sum() / 60), "failed_packages": int(d.failed_packages.sum()),
                     "late_packages": int(d.late_packages.sum()), "tw_packages": int(d.tw_packages.sum()),
                     "first_leg_km": float(g.leg_km.iloc[1]) if len(g) > 1 else 0.0})
    rt = routes.merge(pd.DataFrame(rows), on="route_id")
    rt["sequence_deviation"] = rt.actual_km / rt.nn_km - 1
    rt["km_per_stop"] = (rt.actual_km - rt.first_leg_km) / rt.stops
    rt["capacity_utilisation"] = rt.volume_cm3 / rt.capacity_cm3
    rt["est_route_hours"] = rt.service_hours + rt.travel_hours
    rt["service_share"] = rt.service_hours / rt.est_route_hours
    rt["minutes_per_stop"] = rt.est_route_hours * 60 / rt.stops
    rt["failed_rate"] = rt.failed_packages / rt.packages
    rt["late_rate"] = np.where(rt.tw_packages > 0, rt.late_packages / rt.tw_packages, np.nan)

    zones = drop.groupby(["station_code", "zone_prefix", "zone_id"]).agg(
        stops=("stop_id", "size"), packages=("packages", "sum"), failed_packages=("failed_packages", "sum"),
        tw_packages=("tw_packages", "sum"), late_packages=("late_packages", "sum"),
        avg_service_s=("service_s", "mean"), lat=("lat", "mean"), lng=("lng", "mean")).reset_index()
    zones["failed_rate"] = zones.failed_packages / zones.packages

    # drivers of long service times: log service time on stop characteristics, station fixed effects
    model_df = drop[drop.packages > 0].assign(log_service=lambda d: np.log(d.service_s),
                                              log_packages=lambda d: np.log(d.packages),
                                              log_volume=lambda d: np.log1p(d.volume_cm3 / 1000),
                                              tw=lambda d: (d.tw_packages > 0).astype(int))
    ols = smf.ols("log_service ~ log_packages + log_volume + tw + C(station_code)", data=model_df).fit(cov_type="HC1")
    coefs = pd.DataFrame({"term": ols.params.index, "coef": ols.params.values, "ci_low": ols.conf_int()[0].values,
                          "ci_high": ols.conf_int()[1].values, "p_value": ols.pvalues.values})
    coefs = coefs[~coefs.term.str.startswith("C(")]

    score = rt.groupby("route_score").agg(routes=("route_id", "size"), sequence_deviation=("sequence_deviation", "median"),
                                          excess_zone_switches=("excess_zone_switches", "mean"),
                                          km_per_stop=("km_per_stop", "median"), stops=("stops", "median")).reset_index()

    drop.drop(columns=["departure"]).to_parquet(MARTS / "fact_stops.parquet", index=False)
    pk.drop(columns=["tw_start"]).to_parquet(MARTS / "fact_packages.parquet", index=False)
    rt.drop(columns=["departure_time_utc"]).to_parquet(MARTS / "fact_routes.parquet", index=False)
    zones.to_parquet(MARTS / "zone_summary.parquet", index=False)
    coefs.to_parquet(MARTS / "service_time_drivers.parquet", index=False)
    score.to_parquet(MARTS / "route_score_summary.parquet", index=False)
    pd.DataFrame({"station_code": sorted(rt.station_code.unique())}).assign(
        metro=lambda d: d.station_code.str[1:3].map({"LA": "Los Angeles", "SE": "Seattle", "BO": "Boston", "CH": "Chicago",
                                                     "AU": "Austin"})).to_parquet(MARTS / "dim_station.parquet", index=False)

    summary = {
        "routes": int(len(rt)), "stops": int(len(drop)), "packages": int(len(pk)), "stations": int(rt.station_code.nunique()),
        "dates": [str(rt.date.min()), str(rt.date.max())],
        "median_stops_per_route": float(rt.stops.median()), "median_packages_per_route": float(rt.packages.median()),
        "median_minutes_per_stop": float(rt.minutes_per_stop.median()), "median_service_s_per_stop": float(drop.service_s.median()),
        "service_share": float(rt.service_hours.sum() / rt.est_route_hours.sum()),
        "median_sequence_deviation": float(rt.sequence_deviation.median()),
        "share_routes_shorter_than_nn": float((rt.sequence_deviation < 0).mean()),
        "failed_rate": float(pk.is_failed.mean()), "share_packages_with_window": float(pk.has_window.mean()),
        "est_late_rate_windowed": float(pk[pk.has_window].est_late.mean()),
        "long_service_threshold_s": float(p90),
        "drivers": coefs.round(4).to_dict(orient="records"), "drivers_r2": float(ols.rsquared),
        "by_route_score": score.round(4).to_dict(orient="records"),
    }
    (MARTS / "summary.json").write_text(json.dumps(summary, indent=2, default=float))
    print(json.dumps(summary, indent=2, default=float)[:3500])
    return summary


if __name__ == "__main__":
    build()
