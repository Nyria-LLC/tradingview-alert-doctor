"""One stored record per received alert."""

import hashlib
import json
import re
from datetime import datetime, timezone

from .fields import walk
from .masking import mask
from .message import is_binary
from .tradingview import WEBHOOK_ADDRESSES

_ISO = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:?\d\d)"


def stamp(when: datetime) -> str:
    return when.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_time(value: object) -> datetime | None:
    """An ISO 8601 time with a zone, or epoch seconds or milliseconds."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    try:
        if isinstance(value, str) and not re.fullmatch(r"\d{9,13}(?:\.\d+)?", value):
            if not re.fullmatch(_ISO, value):
                return None
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        number = float(value)
        return datetime.fromtimestamp(number / 1000 if number > 1e11 else number, timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None


def _sent_at(text: str) -> tuple[datetime, str] | None:
    candidates: list[tuple[str, object]] = []
    try:
        pairs = list(walk(json.loads(text)))
    except (ValueError, RecursionError):
        pairs = []
    for label in ("timenow", "time"):
        candidates += [(label, value) for name, value in pairs if name.lower() == label]
        found = re.search(rf"(?i)\b{label}\b[\"']?\s*[:=]\s*[\"']?({_ISO}|\d{{9,13}})", text)
        if found:
            candidates.append((label, found[1]))
    loose = re.search(_ISO, text)
    if loose:
        candidates.append(("timestamp in body", loose[0]))
    for label, value in candidates:
        when = parse_time(value)
        if when:
            return when, label
    return None


def build_record(
    body: bytes,
    content_type: str,
    sender: str,
    arrived: datetime,
    *,
    size: int | None = None,
    truncated: bool = False,
    incomplete: bool = False,
    forwarded_for: str | None = None,
) -> dict:
    binary = is_binary(body)
    text = body.decode("utf-8", "replace")
    sent = None if binary else _sent_at(text)
    address = sender.removeprefix("::ffff:")
    record = {
        "arrived": stamp(arrived),
        "content_type": content_type,
        "size": len(body) if size is None else size,
        "body": mask(text),
        "sender": address,
        "from_tradingview": address in WEBHOOK_ADDRESSES,
        "forwarded_for": forwarded_for,
        "age_ms": round((arrived - sent[0]).total_seconds() * 1000) if sent else None,
        "age_from": sent[1] if sent else None,
        "binary": binary,
        "truncated": truncated,
        "incomplete": incomplete,
        "forward": None,
    }
    if binary or truncated:
        record["sha256"] = hashlib.sha256(body).hexdigest()
    return record


def printable(text: str) -> str:
    """Escape control characters so a body cannot drive the terminal."""
    return "".join(c if c.isprintable() or c in "\n\t" else repr(c)[1:-1] for c in text)


def render(record: dict) -> str:
    source = "TradingView address" if record["from_tradingview"] else "not a TradingView address"
    lines = [
        f"{record['arrived']}  {record['size']} bytes  {printable(record['content_type'] or 'no content type')}",
        f"  from {record['sender']} ({source})",
    ]
    if record["forwarded_for"]:
        lines.append(f"  X-Forwarded-For says {printable(record['forwarded_for'])} (not verified)")
    if record["age_ms"] is not None:
        lines.append(f"  {record['age_ms'] / 1000:.3f} s since {record['age_from']}")
    if record["truncated"]:
        lines.append("  body cut at 256 KB")
    if record["incomplete"]:
        lines.append("  body ended before the announced length")
    body = printable(record["body"])
    if len(body) > 2000:
        body = body[:2000] + " ... (more in the log file)"
    lines.append("  " + body.replace("\n", "\n  "))
    forward = record["forward"]
    if forward:
        if forward["status"] is None:
            lines.append(f"  forward: no answer after {forward['ms']} ms: {forward['error']}")
        else:
            lines.append(f"  forward: {forward['status']} in {forward['ms']} ms")
    return "\n".join(lines)
