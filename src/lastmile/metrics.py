"""
Route metrics. The subset has no travel-time matrix, so distances are great-circle (haversine) distances and travel
time is estimated from them with an assumed road speed and detour factor; every metric built on time says so.
"""

import numpy as np

EARTH_KM = 6371.0
ROAD_FACTOR = 1.35  # road distance / straight-line distance in dense US urban grids (typical 1.3-1.4)
SPEED_KMH = 24.0  # average urban delivery van speed between stops


def haversine_km(lat1, lng1, lat2, lng2):
    lat1, lng1, lat2, lng2 = map(np.radians, (lat1, lng1, lat2, lng2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_KM * np.arcsin(np.sqrt(a))


def path_km(lat: np.ndarray, lng: np.ndarray) -> float:
    """Straight-line length of a path visiting the points in order (no return leg)."""
    if len(lat) < 2:
        return 0.0
    return float(haversine_km(lat[:-1], lng[:-1], lat[1:], lng[1:]).sum())


def nearest_neighbour_order(lat: np.ndarray, lng: np.ndarray, start: int = 0) -> list[int]:
    """Greedy tour from `start`: always drive to the closest unvisited stop. A simple benchmark, not an optimum."""
    n = len(lat)
    unvisited = set(range(n)) - {start}
    order = [start]
    while unvisited:
        cur = order[-1]
        cand = np.array(sorted(unvisited))
        d = haversine_km(lat[cur], lng[cur], lat[cand], lng[cand])
        nxt = int(cand[np.argmin(d)])
        order.append(nxt)
        unvisited.remove(nxt)
    return order


def zone_switches(zones: list) -> int:
    """How many times consecutive stops change zone (ignoring missing zones)."""
    z = [x for x in zones if isinstance(x, str)]
    return int(sum(a != b for a, b in zip(z, z[1:])))


def excess_zone_switches(zones: list) -> int:
    """Zone changes beyond the minimum (distinct zones - 1): re-entering a zone already served."""
    z = [x for x in zones if isinstance(x, str)]
    return max(zone_switches(z) - (len(set(z)) - 1), 0) if z else 0


def travel_minutes(km_straight: float) -> float:
    return km_straight * ROAD_FACTOR / SPEED_KMH * 60
