"""Distance and time rules from BRULE02 and Data Dictionary 5.1.4.

The road distance is an estimate: great-circle (Haversine) distance times a fixed road factor.
It is not a measured road distance, so results compare plans relative to each other (C09, R08).
"""
import math

EARTH_RADIUS_KM = 6371.0
ROAD_FACTOR = 1.3
AVERAGE_SPEED_KMH = 25.0
SERVICE_MINUTES_PER_STORE = 15.0

Point = tuple[float, float]  # (latitude, longitude) in degrees


def haversine_km(a: Point, b: Point) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return EARTH_RADIUS_KM * 2 * math.atan2(math.sqrt(h), math.sqrt(1 - h))


def road_km(a: Point, b: Point) -> float:
    return haversine_km(a, b) * ROAD_FACTOR


def distance_matrix(points: list[Point]) -> list[list[float]]:
    """One shared matrix for every plan (BRULE02). Index 0 is the warehouse."""
    return [[road_km(a, b) for b in points] for a in points]


def route_distance_km(matrix: list[list[float]], nodes: list[int]) -> float:
    """Warehouse -> nodes in order -> warehouse."""
    path = [0, *nodes, 0]
    return sum(matrix[i][j] for i, j in zip(path, path[1:]))


def travel_minutes(distance_km: float) -> float:
    return distance_km / AVERAGE_SPEED_KMH * 60


def route_minutes(distance_km: float, store_count: int) -> float:
    return travel_minutes(distance_km) + store_count * SERVICE_MINUTES_PER_STORE
