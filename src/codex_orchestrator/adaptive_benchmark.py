"""Read-only comparison of independently recorded workloads; never start a model."""

from datetime import UTC, datetime
from pathlib import Path

from pydantic import Field, model_validator

from codex_orchestrator.cycle_store import find_history
from codex_orchestrator.direct_usage import MAX_LOG_BYTES, direct_usage
from codex_orchestrator.session import SessionData
from codex_orchestrator.usage_report import usage_report


class AcceptanceObservation(SessionData):
    starting_tree: str = Field(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
    suite_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    passed: int = Field(ge=0)
    failed: int = Field(ge=0)
    skipped: int = Field(ge=0)
    wall_seconds: float = Field(ge=0)
    interventions: int = Field(ge=0)


class AcceptanceComparison(SessionData):
    v2: AcceptanceObservation
    v1: AcceptanceObservation | None = None
    direct: AcceptanceObservation | None = None


class ReportedUsage(SessionData):
    """Explicitly reported counters, not independently verified log evidence."""

    cached_input: int = Field(ge=0, strict=True)
    uncached_input: int = Field(ge=0, strict=True)
    output: int = Field(ge=0, strict=True)
    total: int = Field(ge=0, strict=True)

    @model_validator(mode="after")
    def check_total(self):
        if self.total != self.cached_input + self.uncached_input + self.output:
            raise ValueError("Reported total must equal cached input + uncached input + output.")
        return self


class ReportedBaseline(SessionData):
    build_and_test: ReportedUsage
    packaging: ReportedUsage | None = None


def reported_baseline(path: Path):
    with path.open("rb") as stream:
        raw = stream.read(16385)
    if len(raw) > 16384:
        raise ValueError("Reported baseline document exceeds 16 KiB.")
    baseline = ReportedBaseline.model_validate_json(raw)
    phases = baseline.model_dump(exclude_none=True)
    return {
        "provenance": "User-reported counters; no original log verified.",
        "phases": phases,
        "total_tokens": sum(phase["total"] for phase in phases.values()),
        "build_and_test_tokens": baseline.build_and_test.total,
    }


def managed_metrics(source):
    report = usage_report(source)
    total = report["total"]
    found = find_history(source)
    cycle = (
        next((c for c in found[1].cycles if source.name in c.session_names()), None)
        if found
        else None
    )
    wall = (
        ((cycle.completed_at or datetime.now(UTC)) - cycle.started_at).total_seconds()
        if cycle
        else None
    )
    return {
        "goal": cycle.goal if cycle else None,
        "cycle_completed": cycle.status == "completed" if cycle else None,
        "elapsed_cycle_seconds": round(wall, 2) if wall is not None else None,
        "model_execution_seconds": total["elapsed_seconds"],
        "model_time_coverage": total["elapsed_coverage_turns"],
        "attempts": total["attempts"],
        "statuses": total["statuses"],
        "token_totals": total["token_totals"],
        "token_coverage": total["token_coverage_turns"],
        "recorded_feedback_rounds": len(cycle.feedback_rounds) if cycle else None,
        "recorded_commits": len(cycle.commits) if cycle else None,
    }


def benchmark(
    source: Path,
    *,
    v1_source=None,
    direct_log=None,
    direct_summary=None,
    same_workload=False,
    acceptance_file=None,
):
    from codex_orchestrator.adaptive_plan import load

    source = source.resolve()
    if direct_log and direct_summary:
        raise ValueError("Choose either an original direct log or a reported summary, not both.")
    result = {"v2": managed_metrics(source), "route": load(source).decision.complexity}
    if v1_source:
        result["v1"] = managed_metrics(v1_source.resolve())
    if direct_log:
        with direct_log.open("rb") as stream:
            data = stream.read(MAX_LOG_BYTES + 1)
        result["direct"] = direct_usage(data)
    if direct_summary:
        result["direct_reported"] = reported_baseline(direct_summary)
        total = result["v2"]["token_totals"]["total_tokens"]
        coverage = result["v2"]["token_coverage"]["total_tokens"]
        if total is not None and coverage == result["v2"]["attempts"]:
            comparison = {}
            for key in ("total_tokens", "build_and_test_tokens"):
                value = result["direct_reported"][key]
                comparison[key] = {
                    "difference": total - value,
                    "percent_difference": round(100 * (total - value) / value, 2)
                    if value
                    else None,
                }
            result["reported_counter_comparison"] = comparison
    result["same_workload_attested"] = same_workload
    if acceptance_file:
        with acceptance_file.open("rb") as stream:
            raw = stream.read(16385)
        if len(raw) > 16384:
            raise ValueError("Acceptance comparison document exceeds 16 KiB.")
        accepted = AcceptanceComparison.model_validate_json(raw)
        records = accepted.model_dump(exclude_none=True)
        result["acceptance_observations"] = records
        result["acceptance_comparable"] = (
            same_workload
            and len(records) > 1
            and all(
                item["passed"] + item["failed"] + item["skipped"] > 0 for item in records.values()
            )
            and len(
                {
                    (
                        item["starting_tree"],
                        item["suite_sha256"],
                        item["passed"] + item["failed"] + item["skipped"],
                    )
                    for item in records.values()
                }
            )
            == 1
        )
        result["acceptance_note"] = (
            "User-supplied independent test observations; not run by this command."
        )
    result["v1_goal_matches"] = (
        result["v2"]["goal"] == result["v1"]["goal"] if "v1" in result else None
    )
    if result["v1_goal_matches"] is False and "v1" in result.get("acceptance_observations", {}):
        result["acceptance_comparable"] = False
    result["note"] = (
        "Observed counters, not billing. Cycle elapsed time includes pauses; model time is summed. "
        "Feedback rounds are not all human interventions. Direct logs do not certify completion, "
        "wall time or quality. No winner inferred: compare identical starting tree, prompt, "
        "model settings and independently authored acceptance suite; record actual outcomes. "
        "Do not compare partial coverage as if it were a complete run."
    )
    # Avoid exposing project goals in exported metrics (they may contain private details).
    for key in ("v1", "v2"):
        if key in result:
            result[key].pop("goal", None)
    return result
