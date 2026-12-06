"""Require a declared independent test policy for V2 publication paths."""

from pathlib import Path

from codex_orchestrator.adaptive_plan import TEST_POLICY_PREFIX, load, policy_path


def require_configured(state, path, stage):
    source = Path(state.source_file)
    markers = [
        item.removeprefix(TEST_POLICY_PREFIX)
        for item in state.source.brief.constraints
        if item.startswith(TEST_POLICY_PREFIX)
    ]
    if not policy_path(source).exists():
        if markers:
            raise ValueError(
                "V2 testing policy checkpoint is missing; restore the approved policy."
            )
        return
    adaptive = load(source)
    if markers != [adaptive.scope.testing]:
        raise ValueError("V2 testing policy differs from the approved brief; do not dispatch.")
    if adaptive.scope.testing == "worker-evidence":
        return
    from codex_orchestrator import testbridge_adapter

    configured = testbridge_adapter.current(state, path, stage)
    if configured is None or configured.mode != "required" or not configured.checks:
        raise ValueError(
            f"V2 stage {stage} requires an independent TestBridge mapping. "
            f"Use orchestrator cycle testbridge '{source}' --stage {stage} "
            "--image IMAGE --check G1=tests/file.py::test_name --required. "
            "No model call started."
        )
