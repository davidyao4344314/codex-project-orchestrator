"""Opt-in independent stage testing, bound to approved design and candidate bytes."""

import hashlib
import json
import sqlite3
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4

from pydantic import Field

from codex_orchestrator.coordination_store import design_fingerprint
from codex_orchestrator.design_models import DesignSession
from codex_orchestrator.session import SessionData
from testbridge import history
from testbridge.parser import ExecutionReport, validate_mapping
from testbridge.runner import validate_execution
from testbridge.workspace import export_snapshot


class TestBridgeReceipt(SessionData):
    run_id: str
    snapshot_digest: str
    report_digest: str


class StageBridge(SessionData):
    design_digest: str
    image: str
    checks: dict[str, str]
    timeout: int = 60
    mode: Literal["informational", "required"]
    receipt: TestBridgeReceipt | None = None


class BridgeSettings(SessionData):
    stages: dict[str, StageBridge] = Field(default_factory=dict)


def settings_path(path: Path) -> Path:
    return path.with_suffix(".testbridge.json")


def database_path(path: Path) -> Path:
    return path.with_suffix(".testbridge.sqlite3")


def load(path: Path) -> BridgeSettings:
    file = settings_path(path)
    return BridgeSettings.load(file) if file.exists() else BridgeSettings()


def current(state: DesignSession, path: Path, stage_id: str) -> StageBridge | None:
    settings = load(path)
    stage = settings.stages.get(stage_id)
    if stage and stage.design_digest != design_fingerprint(state):
        raise ValueError("TestBridge mapping belongs to an older design. Reconfigure the stage.")
    return stage


def configure(
    path: Path, stage_id: str, image: str, checks: dict[str, str], timeout: int, mode: str
) -> StageBridge:
    from codex_orchestrator import git_service
    from codex_orchestrator.design import check_source

    state = DesignSession.load(path)
    with git_service.writer(Path(state.project)):
        state = DesignSession.load(path)
        check_source(state)
        if state.phase != "approved":
            raise ValueError("Approve the technical design before mapping TestBridge checks.")
        stage = next((s for s in state.revisions[-1].design.stages if s.id == stage_id), None)
        if stage is None:
            raise ValueError("Unknown stage.")
        allowed = {f"G{i}" for i, _ in enumerate(stage.gate.agent_checks, 1)}
        if not checks or not set(checks) <= allowed:
            raise ValueError("Map existing stage gate IDs such as G1 to exact pytest node IDs.")
        if any("::" not in selector for selector in checks.values()):
            raise ValueError("Each gate needs an exact pytest node ID.")
        validate_mapping(checks)
        validate_execution(image, list(checks.values()), timeout)
        publication = git_service.publication_path(path)
        if (
            publication.exists()
            and git_service.GitPublication.load(publication).stage_id == stage_id
        ):
            raise ValueError("This stage has a publication receipt. Its test policy is frozen.")
        settings = load(path)
        policy = StageBridge(
            design_digest=design_fingerprint(state),
            image=image,
            checks=checks,
            timeout=timeout,
            mode=mode,
        )
        if existing := settings.stages.get(stage_id):
            if existing.model_dump(exclude={"receipt"}) == policy.model_dump(exclude={"receipt"}):
                return existing
        settings.stages[stage_id] = policy
        settings.save(settings_path(path))
        return policy


def owned_paths(state: DesignSession, stage_id: str) -> list[str]:
    return sorted(
        {
            name
            for task in state.revisions[-1].design.tasks
            if task.stage_id == stage_id
            for name in task.owned_paths
        }
    )


def snapshot_digest(state: DesignSession, stage_id: str) -> str:
    try:
        with TemporaryDirectory(prefix="testbridge-verify-") as folder:
            return export_snapshot(
                Path(state.project),
                Path(folder) / "snapshot",
                include_paths=owned_paths(state, stage_id),
            )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"Cannot verify TestBridge candidate snapshot: {exc}") from exc


def report_digest(report: ExecutionReport) -> str:
    return hashlib.sha256(report.model_dump_json().encode()).hexdigest()


