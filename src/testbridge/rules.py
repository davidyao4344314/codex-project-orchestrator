"""Predefined rules. Targets and hypotheses are author-supplied, not observed facts."""

from testbridge.contracts import DiagnosticFinding, Observations


def notes_reload_after_verified_write(observations: Observations) -> DiagnosticFinding | None:
    outcomes = {check.id: check.outcome for check in observations.checks}
    related = ["save_creates_file", "file_contains_note"]
    failed = "reload_returns_note"
    if outcomes.get(failed) != "failed" or any(
        outcomes.get(check) != "passed" for check in related
    ):
        return None
    return DiagnosticFinding(
        rule_id="notes.reload_after_verified_write",
        failed_check_ids=[failed],
        related_passed_check_ids=related,
        investigation_target="NotesStore.load (example notes app)",
        suspected_causes=[
            "The fresh instance may read a different path.",
            "The loader may discard or incorrectly decode the stored record.",
        ],
        recommended_next_check=(
            "Compare the resolved paths used by save() and load() for the same temporary directory."
        ),
    )


def internship_requirements_after_listing(observations: Observations) -> DiagnosticFinding | None:
    outcomes = {check.id: check.outcome for check in observations.checks}
    related = ["internship.current_nz_only", "internship.original_link_and_employer"]
    failed = "internship.requirements_from_description"
    if outcomes.get(failed) != "failed" or any(
        outcomes.get(check) != "passed" for check in related
    ):
        return None
    return DiagnosticFinding(
        rule_id="internship.description_requirements",
        failed_check_ids=[failed],
        related_passed_check_ids=related,
        investigation_target="Internship description normalization and requirements rendering",
        suspected_causes=[
            "The importer may ignore the source description field.",
            "The page may omit a normalized requirement field.",
        ],
        recommended_next_check=(
            "Compare the normalized record and rendered field using the same synthetic description."
        ),
    )


RULES = (notes_reload_after_verified_write, internship_requirements_after_listing)
