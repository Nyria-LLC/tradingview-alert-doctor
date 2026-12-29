"""Pass a received body on and note what came back."""

import http.client
import time
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT = 10.0


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


def validate_url(url: str) -> None:
    """Raise ValueError without quoting the URL, which may hold a secret."""
    try:
        parts = urllib.parse.urlsplit(url)
        parts.port
    except ValueError:
        parts = None
    if not parts or parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("--forward needs a full http:// or https:// URL")


def forward(url: str, body: bytes, content_type: str) -> dict:
    request = urllib.request.Request(url, data=body, method="POST")
    request.add_header("Content-Type", content_type or "text/plain")
    request.add_header("User-Agent", "alert-doctor")
    status, error = None, None
    start = time.monotonic()
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=TIMEOUT) as answer:
            status = answer.status
    except urllib.error.HTTPError as refused:
        status = refused.code
        refused.close()
    except (OSError, ValueError, http.client.HTTPException) as failure:
        reason = getattr(failure, "reason", failure)
        # Only the OS or socket wording is kept: other messages can repeat the URL.
        error = (getattr(reason, "strerror", None) or ("timed out" if isinstance(reason, TimeoutError)
                 else type(reason).__name__))
    return {"status": status, "ms": round((time.monotonic() - start) * 1000), "error": error}
