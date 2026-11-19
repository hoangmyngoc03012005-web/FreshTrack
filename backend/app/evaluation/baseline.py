"""Simulated manual dispatch, BRULE03 and Data Dictionary 5.1.6.

1. Sort stores by azimuth around the warehouse.
2. In that order, put each store on the current vehicle; when it would exceed the capacity,
   move on to the next vehicle. If vehicles run out, the baseline is infeasible.
3. Within each vehicle, start at the warehouse and always go to the nearest store not yet served.

Choices the documents leave open, fixed here so the result is the same on every run (AC 06-2):
- Azimuth is the compass bearing from the warehouse: 0° is north, increasing clockwise.
- Vehicles are taken in order of vehicle code; ties are broken by store code.
"""
import math
from dataclasses import dataclass

from app.routing.metrics import Point

_EPSILON_KG = 1e-9


class BaselineInfeasible(Exception):
    """Stores remain after every vehicle has been filled (Data Dictionary 5.1.6 step 3)."""

    def __init__(self, unassigned: list[int]):
        super().__init__(f"{len(unassigned)} stores left without a vehicle")
        self.unassigned = unassigned


def azimuth_deg(origin: Point, target: Point) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*origin, *target))
    d_lon = lon2 - lon1
    x = math.sin(d_lon) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(d_lon)
    return math.degrees(math.atan2(x, y)) % 360


def assign_by_sweep(points: list[Point], codes: list[str], demands: list[float], capacities: list[float]) -> list[list[int]]:
    """Node 0 is the warehouse. Returns the store nodes given to each vehicle, in sweep order."""
    order = sorted(range(1, len(points)), key=lambda n: (azimuth_deg(points[0], points[n]), codes[n]))
    groups: list[list[int]] = [[] for _ in capacities]
    vehicle, load = 0, 0.0
    for position, node in enumerate(order):
        while vehicle < len(capacities) and load + demands[node] > capacities[vehicle] + _EPSILON_KG:
            vehicle, load = vehicle + 1, 0.0
        if vehicle == len(capacities):
            raise BaselineInfeasible(order[position:])
        groups[vehicle].append(node)
        load += demands[node]
    return groups


def nearest_unserved_order(nodes: list[int], matrix: list[list[float]], codes: list[str]) -> list[int]:
    ordered, current, left = [], 0, set(nodes)
    while left:
        current = min(left, key=lambda n: (matrix[current][n], codes[n]))
        ordered.append(current)
        left.remove(current)
    return ordered


@dataclass
class Sequence:
    vehicle_index: int
    nodes: list[int]


def build_baseline(
    points: list[Point], codes: list[str], demands: list[float], capacities: list[float], matrix: list[list[float]]
) -> list[Sequence]:
    groups = assign_by_sweep(points, codes, demands, capacities)
    return [
        Sequence(vehicle_index=index, nodes=nearest_unserved_order(nodes, matrix, codes))
        for index, nodes in enumerate(groups)
        if nodes
    ]
