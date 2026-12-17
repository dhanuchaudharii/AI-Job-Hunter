import hashlib
import re
from urllib.parse import urlsplit, urlunsplit


def normalize_job_url(url: str | None) -> str | None:
    """Canonicalize a job URL by removing fragments and tracking query data."""
    if not url:
        return None
    parsed = urlsplit(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    host = parsed.hostname.casefold()
    if parsed.port:
        host = f"{host}:{parsed.port}"
    path = re.sub(r"/{2,}", "/", parsed.path or "/").rstrip("/") or "/"
    return urlunsplit((parsed.scheme.casefold(), host, path, "", ""))


def build_job_dedupe_key(title: str, company: str, location: str | None) -> str:
    """Build a source-independent exact-match fingerprint for job postings."""
    parts = [" ".join(value.casefold().split()) for value in (company, title, location or "")]
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()
