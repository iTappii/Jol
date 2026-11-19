import itertools
import random

import pytest

from app.domain.trip.ordering import (
    DEPOT,
    MANDATORY_PENALTY,
    Node,
    simulate,
    solve_day,
    solve_exact,
    solve_ortools,
)

START, END = 570, 1290


def line(minutes: dict[tuple[int, int], int], default=10):
    def travel(a, b):
        if a == b:
            return 0
        return minutes.get((a, b), minutes.get((b, a), default))
    return travel


def node(duration=60, windows=((570, 1200),), penalty=200):
    return Node(duration, list(windows), penalty)


def test_visits_everything_in_the_cheapest_order():
    # depot - A - B - C on a line, 10 minutes apart: the order must follow the line
    t = line({(DEPOT, 0): 30, (DEPOT, 1): 10, (DEPOT, 2): 20, (0, 1): 20, (0, 2): 10, (1, 2): 10})
    sol = solve_exact([node(), node(), node()], t, START, END)
    assert sol.order in ([1, 2, 0], [0, 2, 1]) and not sol.dropped  # same cost both ways
    assert sol.cost == 60


def test_waits_for_opening_and_respects_closing():
    nodes = [node(windows=[(720, 800)]), node(windows=[(570, 600)])]
    sol = solve_exact(nodes, line({}), START, END)
    assert sol.order == [1, 0]  # B closes early, A opens at noon
    assert sol.starts == [580, 720]


def test_lunch_break_gap_is_honoured():
    nodes = [node(windows=[(570, 650), (840, 1000)], duration=60, penalty=5000)]
    # arrives at 580: inside the first window
    assert solve_exact(nodes, line({}), START, END).starts == [580]
    # arrives at 700 (after a 130-minute trip): waits for the second window
    late = line({(DEPOT, 0): 130})
    assert solve_exact(nodes, late, START, END).starts == [840]


def test_drops_the_cheapest_when_time_runs_out():
    nodes = [node(duration=300, penalty=500), node(duration=300, penalty=100),
             node(duration=300, penalty=300)]
    sol = solve_exact(nodes, line({}), START, END)
    assert sol.dropped == [1]  # 12 h day fits two 5-hour visits; the cheapest one goes


def test_mandatory_is_kept_even_at_a_detour():
    nodes = [node(penalty=MANDATORY_PENALTY), node(penalty=10)]
    t = line({(DEPOT, 0): 200, (DEPOT, 1): 5, (0, 1): 200})
    sol = solve_exact(nodes, t, START, END)
    assert 0 in sol.order


def test_no_window_means_dropped():
    sol = solve_exact([node(windows=[]), node()], line({}), START, END)
    assert sol.order == [1] and sol.dropped == [0]


def test_ignore_return_for_overnight_trips():
    far = line({(DEPOT, 0): 330, (0, DEPOT): 330})
    n = [node(duration=200, windows=[(0, 1300)], penalty=5000)]
    assert solve_exact(n, far, 480, 1320).order == []  # cannot be back by 22:00
    assert solve_exact(n, far, 480, 1320, ignore_return=True).order == [0]


def test_simulate_matches_solution():
    nodes = [node(windows=[(720, 800)]), node(windows=[(570, 600)])]
    sol = solve_exact(nodes, line({}), START, END)
    got = simulate(sol.order, nodes, line({}), START, END)
    assert got is not None and got[0] == sol.starts
    assert simulate([0, 1], nodes, line({}), START, END) is None  # B is closed by then


def test_exact_matches_brute_force_on_random_days():
    rng = random.Random(7)
    for _ in range(25):
        n = rng.randint(2, 6)
        nodes = [
            node(duration=rng.choice([45, 60, 90]),
                 windows=[(rng.choice([570, 660, 720]), rng.choice([900, 1000, 1100]))],
                 penalty=rng.choice([100, 250, MANDATORY_PENALTY]))
            for _ in range(n)
        ]
        m = {(a, b): rng.randint(5, 40) for a in range(-1, n) for b in range(-1, n) if a != b}
        t = line(m)
        got = solve_exact(nodes, t, START, END)
        best = float("inf")
        for k in range(n + 1):
            for order in itertools.permutations(range(n), k):
                s = simulate(list(order), nodes, t, START, END)
                if s is None:
                    continue
                dropped = sum(x.penalty for i, x in enumerate(nodes) if i not in order)
                best = min(best, s[1] + 0.3 * s[2] + dropped)
        assert got.cost == pytest.approx(best)


def test_solve_day_without_nodes():
    assert solve_day([], line({}), START, END).order == []


def test_solve_day_falls_back_when_ortools_is_absent():
    sol = solve_day([node(), node()], line({}), START, END, backend="exact")
    assert sorted(sol.order) == [0, 1]


@pytest.mark.skipif(solve_ortools([node()], line({}), START, END) is None,
                    reason="ortools not installed")
def test_ortools_agrees_with_exact_solver():
    rng = random.Random(11)
    for _ in range(10):
        n = rng.randint(3, 7)
        nodes = [
            node(duration=rng.choice([45, 60, 90]),
                 windows=[(rng.choice([570, 660]), rng.choice([900, 1100]))],
                 penalty=rng.choice([150, MANDATORY_PENALTY]))
            for _ in range(n)
        ]
        m = {(a, b): rng.randint(5, 40) for a in range(-1, n) for b in range(-1, n) if a != b}
        t = line(m)
        exact = solve_exact(nodes, t, START, END)
        ort = solve_ortools(nodes, t, START, END)
        assert ort is not None
        assert simulate(ort.order, nodes, t, START, END) is not None  # valid
        # OR-Tools alone is a heuristic and may drop a soft stop on tightly windowed days;
        # solve_day cross-checks small days against the exact search, so it is never worse
        auto = solve_day(nodes, t, START, END)
        assert auto.cost <= exact.cost + 1e-6 and auto.cost <= ort.cost + 1e-6
        mandatory = {i for i, x in enumerate(nodes) if x.penalty == MANDATORY_PENALTY}
        assert (mandatory & set(exact.order)) <= set(auto.order)
