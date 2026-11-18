"""Order the points of one day (SSOT §4 step 7).

Start and finish are at the stay; opening hours and meal times are time windows; points that do
not fit are dropped (cheapest first, wished places last). Two interchangeable solvers:

* `solve_exact`  - depth-first search with pruning, optimal for the <= 9 points a day holds.
* `solve_ortools` - Google OR-Tools routing model, used when the package is installed.

`solve_day` runs OR-Tools and re-checks its answer with `simulate`; if the answer is invalid or
the package is missing it falls back to the exact solver, so a solver problem never produces an
impossible day.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field

log = logging.getLogger("jol.ordering")

DEPOT = -1
MANDATORY_PENALTY = 100_000
WAIT_WEIGHT = 0.3  # waiting for a place to open is a little worse than driving the same time

Window = tuple[int, int]  # allowed *start* of the visit, inclusive, minutes from midnight


@dataclass(frozen=True)
class Node:
    duration: int
    windows: list[Window]  # sorted, disjoint; empty = cannot be visited that day
    penalty: int  # cost of dropping it, in "minutes of travel"


@dataclass
class Solution:
    order: list[int] = field(default_factory=list)
    starts: list[int] = field(default_factory=list)
    dropped: list[int] = field(default_factory=list)
    cost: float = 0.0


TravelFn = Callable[[int, int], int]  # (from, to) -> minutes; DEPOT = -1


def _earliest_start(arrival: int, windows: list[Window]) -> int | None:
    for lo, hi in windows:
        if arrival <= hi:
            return max(arrival, lo)
    return None


def simulate(
    order: list[int],
    nodes: list[Node],
    travel: TravelFn,
    start_min: int,
    end_min: int,
    *,
    ignore_return: bool = False,
) -> tuple[list[int], int, float] | None:
    """Earliest feasible start of each visit, total travel, waiting; None if infeasible."""
    time, cur, travelled, waited = start_min, DEPOT, 0, 0.0
    starts: list[int] = []
    for k in order:
        t = travel(cur, k)
        start = _earliest_start(time + t, nodes[k].windows)
        if start is None:
            return None
        waited += start - (time + t)
        travelled += t
        starts.append(start)
        time, cur = start + nodes[k].duration, k
    back = 0 if ignore_return else travel(cur, DEPOT)
    if time + back > end_min and not ignore_return:
        return None
    return starts, travelled + back, waited


def _cost(order, nodes, travelled, waited):  # noqa: ANN001
    visited = set(order)
    dropped = sum(n.penalty for i, n in enumerate(nodes) if i not in visited)
    return travelled + WAIT_WEIGHT * waited + dropped


def solve_exact(
    nodes: list[Node],
    travel: TravelFn,
    start_min: int,
    end_min: int,
    *,
    ignore_return: bool = False,
) -> Solution:
    n = len(nodes)
    usable = [i for i in range(n) if nodes[i].windows]
    best = Solution(dropped=list(range(n)), cost=_cost([], nodes, 0, 0.0))

    def dfs(order: list[int], time: int, cur: int, travelled: int, waited: float) -> None:
        nonlocal best
        if order:
            back = 0 if ignore_return else travel(cur, DEPOT)
            if ignore_return or time + back <= end_min:
                total = travelled + back
                cost = _cost(order, nodes, total, waited)
                if cost < best.cost - 1e-9:
                    got = simulate(
                        order, nodes, travel, start_min, end_min, ignore_return=ignore_return
                    )
                    assert got is not None
                    best = Solution(
                        order=list(order),
                        starts=got[0],
                        dropped=[i for i in range(n) if i not in order],
                        cost=cost,
                    )
        for k in usable:
            if k in order:
                continue
            t = travel(cur, k)
            start = _earliest_start(time + t, nodes[k].windows)
            if start is None:
                continue
            w = waited + (start - (time + t))
            # travel and waiting only grow along a branch: prune against the best known cost
            if travelled + t + WAIT_WEIGHT * w >= best.cost:
                continue
            order.append(k)
            dfs(order, start + nodes[k].duration, k, travelled + t, w)
            order.pop()

    dfs([], start_min, DEPOT, 0, 0.0)
    return best


EXACT_CROSSCHECK_MAX = 8


def solve_ortools(
    nodes: list[Node],
    travel: TravelFn,
    start_min: int,
    end_min: int,
    *,
    ignore_return: bool = False,
    time_limit_s: int = 1,
) -> Solution | None:
    """None when OR-Tools is not installed or finds nothing."""
    try:
        from ortools.constraint_solver import pywrapcp, routing_enums_pb2
    except ImportError:
        return None

    n = len(nodes)
    usable = [i for i in range(n) if nodes[i].windows]
    if not usable:
        return Solution(dropped=list(range(n)), cost=_cost([], nodes, 0, 0.0))
    # model node 0 = depot, model node m (1..) = usable[m-1]
    real = [DEPOT, *usable]
    manager = pywrapcp.RoutingIndexManager(len(real), 1, 0)
    routing = pywrapcp.RoutingModel(manager)

    def travel_cb(a: int, b: int) -> int:
        i, j = real[manager.IndexToNode(a)], real[manager.IndexToNode(b)]
        if j == DEPOT and ignore_return:
            return 0
        return travel(i, j)

    def time_cb(a: int, b: int) -> int:
        i = real[manager.IndexToNode(a)]
        service = nodes[i].duration if i != DEPOT else 0
        return service + travel_cb(a, b)

    arc = routing.RegisterTransitCallback(travel_cb)
    routing.SetArcCostEvaluatorOfAllVehicles(arc)
    transit = routing.RegisterTransitCallback(time_cb)
    horizon = end_min + 1440
    routing.AddDimension(transit, horizon, horizon, False, "Time")
    time_dim = routing.GetDimensionOrDie("Time")

    time_dim.CumulVar(routing.Start(0)).SetRange(start_min, start_min)
    time_dim.CumulVar(routing.End(0)).SetRange(start_min, horizon if ignore_return else end_min)
    for m, i in enumerate(real[1:], start=1):
        idx = manager.NodeToIndex(m)
        cumul = time_dim.CumulVar(idx)
        windows = nodes[i].windows
        cumul.SetRange(windows[0][0], windows[-1][1])
        for (_, prev_hi), (next_lo, _) in zip(windows, windows[1:], strict=False):
            cumul.RemoveInterval(prev_hi + 1, next_lo - 1)
        routing.AddDisjunction([idx], nodes[i].penalty)

    params = pywrapcp.DefaultRoutingSearchParameters()
    # insertion handles optional nodes (disjunctions) far better than PATH_CHEAPEST_ARC, which
    # happily drops mandatory stops; guided local search then polishes within the time limit
    params.first_solution_strategy = (
        routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    )
    params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    params.time_limit.seconds = time_limit_s
    solved = routing.SolveWithParameters(params)
    if solved is None:
        return None

    order: list[int] = []
    idx = solved.Value(routing.NextVar(routing.Start(0)))
    while not routing.IsEnd(idx):
        order.append(real[manager.IndexToNode(idx)])
        idx = solved.Value(routing.NextVar(idx))
    got = simulate(order, nodes, travel, start_min, end_min, ignore_return=ignore_return)
    if got is None:
        log.warning("OR-Tools returned an order that violates a window; using the exact solver")
        return None
    return Solution(
        order=order,
        starts=got[0],
        dropped=[i for i in range(n) if i not in order],
        cost=_cost(order, nodes, got[1], got[2]),
    )


def solve_day(
    nodes: list[Node],
    travel: TravelFn,
    start_min: int,
    end_min: int,
    *,
    ignore_return: bool = False,
    backend: str = "auto",
) -> Solution:
    """backend: auto (OR-Tools if available) | ortools | exact."""
    if not nodes:
        return Solution()
    if backend in ("auto", "ortools"):
        sol = solve_ortools(nodes, travel, start_min, end_min, ignore_return=ignore_return)
        if sol is not None and (backend == "ortools" or len(nodes) > EXACT_CROSSCHECK_MAX):
            return sol
        if sol is not None:
            # small day: the exact search is cheap, so never accept anything worse than it
            exact = solve_exact(nodes, travel, start_min, end_min, ignore_return=ignore_return)
            return sol if sol.cost <= exact.cost else exact
    return solve_exact(nodes, travel, start_min, end_min, ignore_return=ignore_return)
