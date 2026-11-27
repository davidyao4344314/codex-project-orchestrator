"""Deterministic performance analysis and optional user-measured baseline comparison."""


def analyze(report, *, baseline_tokens=None, baseline_seconds=None):
    total = report["total"]
    tasks = report["by_task"]
    roles = report["by_role"]

    def rank(groups, metric):
        rows = []
        for name, data in groups.items():
            tokens = data["token_totals"]["total_tokens"]
            seconds = data["elapsed_seconds"]
            covered = data["token_coverage_turns"]["total_tokens"]
            if metric == "tokens" and tokens is None:
                continue
            rows.append(
                {
                    "name": name,
                    "tokens": tokens,
                    "seconds": seconds,
                    "complete_usage_turns": covered,
                    "attempts": data["attempts"],
                }
            )
        return sorted(rows, key=lambda row: (-row[metric], row["name"]))

    observed = total["token_totals"]["total_tokens"]
    coverage = total["token_coverage_turns"]["total_tokens"]
    comparison = {}
    if baseline_tokens is not None:
        comparison["tokens"] = {
            "baseline": baseline_tokens,
            "orchestrator": observed,
            "difference": (
                observed - baseline_tokens
                if observed is not None and coverage == total["attempts"]
                else None
            ),
        }
    if baseline_seconds is not None:
        comparison["seconds"] = {
            "baseline": baseline_seconds,
            "orchestrator": total["elapsed_seconds"],
            "difference": (
                round(total["elapsed_seconds"] - baseline_seconds, 2)
                if total["attempts"] and total["elapsed_coverage_turns"] == total["attempts"]
                else None
            ),
        }
    return {
        "note": (
            "Local observed managed turns only; rankings are not proof of wasted tokens. "
            "Durations sum turn time, not end-to-end wall clock. Baselines must cover "
            "equivalent work, tests and timing boundaries."
        ),
        "tasks_by_tokens": rank(tasks, "tokens"),
        "tasks_by_seconds": rank(tasks, "seconds"),
        "roles_by_tokens": rank(roles, "tokens"),
        "roles_by_seconds": rank(roles, "seconds"),
        "repeated_tasks": {
            name: data["attempts"] for name, data in tasks.items() if data["attempts"] > 1
        },
        "noncompleted_attempts": {
            name: data["statuses"]
            for name, data in roles.items()
            if data["statuses"]["completed"] < data["attempts"]
        },
        "usage_coverage": {"complete": coverage, "attempts": total["attempts"]},
        "baseline_comparison": comparison,
    }
