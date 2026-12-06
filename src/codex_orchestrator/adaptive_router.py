"""Conservative, explainable routing from an explicitly supplied project brief."""

import re
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator

from codex_orchestrator.session import SessionData

Complexity = Literal["simple", "medium", "complex"]
LEVELS = ("simple", "medium", "complex")


class RoutedScope(SessionData):
    goal: str = Field(min_length=1, max_length=4000)
    requirements: list[str] = Field(default_factory=list, max_length=20)
    files: list[str] = Field(default_factory=list, max_length=20)
    checks: list[str] = Field(default_factory=list, max_length=20)
    requested: Complexity | None = None
    testing: Literal["testbridge", "worker-evidence"] = "testbridge"

    @field_validator("goal")
    @classmethod
    def nonblank_goal(cls, value):
        if not value.strip():
            raise ValueError("Supply a nonblank goal.")
        return value.strip()

    @field_validator("requirements", "files", "checks")
    @classmethod
    def bounded_items(cls, values):
        if any(not value.strip() or len(value) > 4000 for value in values):
            raise ValueError("Every scope item must contain 1–4000 characters.")
        return list(dict.fromkeys(value.strip() for value in values))


class RouteDecision(SessionData):
    complexity: Complexity
    reasons: list[str]


def assess(scope: RoutedScope, project: Path) -> RouteDecision:
    from codex_orchestrator.context_files import is_private_path, sensitive_text
    from codex_orchestrator.design_validation import project_path

    text = " ".join([scope.goal, *scope.requirements]).casefold()
    if sensitive_text(text) or any(sensitive_text(item) for item in scope.checks + scope.files):
        raise ValueError("Remove credentials from the project brief and checks.")
    for name in scope.files:
        path = project_path(project, name)
        if path.is_dir() or is_private_path(Path(name)):
            raise ValueError("Specify exact non-private owned files, not directories.")
    risk = re.search(
        r"\b(authentication|authorization|payment|migration|distributed|concurrency|deploy|"
        r"production|microservices|multiple services|security-sensitive)\b",
        text,
    )
    components = sum(
        bool(re.search(rf"\b{word}\b", text))
        for word in (
            "frontend",
            "backend",
            "database",
        )
    )
    integrated = bool(
        re.search(
            r"\b(api|http|network|database|website|web app|frontend|backend|"
            r"integration|external|public source)\b",
            text,
        )
    )
    requirements = scope.requirements or [scope.goal]
    if risk or components >= 2 or len(requirements) > 4 or len(scope.files) > 6:
        complexity, reasons = "complex", ["Multiple concerns, larger scope, or higher-risk change."]
    elif (
        scope.files
        and len(scope.files) <= 3
        and scope.checks
        and not integrated
        and len(requirements) <= 2
        and len(scope.goal) <= 500
    ):
        complexity, reasons = "simple", ["Explicit small file scope and acceptance checks."]
    else:
        complexity, reasons = "medium", ["Some choices or integration need a bounded plan."]
    if scope.requested and LEVELS.index(scope.requested) > LEVELS.index(complexity):
        complexity = scope.requested
        reasons.append("User requested a more careful route.")
    elif scope.requested and LEVELS.index(scope.requested) < LEVELS.index(complexity):
        reasons.append("Requested lower route would exceed its safe scope; kept recommendation.")
    # Explicit declarations are hints, not proof; the medium planner can escalate.
    return RouteDecision(complexity=complexity, reasons=reasons)
