"""Deterministic, read-only evidence retrieval; never execute agent-supplied commands."""

import hashlib
import http.client
import ipaddress
import json
import socket
import ssl
from html.parser import HTMLParser
from pathlib import Path
from time import monotonic, time
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from codex_orchestrator.network_contract import validate_public_url
from codex_orchestrator.session import SessionData

MAX_BODY = 512 * 1024
MAX_EXCERPT = 6000
TIMEOUT = 12
AGENT = "OrchestratorPublicEvidence/1.0"


class ProbeError(ValueError):
    pass


class SourceObservation(SessionData):
    url: str
    observed_at: float
    status: str
    sha256: str | None = None
    bytes_read: int = 0
    excerpt: str | None = None
    note: str
    http_status: int | None = None
    media_type: str | None = None
    complete_response: bool | None = None
    timeout_seconds: int | None = None
    max_bytes: int | None = None
    redirects_followed: bool | None = None
    robots_allowed: bool | None = None
    json_jobs_count: int | None = None
    json_advertised_total: int | None = None


def public_address(host):
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
    except OSError:
        raise ProbeError("DNS resolution failed.") from None
    if not addresses:
        raise ProbeError("DNS returned no addresses.")
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise ProbeError("DNS returned a non-public address; request refused.")
    return sorted(addresses, key=lambda address: (":" in address, address))[0]


def verified_tls_context():
    context = ssl.create_default_context()
    # A python.org macOS install may lack its configured certificate bundle.
    # Use the OS-provided trust bundle only if the default store is empty.
    system_bundle = Path("/etc/ssl/cert.pem")
    if not context.cert_store_stats()["x509_ca"] and system_bundle.is_file():
        context.load_verify_locations(cafile=str(system_bundle))
    return context


def fetch(url):
    """GET one explicit public HTTPS page with verified TLS and no redirects or cookies."""
    parsed = urlsplit(validate_public_url(url))
    address = public_address(parsed.hostname)
    connection = http.client.HTTPSConnection(parsed.hostname, timeout=TIMEOUT)
    raw_socket = None
    try:
        deadline = monotonic() + TIMEOUT
        raw_socket = socket.create_connection((address, 443), timeout=TIMEOUT)
        connection.sock = verified_tls_context().wrap_socket(
            raw_socket, server_hostname=parsed.hostname
        )
        raw_socket = None
        target = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        connection.request(
            "GET", target, headers={"User-Agent": AGENT, "Accept-Encoding": "identity"}
        )
        response = connection.getresponse()
        if response.status != 200:
            raise ProbeError(
                f"HTTP {response.status}; redirects and restricted access are not followed."
            )
        media = response.headers.get_content_type()
        if media not in {"text/plain", "text/html", "application/json"}:
            raise ProbeError("Unsupported public response content type.")
        body = bytearray()
        while True:
            if monotonic() >= deadline:
                raise ProbeError("HTTPS retrieval deadline exceeded.")
            chunk = response.read1(min(8192, MAX_BODY + 1 - len(body)))
            body.extend(chunk)
            if len(body) > MAX_BODY:
                raise ProbeError("Public response exceeded size limit.")
            if not chunk:
                break
        return bytes(body), media
    except ssl.SSLCertVerificationError:
        raise ProbeError(
            "TLS certificate verification failed; do not disable validation."
        ) from None
    except (OSError, http.client.HTTPException):
        raise ProbeError("HTTPS connection failed or timed out.") from None
    finally:
        connection.close()
        if raw_socket is not None:
            raw_socket.close()


class _VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.links = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "form", "noscript", "template", "head"}:
            self.hidden += 1
        elif tag == "a" and not self.hidden:
            self.links.append(dict(attrs).get("href") or "")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "form", "noscript", "template", "head"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def excerpt(body, media, url):
    from codex_orchestrator.sensitive_data import check_text

    source = body.decode("utf-8", errors="replace")
    if media == "text/html":
        parser = _VisibleText()
        parser.feed(source)
        source = " ".join(parser.parts)
        links = []
        for link in parser.links:
            try:
                target = validate_public_url(urljoin(url, link))
            except ValueError:
                continue
            if urlsplit(target).hostname == urlsplit(url).hostname and target not in links:
                links.append(target)
        source = " ".join(source.split())[: MAX_EXCERPT // 2]
        source += "\nSame-origin link targets (not followed):\n" + "\n".join(links[:20])
    text = source[:MAX_EXCERPT]
    try:
        check_text(text, "public evidence")
    except ValueError:
        raise ProbeError(
            "Public evidence may contain sensitive values; excerpt withheld."
        ) from None
    return text


def observe(url, *, transport=None, robots=None):
    """One bounded observation; robots rules must be readable and must allow the page."""
    transport = transport or fetch
    robots = robots if robots is not None else {}
    parsed = urlsplit(validate_public_url(url))
    observed_at = time()
    try:
        if parsed.hostname not in robots:
            rules, media = transport(f"https://{parsed.hostname}/robots.txt")
            if media != "text/plain":
                raise ProbeError("robots.txt did not return plain text; request refused.")
            parser = RobotFileParser()
            parser.parse(rules.decode("utf-8", errors="replace").splitlines())
            robots[parsed.hostname] = parser
        if not robots[parsed.hostname].can_fetch(AGENT, url):
            raise ProbeError("robots.txt disallows this retrieval; no page request made.")
        body, media = transport(url)
        jobs_count = advertised = None
        if media == "application/json":
            try:
                payload = json.loads(body)
            except (UnicodeError, ValueError):
                payload = None
            if isinstance(payload, dict) and isinstance(payload.get("jobs"), list):
                jobs_count = len(payload["jobs"])
                meta = payload.get("meta")
                if isinstance(meta, dict) and type(meta.get("total")) is int:
                    advertised = meta["total"]
        return SourceObservation(
            url=url,
            observed_at=observed_at,
            status="observed",
            sha256=hashlib.sha256(body).hexdigest(),
            bytes_read=len(body),
            excerpt=excerpt(body, media, url),
            note="TLS-verified public GET; bounded visible-text excerpt, not a complete page.",
            http_status=200,
            media_type=media,
            complete_response=True,
            timeout_seconds=TIMEOUT,
            max_bytes=MAX_BODY,
            redirects_followed=False,
            robots_allowed=True,
            json_jobs_count=jobs_count,
            json_advertised_total=advertised,
        )
    except ProbeError as exc:
        return SourceObservation(url=url, observed_at=observed_at, status="blocked", note=str(exc))
