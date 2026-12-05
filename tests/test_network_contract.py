from types import SimpleNamespace

import pytest

from codex_orchestrator.network_contract import declared_sources, validate_public_url


def test_public_sources_are_deduplicated():
    url = "https://careers.example.com/jobs/?page=2"
    ref = SimpleNamespace(kind="public_source", reference=url)
    assert declared_sources(SimpleNamespace(context=[ref, ref])) == (url,)


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/",
        "https://127.0.0.1/",
        "https://user@example.com/",
        "https://example.com:8443/",
        "https://example.com/?token=private",
        "https://example.com/#fragment",
        "https://service.local/",
    ],
)
def test_reject_nonpublic_or_credential_bearing_urls(url):
    with pytest.raises(ValueError):
        validate_public_url(url)
