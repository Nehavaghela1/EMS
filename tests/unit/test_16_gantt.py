import uuid

from app.modules.projects.gantt_service import (
    compute_critical_path_and_slack,
    detect_dependency_cycle,
)


def test_detect_dependency_cycle():
    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    # Self-loop
    assert detect_dependency_cycle([], a, a) is not None
    # No cycle: A -> B -> C
    edges = [(a, b), (b, c)]
    assert detect_dependency_cycle(edges, a, c) is None
    # Cycle: C -> A
    cycle = detect_dependency_cycle(edges, c, a)
    assert cycle is not None
    assert a in cycle and b in cycle and c in cycle


def test_critical_path_and_slack():
    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    # A (5d) -> C (3d) = 8d; B (2d) -> C (3d) = 5d (B has 3d slack)
    durations = {a: 5, b: 2, c: 3}
    edges = [(a, c, 0), (b, c, 0)]
    slack, critical = compute_critical_path_and_slack(durations, edges)
    assert slack[a] == 0
    assert slack[c] == 0
    assert slack[b] == 3
    assert set(critical) == {a, c}
