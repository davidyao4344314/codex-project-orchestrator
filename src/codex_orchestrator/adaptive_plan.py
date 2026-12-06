"""V2 entry point: use the supplied goal directly, with existing approval contracts."""

import json
from pathlib import Path

from codex_orchestrator import cycle_manager
from codex_orchestrator.adaptive_router import RouteDecision, RoutedScope, assess
from codex_orchestrator.design_models import DesignRevision, DesignSession, TechnicalDesign
from codex_orchestrator.session import Brief, PlanningRoute, PlanningSession, SessionData

TEST_POLICY_PREFIX = "V2 testing policy: "


class AdaptivePolicy(SessionData):
    project: str
    scope: RoutedScope
    decision: RouteDecision


def policy_path(source):
    return source.with_suffix(".adaptive.json")


def load(source):
    return AdaptivePolicy.load(policy_path(source))


def create(project, directory, scope):
    project = project.resolve()
    decision = assess(scope, project)
    route = PlanningRoute.COMPACT if decision.complexity == "medium" else PlanningRoute.OUTLINE
    source = cycle_manager.create_project(project, scope.goal, directory.resolve(), route=route)
    initialize(source, scope, decision)
    return source


def start_next(source, scope):
    project = Path(PlanningSession.load(source).project)
    decision = assess(scope, project)
    next_source = cycle_manager.start_next(source, scope.goal)
    initialize(next_source, scope, decision)
    return next_source


def initialize(source, scope, decision):
    route = PlanningRoute.COMPACT if decision.complexity == "medium" else PlanningRoute.OUTLINE
    session = PlanningSession.load(source)
    prior = json.loads(session.previous_cycle_context) if session.previous_cycle_context else {}
    requirements = scope.requirements or [scope.goal]
    session.brief = Brief(
        goal=scope.goal,
        users=[],
        requirements=requirements,
        exclusions=prior.get("prior_exclusions", []),
        project_context=[f"Explicit owned file: {name}" for name in scope.files],
        constraints=list(
            dict.fromkeys(
                [
                    *(
                        item
                        for item in prior.get("prior_constraints", [])
                        if not item.startswith(TEST_POLICY_PREFIX)
                    ),
                    "Implement only the supplied requirements and approved ownership boundaries.",
                    TEST_POLICY_PREFIX + scope.testing,
                ]
            )
        ),
        assumptions=[],
        success_criteria=scope.checks or requirements,
    )
    session.planning_route = route
    if route == PlanningRoute.COMPACT and session.model_policy:
        session.planning_model = session.model_policy.standard
        session.recommended_route = "compact"
    session.phase = "planning"
    session.save(source)
    AdaptivePolicy(project=session.project, scope=scope, decision=decision).save(
        policy_path(source), new=True
    )


def direct_design(scope, brief):
    """Zero-inference assignment, only for user-supplied exact files and checks."""
    criteria = brief.success_criteria
    return TechnicalDesign.model_validate(
        {
            "overview": "Implement the explicit bounded change directly.",
            "assumptions": [],
            "repository_findings": ["Scope supplied by the user."],
            "components": [
                {
                    "id": "code",
                    "name": "Bounded change",
                    "responsibility": scope.goal,
                    "paths": scope.files,
                }
            ],
            "interfaces": [],
            "data_flow": ["Implement and test the approved scope."],
            "storage": [],
            "technologies": [],
            "exclusions": [],
            "agents": [
                {
                    "id": "builder",
                    "role": "Implementation owner",
                    "responsibility": scope.goal,
                    "exclusions": ["Unapproved file changes or publication"],
                    "skills": [],
                    "model_capability": "routine",
                    "model_reason": "Explicit small scope.",
                }
            ],
            "tasks": [
                {
                    "id": "T1",
                    "title": "Implement the requested change",
                    "workstream": "general",
                    "description": scope.goal,
                    "depends_on": [],
                    "acceptance_criteria": criteria,
                    "requirement_ids": list(range(1, len(brief.requirements) + 1)),
                    "scope": scope.files,
                    "difficulty": "routine",
                    "automated_checks": scope.checks,
                    "human_checks": ["Exercise the requested behavior."],
                    "stage_id": "S1",
                    "agent_id": "builder",
                    "component_ids": ["code"],
                    "owned_paths": scope.files,
                    "exclusions": ["All other files"],
                    "context": [
                        {
                            "kind": "requirement",
                            "reference": f"R{i}",
                            "reason": "Approved scope",
                            "required": True,
                            "missing_action": "Clarify with the user",
                        }
                        for i in range(1, len(brief.requirements) + 1)
                    ],
                    "deliverables": ["Requested change and its test evidence"],
                    "handoff_to": ["user"],
                    "handoff_summary": "Return changed files and actual check results.",
                    "escalation": ["Stop if ownership or requirements need expansion."],
                }
            ],
            "stages": [
                {
                    "id": "S1",
                    "title": "Deliver bounded change",
                    "goal": scope.goal,
                    "depends_on": [],
                    "deliverables": ["Tested change"],
                    "gate": {
                        "agent_checks": [
                            {
                                "agent_id": "builder",
                                "check": "Run supplied checks",
                                "expected_result": "All supplied checks pass",
                            }
                        ],
                        "user_checks": ["Exercise the requested behavior."],
                        "acceptance_criteria": criteria,
                        "review_owner": "user",
                        "failure_owner": "builder",
                        "required_evidence": ["Recorded test outcomes and audited file hashes"],
                    },
                }
            ],
            "parallel_strategy": (
                "One bounded implementation task, no architecture model or intermediate reviewer."
            ),
        }
    )


def prepare(source, timeout=300):
    from codex_orchestrator.design import prepare_design
    from codex_orchestrator.design_validation import assign_stage_checks, validate_design
    from codex_orchestrator.interactive import run_session
    from codex_orchestrator.scope_outline import draft_outline

    source = source.resolve()
    cycle_manager.require_active(source)
    policy = load(source)
    session = PlanningSession.load(source)
    if session.project != policy.project:
        raise ValueError("Adaptive policy belongs to another project.")
    path = source.with_suffix(".design.json")
    if path.exists() and policy.decision.complexity != "simple":
        return DesignSession.load(path), path
    if session.compact_fallback:
        policy.decision = RouteDecision(complexity="complex", reasons=["Compact plan escalated."])
        policy.save(policy_path(source))
        session.planning_route = PlanningRoute.OUTLINE
        session.save(source)
    if session.phase == "planning":
        if policy.decision.complexity == "medium":
            session.timeout = timeout
            session.save(source)
            run_session(session, source, draft_only=True)
            session = PlanningSession.load(source)
            if session.phase != "review":
                return None, path
        else:
            draft_outline(session, source)
    state, path = prepare_design(
        source, None, architect_model=None, agent_model=None, combined_approval=True
    )
    if policy.decision.complexity == "simple" and not state.revisions:
        design = direct_design(policy.scope, state.source.brief)
        validate_design(design, state.source.brief, Path(state.project))
        assign_stage_checks(design)
        state.revisions.append(
            DesignRevision(
                origin="compact",
                design=design,
                elapsed_seconds=0,
                agent_models={
                    "builder": session.model_policy.routine if session.model_policy else None
                },
            )
        )
        state.phase = "review"
        state.save(path)
    return state, path
