"""Opt-in cycle token limits based on already observed local turn receipts."""

import logging
from pathlib import Path

from pydantic import Field

from codex_orchestrator.cycle_store import find_history
from codex_orchestrator.session import SessionData


class TokenBudget(SessionData):
    limit: int = Field(gt=0)


def budget_path(checkpoint: Path) -> Path | None:
    source = checkpoint.resolve()
    if source.name.endswith(".design.json"):
        source = source.with_name(source.name.removesuffix(".design.json") + ".json")
    found = find_history(source)
    if not found:
        return None
    cycle = next(c for c in found[1].cycles if source.name in c.session_names())
    original = (
        cycle.archived_deliveries[0].session_name
        if cycle.archived_deliveries
        else cycle.session_name
    )
    return source.with_name(original).with_suffix(".token-budget.json")


def configure(source: Path, limit: int) -> None:
    path = budget_path(source)
    if path is None:
        raise ValueError("Register this project cycle before setting a token budget.")
    if limit < 0:
        raise ValueError("Token budget must be zero (disabled) or positive.")
    if limit == 0:
        path.unlink(missing_ok=True)
    else:
        TokenBudget(limit=limit).save(path)


def allocate_remaining(source: Path, remaining_tokens: int, percent: int = 50) -> int:
    """Allocate a share of a user-measured remaining local token allowance."""
    from codex_orchestrator.usage_report import usage_report

    share = remaining_tokens * percent // 100
    if not 1 <= percent <= 100 or share <= 0:
        raise ValueError(
            "Supply a positive remaining allowance and percentage yielding at least one token."
        )
    tokens = usage_report(source)["total"]["token_totals"]
    observed = (tokens["input_tokens"] or 0) + (tokens["output_tokens"] or 0)
    configure(source, observed + share)
    return share


def status(source: Path):
    path = budget_path(source)
    if path is None or not path.exists():
        return None
    from codex_orchestrator.usage_report import usage_report

    budget = TokenBudget.load(path)
    if source.name.endswith(".design.json"):
        source = source.with_name(source.name.removesuffix(".design.json") + ".json")
    total = usage_report(source)["total"]
    tokens = total["token_totals"]
    # Known partial input/output counts are also a lower bound.
    observed = (tokens["input_tokens"] or 0) + (tokens["output_tokens"] or 0)
    return {
        "limit": budget.limit,
        "observed_tokens": observed,
        "remaining_observed": max(0, budget.limit - observed),
        "coverage": total["token_coverage_turns"]["total_tokens"],
        "attempts": total["attempts"],
        "warning": observed * 5 >= budget.limit * 4,
        "exhausted": observed >= budget.limit,
    }


def describe(state) -> str:
    if state is None:
        return "Token budget: disabled"
    return (
        f"Token budget: {state['observed_tokens']:,}/{state['limit']:,} observed "
        f"({state['coverage']}/{state['attempts']} turns with complete usage)"
        + (
            " — exhausted"
            if state["exhausted"]
            else " — approaching limit"
            if state["warning"]
            else ""
        )
        + (
            " — incomplete usage; observed total is a lower bound"
            if state["coverage"] < state["attempts"]
            else ""
        )
    )


def require_available(checkpoint: Path, *, warn=True) -> None:
    state = status(checkpoint)
    if state and state["exhausted"]:
        raise ValueError(
            describe(state)
            + ". No new Codex turn started. Raise or disable the cycle budget to continue."
        )
    if warn and state and (state["warning"] or state["coverage"] < state["attempts"]):
        logging.getLogger(__name__).warning("%s", describe(state))
