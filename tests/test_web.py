import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest

from codex_orchestrator import web
from codex_orchestrator.design_models import DesignRevision, DesignSession, TechnicalDesign
from codex_orchestrator.session import PlanningSession


def button(app, label):
    return next(item for item in app.button if item.label == label)


def text_input(app, label):
    return next(item for item in app.text_input if item.label == label)


def test_usage_comparison_without_baseline(approved_session, monkeypatch):
    source_path, _ = approved_session
    monkeypatch.setenv("ORCHESTRATOR_PLANS", str(source_path.parent))
    app = AppTest.from_file(web.__file__, default_timeout=10).run()
    button(app, "sample · approved").click().run()
    app.radio[0].set_value("Usage comparison").run()
    assert not app.exception
    assert [metric.value for metric in app.metric] == ["Unknown", "Unknown"]
    assert any("no baseline is assumed" in notice.value for notice in app.info)
    assert any("No recorded token measurements" in notice.value for notice in app.info)


def test_usage_comparison_displays_recorded_counts(approved_session, monkeypatch):
    from io import BytesIO

    from codex_orchestrator.session_manager import begin_turn

    source_path, _ = approved_session
    turn = begin_turn(source_path, source_path.parent, "requirements", None, "test-boundary")
    turn.prepare("test prompt")
    turn.events.observe(
        {
            "type": "turn.completed",
            "usage": {"input_tokens": 100, "cached_input_tokens": 50, "output_tokens": 20},
        }
    )
    turn.finish("completed")
    uploaded = BytesIO(b'{"type":"turn.completed","usage":{"input_tokens":40,"output_tokens":10}}')
    monkeypatch.setattr("streamlit.file_uploader", lambda *args, **kwargs: uploaded)
    monkeypatch.setenv("ORCHESTRATOR_PLANS", str(source_path.parent))
    app = AppTest.from_file(web.__file__, default_timeout=10).run()
    button(app, "sample · approved").click().run()
    app.radio[0].set_value("Usage comparison").run()
    assert not app.exception
    assert [metric.value for metric in app.metric] == ["120", "50"]
    assert len(app.get("vega_lite_chart")) == 1


def test_comparison_chart_preserves_unknown_and_zero():
    from codex_orchestrator.usage_view import comparison_rows

    managed = {"token_totals": {"input_tokens": None, "cached_input_tokens": 0}}
    direct = {"token_totals": {"total_tokens": 500}}
    assert comparison_rows(managed, direct) == [
        {"Run": "Orchestrator", "Counter": "Cached input", "Tokens": 0},
        {"Run": "Regular Codex", "Counter": "Total", "Tokens": 500},
    ]


@pytest.mark.parametrize(
    "sample_button, project_name",
    [("Try sample project", "Reading list"), ("Try worker test project", "Worker smoke")],
)
def test_sample_project_prefills_a_separate_starter(
    tmp_path, monkeypatch, sample_button, project_name
):
    monkeypatch.setenv("ORCHESTRATOR_PLANS", str(tmp_path / "plans"))
    app = AppTest.from_file(web.__file__, default_timeout=10).run()
    assert not app.exception
    button(app, sample_button).click().run()
    assert not app.exception
    assert text_input(app, "Project name").value == project_name
    project = text_input(app, "Local project folder").value
    from pathlib import Path

    assert Path(project).is_relative_to(tmp_path)
    assert (Path(project) / ".git").is_dir()
    assert "SQLite" in app.text_area[0].value
    button(app, "Create planning session").click().run()
    assert not app.exception
    paths = list((tmp_path / "plans").glob("session-*.json"))
    assert len(paths) == 1
    assert PlanningSession.load(paths[0]).project == project


def test_browser_requirements_to_approved_design(
    tmp_path, monkeypatch, approved_session, technical_payload
):
    source_path, source = approved_session
    monkeypatch.setenv("ORCHESTRATOR_PLANS", str(tmp_path / "plans"))

    def intake(session, path):
        session.brief = source.brief
        session.phase = "planning"
        session.save(path)

    def plan(session, path):
        session.revisions = [source.revisions[0]]
        session.phase = "review"
        session.save(path)

    def design(state, path, timeout):
        import copy

        review_task = copy.deepcopy(technical_payload["tasks"][0])
        review_task.update(
            id="verify",
            title="Review counter",
            owned_paths=[],
            depends_on=["implement"],
            workstream="integration",
        )
        technical_payload["tasks"].append(review_task)
        state.revisions = [
            DesignRevision(
                design=TechnicalDesign.model_validate(technical_payload),
                agent_models={"developer": None},
                elapsed_seconds=1,
                reported_model="test-architect",
            )
        ]
        state.phase = "review"
        state.save(path)

    monkeypatch.setattr("codex_orchestrator.interactive.collect_brief", intake)
    monkeypatch.setattr("codex_orchestrator.interactive.generate_plan", plan)
    monkeypatch.setattr("codex_orchestrator.design.generate_design", design)
    app = AppTest.from_file(web.__file__, default_timeout=10).run()
    text_input(app, "Project name").set_value("Counter")
    text_input(app, "Local project folder").set_value(str(source_path.parent))
    app.text_area[0].set_value("Build a recursion counter")
    button(app, "Create planning session").click().run()
    assert not app.exception
    app.radio[0].set_value("Technical design").run()
    assert "Approve your Stage 1" in app.info[0].value
    app.radio[0].set_value("Requirements").run()
    button(app, "Continue with Codex").click().run()
    assert not app.exception
    button(app, "Approve requirements and plan").click().run()
    assert not app.exception
    app.radio[0].set_value("Technical design").run()
    button(app, "Create technical design").click().run()
    assert not app.exception
    assert any("Verification gate" in item.value for item in app.markdown)
    button(app, "Approve technical design").click().run()
    assert not app.exception
    output = next((tmp_path / "plans").glob("*.design.json"))
    assert DesignSession.load(output).phase == "approved"
    app.radio[0].set_value("Dashboard").run()
    assert not app.exception
    assert {"Frontend", "Backend", "Database"} <= {h.value for h in app.subheader}
    assert any("Start an approved assignment" in info.value for info in app.info)
    target = next(b for b in app.button if b.key == f"open_{output.name}_verify")
    target.click().run()
    assert not app.exception
    assert app.radio[0].value == "Agent workspace"
    assignment = next(s for s in app.selectbox if s.label == "Assignment")
    assert assignment.value == "verify"
    assert "Project overview" not in {h.value for h in app.subheader}
    assert any(b.label == "Start implementation" for b in app.button)
    button(app, "Back to dashboard").click().run()
    assert not app.exception
    assert app.radio[0].value == "Dashboard"
    app.radio[0].set_value("Technical design").run()
    assert not app.exception
    text_input(app, "Python developer model").set_value("another-model")
    button(app, "Save model allocations").click().run()
    assert not app.exception
    saved = DesignSession.load(output)
    assert saved.phase == "review"
    assert saved.approved_revision is None
    assert saved.revisions[-1].agent_models == {"developer": "another-model"}
