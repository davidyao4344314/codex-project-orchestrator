import pytest

from codex_orchestrator.git_service import git
from codex_orchestrator.sensitive_data import check_history, check_index, check_text


@pytest.mark.parametrize(
    "value", ["api_key=" + "x" * 24, "bank_account=" + "1234567890", "ghp_" + "Z" * 30]
)
def test_findings_are_redacted(value):
    with pytest.raises(ValueError, match="line 2") as result:
        check_text("header\n" + value, "settings.txt")
    assert value not in str(result.value)


def test_ordinary_number_passes():
    check_text("order_number=1234567890", "orders.txt")


def test_history_includes_deleted_secret_and_index_checks_staged_content(tmp_path):
    git(tmp_path, "init", "-b", "main")
    git(tmp_path, "config", "user.email", "test@example.invalid")
    git(tmp_path, "config", "user.name", "Test")
    file = tmp_path / "settings.txt"
    file.write_text("order_number=1234567890\n")
    git(tmp_path, "add", "settings.txt")
    git(tmp_path, "commit", "-m", "Initial")
    check_history(tmp_path, "HEAD", git)
    file.write_text("api_key=" + "x" * 24)
    git(tmp_path, "add", "settings.txt")
    file.write_text("clean")
    with pytest.raises(ValueError, match="credential"):
        check_index(tmp_path, ["settings.txt"], git)
    git(tmp_path, "commit", "-m", "Synthetic fixture")
    git(tmp_path, "add", "settings.txt")
    git(tmp_path, "commit", "-m", "Remove fixture")
    with pytest.raises(ValueError, match="credential"):
        check_history(tmp_path, "HEAD", git)
