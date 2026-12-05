import pytest

from codex_orchestrator import adaptive_plan, adaptive_testing, design, feature_delivery
from codex_orchestrator.adaptive_router import RoutedScope


def test_default_v2_requires_independent_tests_before_dispatch(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    source = adaptive_plan.create(
        project,
        tmp_path / "plans",
        RoutedScope(
            goal="Implement counter",
            files=["counter.py"],
            checks=["Run tests"],
        ),
    )
    state, path = adaptive_plan.prepare(source)
    design.approve_design(state, path)
    monkeypatch.setattr(
        feature_delivery.coordinator, "run_next", lambda *a, **kw: pytest.fail("Dispatched")
    )
    with pytest.raises(ValueError, match="requires an independent TestBridge"):
        feature_delivery.deliver_feature(source, "S1", None)
    from codex_orchestrator import testbridge_adapter

    testbridge_adapter.configure(
        path, "S1", "sha256:" + "0" * 64, {"G1": "test_counter.py::test_count"}, 30, "required"
    )
    adaptive_testing.require_configured(state, path, "S1")


def test_worker_evidence_is_an_explicit_alternative(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    source = adaptive_plan.create(
        project,
        tmp_path / "plans",
        RoutedScope(
            goal="Implement counter",
            files=["counter.py"],
            checks=["Run tests"],
            testing="worker-evidence",
        ),
    )
    state, path = adaptive_plan.prepare(source)
    design.approve_design(state, path)
    adaptive_testing.require_configured(state, path, "S1")
