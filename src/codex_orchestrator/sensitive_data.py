"""Local publication checks. Findings never contain matched values."""

import re
from pathlib import Path

from codex_orchestrator.context_files import is_private_path, sensitive_text

_RULES = {
    "credential": re.compile(
        r"(?i)\b(?:api[_-]?key|access[_-]?token|client[_-]?secret)[\"']?\s*[:=]\s*"
        r"[\"']?[A-Za-z0-9_+/=-]{16,}"
    ),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "possible bank account": re.compile(
        r"(?i)\b(?:bank[_ -]?account(?:[_ -]?number)?|iban|account[_ -]?number)"
        r"[\"']?\s*[:=]\s*[\"']?(?:[A-Z]{2}\d{2}[A-Z0-9 ]{10,30}|\d[\d -]{6,32}\d)"
    ),
}


def check_text(content: str, location: str) -> None:
    """Fail closed without recording or displaying the suspected value."""
    if sensitive_text(location) or any(rule.search(location) for rule in _RULES.values()):
        location = "redacted path"
    for number, line in enumerate(content.splitlines(), 1):
        kind = next((name for name, rule in _RULES.items() if rule.search(line)), None)
        if kind or sensitive_text(line):
            raise ValueError(
                f"Sensitive-data check blocked publication: {kind or 'credential'} "
                f"at {location!r}, line {number}. Inspect locally and remove before retrying."
            )


def check_file(path: str, content: str) -> None:
    if is_private_path(Path(path)):
        raise ValueError("Sensitive-data check blocked a private file path. Inspect locally.")
    check_text(path, "file path")
    check_text(content, path)


def check_index(project, paths, git) -> None:
    if not paths:
        return
    entries = git(project, "ls-files", "-z", "--", *paths).split("\0")
    for path in filter(None, entries):
        check_file(path, git(project, "show", f":{path}"))


def check_history(project, commit, git) -> None:
    """Scan reachable added/modified blobs, including subsequently deleted secrets.

    Conservative full-history scan avoids trusting stale remote-tracking refs.
    Git's bounded output and timeout checks propagate as publication blockers.
    """
    if git(project, "rev-parse", "--is-shallow-repository") != "false":
        raise ValueError("Sensitive-data check requires complete Git history.")
    commits = git(project, "rev-list", "--max-count=5001", commit).splitlines()
    if len(commits) > 5000:
        raise ValueError("Sensitive-data check exceeds the 5000-commit history limit.")
    seen = set()
    for sha in commits:
        check_text(git(project, "show", "-s", "--format=%B", sha), "commit message")
        names = git(
            project,
            "diff-tree",
            "--root",
            "-m",
            "--no-commit-id",
            "--name-only",
            "--diff-filter=ACMRT",
            "-r",
            "-z",
            sha,
        )
        for path in filter(None, names.split("\0")):
            blob = git(project, "rev-parse", f"{sha}:{path}")
            key = (path, blob)
            if key not in seen:
                check_file(path, git(project, "cat-file", "blob", blob))
                seen.add(key)
