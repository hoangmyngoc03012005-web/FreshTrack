"""CVRP solved with Google OR-Tools (FR02, BRULE01).

Node 0 is the warehouse, nodes 1..n are stores. Each vehicle makes at most one trip that starts
and ends at the warehouse, and the load of a trip never exceeds the vehicle's capacity.

Two OR-Tools solvers work together:
1. CP-SAT assigns stores to vehicles under the capacity limits. It either proves that no
   assignment exists, or returns one. This matters when capacity is tight: the routing solver's
   first-solution heuristic can fail there even though a valid plan exists.
2. The routing solver starts from that assignment and improves the routes with guided local
   search, minimising total distance with a balancing term on the longest route.
"""
import math
from dataclasses import dataclass
from enum import Enum

from ortools.constraint_solver import pywrapcp, routing_enums_pb2
from ortools.sat.python import cp_model

from app.routing.metrics import AVERAGE_SPEED_KMH, SERVICE_MINUTES_PER_STORE

_METRES_PER_KM = 1000
_LOAD_UNITS_PER_KG = 100  # 0.01 kg precision
_TIME_UNITS_PER_MINUTE = 10  # 0.1 minute precision
_HORIZON_MINUTES = 24 * 60
_PACKING_SECONDS = 5

# Balancing weight: one minute added to the longest route costs as much as 100 m of total distance.
# Without it the solver minimises distance only and may leave one route much longer than the
# others; BO02 measures the longest route (BRULE04) and R05 asks for a chosen balance. Fixed demo
# assumption, set before any KPI measurement and not tuned to reach a target.
BALANCE_METRES_PER_MINUTE = 100


class Outcome(str, Enum):
    SOLVED = "solved"
    PROVEN_INFEASIBLE = "proven_infeasible"
    NOT_FOUND = "not_found"


@dataclass
class Result:
    outcome: Outcome
    routes: list[list[int]] | None = None


def _scaled_loads(demands_kg: list[float], capacities_kg: list[float]) -> tuple[list[int], list[int]]:
    # Demands round up and capacities round down, so integer rounding can never hide an overload.
    return (
        [math.ceil(d * _LOAD_UNITS_PER_KG) for d in demands_kg],
        [math.floor(c * _LOAD_UNITS_PER_KG) for c in capacities_kg],
    )


def _assign_stores(loads: list[int], capacities: list[int]) -> Result:
    model = cp_model.CpModel()
    stores, vehicles = range(1, len(loads)), range(len(capacities))
    on = {(s, v): model.NewBoolVar(f"s{s}v{v}") for s in stores for v in vehicles}
    for s in stores:
        model.AddExactlyOne(on[s, v] for v in vehicles)
    for v in vehicles:
        model.Add(sum(loads[s] * on[s, v] for s in stores) <= capacities[v])
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = _PACKING_SECONDS
    status = solver.Solve(model)
    if status == cp_model.INFEASIBLE:
        return Result(Outcome.PROVEN_INFEASIBLE)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return Result(Outcome.NOT_FOUND)
    return Result(Outcome.SOLVED, [[s for s in stores if solver.Value(on[s, v])] for v in vehicles])


def _nearest_neighbour_order(nodes: list[int], metres: list[list[int]]) -> list[int]:
    ordered, current, left = [], 0, set(nodes)
    while left:
        current = min(left, key=lambda n: (metres[current][n], n))
        ordered.append(current)
        left.remove(current)
    return ordered


def solve(
    distance_km: list[list[float]],
    demands_kg: list[float],
    capacities_kg: list[float],
    time_limit_seconds: int,
) -> Result:
    loads, capacities = _scaled_loads(demands_kg, capacities_kg)
    assignment = _assign_stores(loads, capacities)
    if assignment.outcome is not Outcome.SOLVED:
        return assignment

    manager = pywrapcp.RoutingIndexManager(len(distance_km), len(capacities), 0)
    routing = pywrapcp.RoutingModel(manager)

    metres = [[round(d * _METRES_PER_KM) for d in row] for row in distance_km]
    distance_index = routing.RegisterTransitCallback(
        lambda i, j: metres[manager.IndexToNode(i)][manager.IndexToNode(j)]
    )
    routing.SetArcCostEvaluatorOfAllVehicles(distance_index)

    load_index = routing.RegisterUnaryTransitCallback(lambda i: loads[manager.IndexToNode(i)])
    routing.AddDimensionWithVehicleCapacity(load_index, 0, capacities, True, "Load")

    service = round(SERVICE_MINUTES_PER_STORE * _TIME_UNITS_PER_MINUTE)
    times = [
        [round(d / AVERAGE_SPEED_KMH * 60 * _TIME_UNITS_PER_MINUTE) + (service if j else 0) for j, d in enumerate(row)]
        for row in distance_km
    ]
    time_index = routing.RegisterTransitCallback(
        lambda i, j: times[manager.IndexToNode(i)][manager.IndexToNode(j)]
    )
    routing.AddDimension(time_index, 0, _HORIZON_MINUTES * _TIME_UNITS_PER_MINUTE, True, "Time")
    routing.GetDimensionOrDie("Time").SetGlobalSpanCostCoefficient(
        round(BALANCE_METRES_PER_MINUTE / _TIME_UNITS_PER_MINUTE)
    )

    parameters = pywrapcp.DefaultRoutingSearchParameters()
    parameters.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    parameters.time_limit.seconds = time_limit_seconds
    routing.CloseModelWithParameters(parameters)

    start_routes = [_nearest_neighbour_order(nodes, metres) for nodes in assignment.routes]
    initial = routing.ReadAssignmentFromRoutes(start_routes, True)
    solution = routing.SolveFromAssignmentWithParameters(initial, parameters) if initial else None
    if solution is None:
        return Result(Outcome.NOT_FOUND)

    routes = []
    for vehicle in range(len(capacities)):
        index = solution.Value(routing.NextVar(routing.Start(vehicle)))
        nodes = []
        while not routing.IsEnd(index):
            nodes.append(manager.IndexToNode(index))
            index = solution.Value(routing.NextVar(index))
        routes.append(nodes)
    return Result(Outcome.SOLVED, routes)


def violations(routes: list[list[int]], demands_kg: list[float], capacities_kg: list[float]) -> list[str]:
    """Independent check of BRULE01 (1)-(4) on a solver result. Empty list means valid."""
    problems = []
    visited = [node for nodes in routes for node in nodes]
    if sorted(visited) != list(range(1, len(demands_kg))):
        problems.append("Không phải mỗi cửa hàng đều thuộc đúng một tuyến.")
    if len(routes) > len(capacities_kg):
        problems.append("Số tuyến nhiều hơn số xe.")
    for vehicle, nodes in enumerate(routes):
        if sum(demands_kg[n] for n in nodes) > capacities_kg[vehicle] + 1e-9:
            problems.append(f"Tuyến của xe thứ {vehicle + 1} vượt tải trọng.")
    return problems
