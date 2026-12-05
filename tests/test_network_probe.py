import socket

import pytest

from codex_orchestrator import network_probe


def test_robots_denied_path_never_requested():
    calls = []

    def transport(url):
        calls.append(url)
        return b"User-agent: *\nDisallow: /apply/\n", "text/plain"

    result = network_probe.observe("https://example.com/apply/", transport=transport)
    assert result.status == "blocked"
    assert "robots" in result.note
    assert calls == ["https://example.com/robots.txt"]


def test_public_excerpt_omits_forms_scripts_and_cross_host_links():
    def transport(url):
        if url.endswith("robots.txt"):
            return b"User-agent: *\nDisallow: /apply/\n", "text/plain"
        return (
            b"<h1>Internship</h1><script>hidden-script</script>"
            b'<form>hidden-form</form><a href="/apply/">Apply</a>'
            b'<a href="https://other.example.com/">Unrelated</a>',
            "text/html",
        )

    result = network_probe.observe("https://example.com/jobs/", transport=transport)
    assert result.status == "observed"
    assert "Internship" in result.excerpt and "https://example.com/apply/" in result.excerpt
    assert "hidden" not in result.excerpt and "other.example.com" not in result.excerpt


def test_nonpublic_dns_result_is_rejected(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *a, **kw: [
            (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("127.0.0.1", 443)),
        ],
    )
    with pytest.raises(network_probe.ProbeError, match="non-public"):
        network_probe.public_address("example.com")


def test_dns_failure_is_an_observed_blocker():
    def unavailable(url):
        raise network_probe.ProbeError("DNS resolution failed.")

    result = network_probe.observe("https://example.com/jobs/", transport=unavailable)
    assert result.status == "blocked" and result.excerpt is None


def test_json_receipt_preserves_complete_parse_counts():
    def transport(url):
        if url.endswith("robots.txt"):
            return b"User-agent: *\nDisallow: /apply/\n", "text/plain"
        return b'{"jobs":[{"title":"Intern"}],"meta":{"total":1}}', "application/json"

    result = network_probe.observe("https://example.com/jobs/", transport=transport)
    assert result.http_status == 200 and result.complete_response
    assert result.media_type == "application/json" and not result.redirects_followed
    assert result.json_jobs_count == result.json_advertised_total == 1
