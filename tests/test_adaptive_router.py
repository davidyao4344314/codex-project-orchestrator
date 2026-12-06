import pytest

from codex_orchestrator.adaptive_router import RoutedScope, assess


def test_small_explicit_change_needs_no_architect(tmp_path):
    scope = RoutedScope(goal="Add a counter", files=["counter.py"], checks=["python -m pytest -q"])
    assert assess(scope, tmp_path).complexity == "simple"


def test_unbounded_scope_needs_planning(tmp_path):
    assert assess(RoutedScope(goal="Build a counter"), tmp_path).complexity == "medium"


def test_complexity_cannot_be_forced_down(tmp_path):
    scope = RoutedScope(goal="Build a frontend and backend and database", requested="simple")
    assert assess(scope, tmp_path).complexity == "complex"


def test_user_can_raise_route(tmp_path):
    scope = RoutedScope(goal="Add a counter", requested="complex")
    assert assess(scope, tmp_path).complexity == "complex"


@pytest.mark.parametrize(
    ("goal", "files", "expected"),
    [
        (
            "Add a CSV export to a local notes utility",
            ["export.py", "tests/test_export.py"],
            "simple",
        ),
        ("Build a local internship finder web app with a public source", [], "medium"),
        ("Add a read-only HTTP endpoint to a local catalog", ["app.py"], "medium"),
        ("Perform database migration for an expense tracker", ["schema.py"], "complex"),
    ],
)
def test_representative_software_projects(tmp_path, goal, files, expected):
    scope = RoutedScope(goal=goal, files=files, checks=["Run offline fixture tests"])
    decision = assess(scope, tmp_path)
    assert decision.complexity == expected
    assert decision.reasons
