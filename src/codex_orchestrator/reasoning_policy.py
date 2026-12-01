"""Default reasoning effort by responsibility for the Sol/Astra model families."""

import re


def effort_for(role: str, model: str | None, *, complex_task: bool = False) -> str | None:
    if not model or not re.fullmatch(r"gpt-\d+(?:\.\d+)*-(sol|astra)", model):
        return None
    return {
        "requirements": "low",
        "organizer": "low",
        "planner": "medium",
        "architect": "high" if complex_task else "medium",
        "implementation": "high" if complex_task else "medium",
        "reviewer": "high",
        "whole-codebase-review": "ultra",
    }.get(role)
