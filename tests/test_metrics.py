import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from lastmile.metrics import (excess_zone_switches, haversine_km, nearest_neighbour_order, path_km, travel_minutes,
                              zone_switches)


def test_haversine_known_distance():
    # one degree of latitude is ~111.2 km anywhere
    assert haversine_km(0.0, 0.0, 1.0, 0.0) == pytest.approx(111.19, abs=0.1)
    assert haversine_km(34.0, -118.0, 34.0, -118.0) == 0


def test_path_km_adds_legs_in_order():
    lat, lng = np.array([0.0, 1.0, 2.0]), np.array([0.0, 0.0, 0.0])
    assert path_km(lat, lng) == pytest.approx(2 * 111.19, abs=0.2)
    assert path_km(lat[:1], lng[:1]) == 0.0


def test_nearest_neighbour_visits_every_stop_once_and_takes_the_short_way():
    lat = np.array([0.0, 0.03, 0.01, 0.02])
    lng = np.zeros(4)
    order = nearest_neighbour_order(lat, lng, start=0)
    assert order == [0, 2, 3, 1]
    assert sorted(order) == [0, 1, 2, 3]
    assert path_km(lat[order], lng[order]) <= path_km(lat, lng)


def test_zone_switches_and_excess():
    zones = ["A", "A", "B", "B", "A", None, "C"]
    assert zone_switches(zones) == 3          # A->B, B->A, A->C
    assert excess_zone_switches(zones) == 1   # 3 distinct zones need 2 switches; re-entering A is the extra one
    assert excess_zone_switches(["A", "B", "C"]) == 0
    assert excess_zone_switches([]) == 0


def test_travel_minutes_uses_speed_and_road_factor():
    # 10 km straight -> 13.5 km by road at 24 km/h = 33.75 min
    assert travel_minutes(10) == pytest.approx(33.75)


MARTS = Path(__file__).resolve().parents[1] / "data" / "marts"
needs = pytest.mark.skipif(not (MARTS / "summary.json").exists(), reason="run make marts first")


@needs
def test_every_package_reaches_a_stop_and_counts_reconcile():
    stops = pd.read_parquet(MARTS / "fact_stops.parquet")
    routes = pd.read_parquet(MARTS / "fact_routes.parquet")
    pk = pd.read_parquet(MARTS / "fact_packages.parquet")
    assert routes.packages.sum() == stops.packages.sum() == len(pk)
    assert routes.failed_packages.sum() == pk.is_failed.sum()


@needs
def test_sequences_are_complete_permutations():
    stops = pd.read_parquet(MARTS / "fact_stops.parquet")
    routes = pd.read_parquet(MARTS / "fact_routes.parquet")
    assert (stops.groupby("route_id").size() == routes.set_index("route_id").stops).all()


@needs
def test_greedy_benchmark_is_rarely_beaten():
    s = json.loads((MARTS / "summary.json").read_text())
    # drivers follow roads and customer constraints, the benchmark does not; most routes are longer than it
    assert s["share_routes_shorter_than_nn"] < 0.25
