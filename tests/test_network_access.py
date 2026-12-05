import pytest
from test_execution import design as design
from typer.testing import CliRunner

from codex_orchestrator import network_access
from codex_orchestrator.cli import app
from codex_orchestrator.coordination_store import design_fingerprint

URL = "https://careers.example.com/jobs/"


def test_approval_is_explicit_and_revision_bound(design):
    state, path = design
    state.phase, state.approved_revision = "approved", 1
    state.save(path)
    revision = design_fingerprint(state)
    with pytest.raises(ValueError, match="Explicit approval"):
        network_access.approve(path, "implement", [URL])
    saved = network_access.approve(
        path, "implement", [URL], confirmed=True, expected_revision=revision
    )
    assert network_access.approval_for(state, path, "implement") == saved
    state.revisions[-1].design.overview += " Changed"
    assert network_access.approval_for(state, path, "implement") is None


def test_cli_rejection_saves_nothing(design):
    state, path = design
    state.phase, state.approved_revision = "approved", 1
    state.save(path)
    result = CliRunner().invoke(
        app, ["network", "approve", state.source_file, "implement", "--url", URL], input="n\n"
    )
    assert result.exit_code == 0, result.output
    assert not network_access.settings_path(path).exists()
