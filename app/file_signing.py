"""HMAC helpers for short-lived signed file access URLs."""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from typing import Literal
from urllib.parse import quote


VerifyResult = Literal["ok", "expired", "invalid"]


def _canonical_string(
    method: str,
    path: str,
    exp: int,
    document_id: str,
    filename: str = "",
) -> str:
    """Return deterministic canonical string for signing and verification."""
    return "\n".join(
        [
            str(method).upper(),
            str(path),
            str(int(exp)),
            str(document_id),
            str(filename or ""),
        ]
    )


def _b64url_no_pad(raw_bytes: bytes) -> str:
    """Encode bytes as URL-safe base64 without '=' padding."""
    return base64.urlsafe_b64encode(raw_bytes).rstrip(b"=").decode("ascii")


def compute_signature(
    *,
    secret: str,
    method: str,
    path: str,
    exp: int,
    document_id: str,
    filename: str = "",
) -> str:
    """Compute base64url HMAC-SHA256 signature for a canonical request."""
    canonical = _canonical_string(method, path, exp, document_id, filename)
    digest = hmac.new(
        secret.encode("utf-8"),
        canonical.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    return _b64url_no_pad(digest)


def verify_signature(
    *,
    secret: str,
    method: str,
    path: str,
    exp: int,
    document_id: str,
    sig: str,
    filename: str = "",
    now_ts: int | None = None,
) -> VerifyResult:
    """Verify signature and expiry for a signed URL request."""
    now = int(now_ts if now_ts is not None else time.time())
    if int(exp) <= now:
        return "expired"
    expected = compute_signature(
        secret=secret,
        method=method,
        path=path,
        exp=exp,
        document_id=document_id,
        filename=filename,
    )
    if not hmac.compare_digest(expected, str(sig)):
        return "invalid"
    return "ok"


def build_source_signed_path(*, document_id: str, exp: int, sig: str) -> str:
    """Build relative signed URL for the generic source streaming endpoint."""
    return f"/api/v1/files/{document_id}/source?exp={int(exp)}&sig={quote(sig, safe='')}"


def build_image_signed_path(*, document_id: str, filename: str, exp: int, sig: str) -> str:
    """Build relative signed URL for image streaming endpoint."""
    return (
        f"/api/v1/files/{document_id}/images/{quote(filename, safe='')}"
        f"?exp={int(exp)}&sig={quote(sig, safe='')}"
    )