def read_report(state: DesignSession, path: Path, policy: StageBridge) -> ExecutionReport:
    receipt = policy.receipt
    if receipt is None or not database_path(path).exists():
        raise ValueError("Independent TestBridge evidence is missing.")
    try:
        row = history.report(database_path(path), receipt.run_id)
        result = ExecutionReport.model_validate_json(row["report"])
        request = json.loads(row["request_json"])
    except (OSError, ValueError, sqlite3.Error) as exc:
        raise ValueError("Independent TestBridge report is unavailable or invalid.") from exc
    if (
        row["project"] != str(Path(state.project).resolve())
        or result.execution.run_id != receipt.run_id
        or result.execution.snapshot_digest != receipt.snapshot_digest
        or result.execution.image_id != policy.image
        or request["mapping"] != policy.checks
        or request["timeout"] != policy.timeout
        or report_digest(result) != receipt.report_digest
    ):
        raise ValueError("Independent TestBridge evidence changed or does not match the policy.")
    return result


def current_report(
    state: DesignSession, path: Path, stage_id: str, policy: StageBridge
) -> ExecutionReport | None:
    """Read a saved report only when it describes the current stage candidate."""
    if policy.receipt is None or policy.receipt.snapshot_digest != snapshot_digest(state, stage_id):
        return None
    return read_report(state, path, policy)


def run_stage(path: Path, stage_id: str, *, rerun=False) -> ExecutionReport | None:
    from codex_orchestrator import coordinator, git_service

    state = DesignSession.load(path)
    if current(state, path, stage_id) is None:
        return None
    if coordinator.stage_schedule(path, stage_id).status not in {
        "accepted",
        "awaiting_stage_acceptance",
    }:
        raise ValueError("Finish and verify worker tasks before independent stage testing.")
    with git_service.writer(Path(state.project)):
        state = DesignSession.load(path)
        policy = current(state, path, stage_id)
        if policy is None:
            return None
        from codex_orchestrator.stage_verification import check_stage_verification

        check_stage_verification(state, path, stage_id)
        digest = snapshot_digest(state, stage_id)
        if not rerun and policy.receipt and policy.receipt.snapshot_digest == digest:
            return read_report(state, path, policy)
        publication = git_service.publication_path(path)
        if (
            publication.exists()
            and git_service.GitPublication.load(publication).stage_id == stage_id
        ):
            raise ValueError(
                "This stage has a publication receipt. Its independent evidence is frozen."
            )
        identity = [str(path.resolve()), stage_id, digest, policy.model_dump(exclude={"receipt"})]
        request_id = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        if rerun:
            request_id += "-" + uuid4().hex
        try:
            result = history.run(
                database_path(path),
                Path(state.project),
                policy.image,
                list(policy.checks.values()),
                policy.timeout,
                policy.checks,
                request_id=request_id,
                include_paths=owned_paths(state, stage_id),
                expected_digest=digest,
            )
        except (OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
            raise ValueError(f"Independent TestBridge execution failed: {exc}") from exc
        policy.receipt = TestBridgeReceipt(
            run_id=result.execution.run_id,
            snapshot_digest=digest,
            report_digest=report_digest(result),
        )
        settings = load(path)
        settings.stages[stage_id] = policy
        settings.save(settings_path(path))
        return result


def require_saved_pass(state: DesignSession, path: Path, stage_id: str) -> str | None:
    policy = current(state, path, stage_id)
    if policy is None or policy.mode != "required":
        return None
    result = read_report(state, path, policy)
    if result.status != "passed" or not result.diagnosis:
        raise ValueError(f"Required TestBridge verification did not pass ({result.status}).")
    outcomes = {check.id: check.outcome for check in result.diagnosis.observations.checks}
    if any(outcomes.get(check_id) != "passed" for check_id in policy.checks):
        raise ValueError("Required TestBridge checks are missing or did not pass.")
    return policy.receipt.report_digest


def require_pass(state: DesignSession, path: Path, stage_id: str) -> str | None:
    digest = require_saved_pass(state, path, stage_id)
    if digest is not None:
        policy = current(state, path, stage_id)
        if policy.receipt.snapshot_digest != snapshot_digest(state, stage_id):
            raise ValueError(
                "Independent TestBridge evidence is stale. Test the current candidate."
            )
    return digest


def summary(result: ExecutionReport) -> dict:
    return {
        "run_id": result.execution.run_id,
        "status": result.status,
        "counts": result.counts,
        "snapshot_digest": result.execution.snapshot_digest,
        "failed_tests": [
            {"node_id": test.node_id, "outcome": test.outcome, "message": test.message[:500]}
            for test in result.tests
            if test.outcome in {"failed", "error"}
        ][:20],
        "diagnostics": result.diagnostics[:10],
        "findings": [item.model_dump() for item in result.diagnosis.findings]
        if result.diagnosis
        else [],
    }
