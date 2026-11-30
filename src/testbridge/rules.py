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


RULES = (notes_reload_after_verified_write,)
