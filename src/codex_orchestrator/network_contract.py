"""Validate narrowly scoped public-source requests without performing network I/O."""

import re
from urllib.parse import parse_qsl, urlsplit

MAX_SOURCES = 3
_HOST = re.compile(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,63}")
_PUBLIC_QUERY = {"page", "offset", "limit", "sort", "sortColumn", "sortDirection", "locale"}


def validate_public_url(url: str) -> str:
    from codex_orchestrator.context_files import sensitive_text

    if not isinstance(url, str) or len(url) > 512 or any(ord(c) < 33 for c in url):
        raise ValueError("Provide a short public HTTPS URL without whitespace.")
    if not url.isascii() or "\\" in url:
        raise ValueError("Use a canonical ASCII HTTPS URL.")
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if (
        parsed.scheme != "https"
        or parsed.netloc != host
        or not _HOST.fullmatch(host)
        or ".." in host
        or host.endswith((".local", ".internal", ".localhost", ".test", ".invalid"))
        or parsed.fragment
        or not parsed.path.startswith("/")
        or sensitive_text(url)
    ):
        raise ValueError("Use an exact public HTTPS URL (no credentials, IPs, ports or fragments).")
    for name, value in parse_qsl(parsed.query, keep_blank_values=True):
        if not (name == "q" and not value) and (
            name not in _PUBLIC_QUERY or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", value)
        ):
            raise ValueError("Only ordinary public pagination/sorting query values are supported.")
    return url


def declared_sources(task):
    urls = tuple(
        dict.fromkeys(
            validate_public_url(item.reference)
            for item in task.context
            if item.kind == "public_source"
        )
    )
    if len(urls) > MAX_SOURCES:
        raise ValueError(f"At most {MAX_SOURCES} public source URLs per task.")
    return urls
