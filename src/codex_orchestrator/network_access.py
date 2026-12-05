"""Revision-bound, explicit approval for local public-source evidence checks."""

from pathlib import Path
from time import time

from pydantic import Field

from codex_orchestrator.coordination_store import design_fingerprint
from codex_orchestrator.design_models import DesignSession
from codex_orchestrator.network_contract import MAX_SOURCES, declared_sources, validate_public_url
from codex_orchestrator.network_probe import SourceObservation, observe
from codex_orchestrator.session import SessionData

MAX_EVIDENCE_AGE = 24 * 60 * 60


class SourceApproval(SessionData):
    revision: str
    task_id: str
    urls: list[str]
    approved_at: float = Field(default_factory=time)


class NetworkSettings(SessionData):
    approvals: dict[str, SourceApproval] = Field(default_factory=dict)


class SourceReceipt(SessionData):
    approval: SourceApproval
    observations: list[SourceObservation]


class EvidenceSettings(SessionData):
    receipts: dict[str, SourceReceipt] = Field(default_factory=dict)


def settings_path(path: Path) -> Path:
    return path.with_suffix(".network-access.json")


def evidence_path(path: Path) -> Path:
    return path.with_suffix(".network-evidence.json")


def load_evidence(path: Path) -> EvidenceSettings:
    file = evidence_path(path)
    return EvidenceSettings.load(file) if file.exists() else EvidenceSettings()


def load(path: Path) -> NetworkSettings:
    file = settings_path(path)
    return NetworkSettings.load(file) if file.exists() else NetworkSettings()


def task_for(state, task_id):
    if state.phase != "approved" or state.approved_revision != len(state.revisions):
        raise ValueError("Approve the technical design before authorizing public sources.")
    task = next((task for task in state.revisions[-1].design.tasks if task.id == task_id), None)
    if task is None:
        raise ValueError("Unknown task in the approved design.")
    return task


def sources_for(state, task_id, urls=()):
    declared = declared_sources(task_for(state, task_id))
    supplied = tuple(dict.fromkeys(validate_public_url(url) for url in urls))
    if declared and supplied and set(supplied) != set(declared):
        raise ValueError("Approve exactly the declared sources or revise the plan.")
    selected = declared or supplied
    if not selected or len(selected) > MAX_SOURCES:
        raise ValueError(f"Select between 1 and {MAX_SOURCES} exact public source URLs.")
    return selected


def approval_for(state, path, task_id):
    saved = load(path).approvals.get(task_id)
    if saved is None or saved.revision != design_fingerprint(state):
        return None
    if saved.task_id != task_id or tuple(saved.urls) != sources_for(state, task_id, saved.urls):
        raise ValueError("Public source approval does not match the current assignment.")
    return saved


def approve(path, task_id, urls, *, confirmed=False, expected_revision=None):
    from codex_orchestrator import git_service
    from codex_orchestrator.cycle_manager import require_active
    from codex_orchestrator.design import check_source

    if not confirmed or expected_revision is None:
        raise ValueError("Explicit approval of the displayed task, revision and URLs is required.")
    state = DesignSession.load(path)
    with git_service.writer(Path(state.project)):
        state = DesignSession.load(path)
        check_source(state)
        require_active(Path(state.source_file))
        if design_fingerprint(state) != expected_revision:
            raise ValueError("Technical design changed; display and approve sources again.")
        selected = sources_for(state, task_id, urls)
        settings = load(path)
        approval = SourceApproval(revision=expected_revision, task_id=task_id, urls=list(selected))
        settings.approvals[task_id] = approval
        settings.save(settings_path(path))
        return approval


def check(path, task_id):
    """Explicit local preflight; record failures instead of spending a model turn."""
    from codex_orchestrator import git_service
    from codex_orchestrator.cycle_manager import require_active
    from codex_orchestrator.design import check_source

    state = DesignSession.load(path)
    with git_service.writer(Path(state.project)):
        state = DesignSession.load(path)
        check_source(state)
        require_active(Path(state.source_file))
        approval = approval_for(state, path, task_id)
        if approval is None:
            raise ValueError("Approve the task's exact public sources first.")
        settings = load_evidence(path)
        if settings.receipts.pop(task_id, None) is not None:
            settings.save(evidence_path(path))
        robots = {}
        observations = [observe(url, robots=robots) for url in approval.urls]
        receipt = SourceReceipt(approval=approval, observations=observations)
        settings.receipts[task_id] = receipt
        settings.save(evidence_path(path))
        return receipt


def evidence_for(state, path, task):
    """Read only; a failed, missing, stale or changed receipt blocks dispatch."""
    approval = approval_for(state, path, task.id)
    if approval is None:
        if declared_sources(task) or task.id in load(path).approvals:
            raise ValueError(
                f"Task {task.id} needs source approval: run orchestrator network approve."
            )
        return None
    receipt = load_evidence(path).receipts.get(task.id)
    if receipt is None or receipt.approval != approval:
        raise ValueError(f"Task {task.id} needs a current orchestrator network check.")
    if [item.url for item in receipt.observations] != approval.urls:
        raise ValueError("Source receipt does not cover the exact approved URLs.")
    for item in receipt.observations:
        if item.status != "observed":
            raise ValueError(f"Task {task.id} public source blocked: {item.note}")
        if (
            not item.sha256
            or item.excerpt is None
            or not approval.approved_at <= item.observed_at <= time()
        ):
            raise ValueError("Source receipt is incomplete or invalid.")
        if time() - item.observed_at > MAX_EVIDENCE_AGE:
            raise ValueError(f"Task {task.id} public evidence expired; run network check again.")
    return receipt
