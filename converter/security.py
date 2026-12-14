"""URL and format validation.

Two jobs happen here:
1. Keep unsupported links out of the UI with a helpful explanation.
2. Reduce server-side request forgery (SSRF) risk by refusing local/private
   addresses and only fetching from known media hosts.

This is a small project, so the allowlist is intentionally conservative. You
can add your own domain with NIGHTWAVE_EXTRA_SOURCE_HOSTS.
"""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit

from django.conf import settings

DEMO_URL = "demo://nightwave"


class ValidationError(Exception):
    """An error whose message is safe to show to the visitor."""


@dataclass(frozen=True)
class SourceInfo:
    url: str
    host: str
    kind: str  # "platform", "direct", or "demo"


def _host_matches(host: str, allowed_hosts: list[str]) -> bool:
    host = host.lower().rstrip(".")
    for allowed in allowed_hosts:
        allowed = allowed.lower().strip().rstrip(".")
        if host == allowed or host.endswith("." + allowed):
            return True
    return False


def _resolve_ips(host: str, port: int) -> set[str]:
    """Resolve a hostname so we can reject private network addresses."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValidationError(
            "We couldn't find that website. Check the link and try again."
        ) from exc
    return {info[4][0] for info in infos}


def _assert_not_local_literal(host: str) -> None:
    """Catch localhost and private IP literals before any network request."""
    if host in {"localhost", "localhost.localdomain"}:
        raise ValidationError("Local addresses can't be converted.")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        return
    if not literal.is_global:
        raise ValidationError("Private or local addresses can't be converted.")


def _assert_public_host(host: str, port: int) -> None:
    _assert_not_local_literal(host)
    try:
        ipaddress.ip_address(host)
        return
    except ValueError:
        pass

    for raw_ip in _resolve_ips(host, port):
        try:
            address = ipaddress.ip_address(raw_ip)
        except ValueError as exc:
            raise ValidationError("That link doesn't point to a public website.") from exc
        if not address.is_global:
            raise ValidationError("That link points to a private address, so it can't be converted.")


def validate_source_url(raw_url: str) -> SourceInfo:
    if not isinstance(raw_url, str):
        raise ValidationError("Paste a video link first.")

    raw_url = raw_url.strip()
    if not raw_url:
        raise ValidationError("Paste a video link first.")
    if len(raw_url) > 2000:
        raise ValidationError("That link is too long.")
    if raw_url == DEMO_URL:
        return SourceInfo(url=DEMO_URL, host="demo", kind="demo")

    parsed = urlsplit(raw_url)
    if parsed.scheme not in {"http", "https"}:
        raise ValidationError("Use an http:// or https:// link.")
    if parsed.username or parsed.password:
        raise ValidationError("Links with a username or password aren't supported.")
    if not parsed.hostname:
        raise ValidationError("That link is missing a website address.")

    host = parsed.hostname.lower().rstrip(".")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValidationError("That website address isn't valid.") from exc

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if port not in {80, 443}:
        raise ValidationError("Only standard web links (ports 80 and 443) are supported.")

    _assert_not_local_literal(host)
    path = parsed.path.lower()
    is_direct_file = any(path.endswith(ext) for ext in settings.DIRECT_MEDIA_EXTENSIONS)

    if _host_matches(host, settings.SOURCE_HOSTS):
        kind = "platform"
    elif _host_matches(host, settings.DIRECT_MEDIA_HOSTS) and is_direct_file:
        kind = "direct"
    elif is_direct_file:
        raise ValidationError(
            "Direct file links are only enabled for approved media hosts. "
            "Paste a link from a supported platform instead."
        )
    else:
        raise ValidationError(
            "That source isn't supported yet. Try YouTube, Vimeo, SoundCloud, "
            "Archive.org, Wikimedia Commons, or the demo clip."
        )

    _assert_public_host(host, port)
    return SourceInfo(url=raw_url, host=host, kind=kind)


def validate_format_choice(audio_format: str, quality: str) -> tuple[str, str]:
    options = settings.FORMAT_OPTIONS
    if audio_format not in options:
        raise ValidationError("Choose MP3, M4A, WAV, or FLAC.")

    allowed_qualities = {
        item["value"] for item in options[audio_format]["qualities"]
    }
    if quality not in allowed_qualities:
        raise ValidationError("Choose a quality setting for that format.")
    return audio_format, quality
