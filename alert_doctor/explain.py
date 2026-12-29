"""Read a listen log and say where each alert stopped."""

import ipaddress
import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from .message import check_text
from .record import parse_time, printable
from .tradingview import CHECKED, NEVER_ARRIVED, NEVER_LEFT

_PRIVATE = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")))


@dataclass
class Row:
    arrived: str
    source: str
    readable: bool
    copy: bool
    forward: str
    stopped: str
    reason: str


@dataclass
class Explanation:
    rows: list[Row]
    text: str
    exit_code: int


def read_log(lines: Iterable[str]) -> tuple[list[dict], int]:
    """The records in a log, and how many lines were not records."""
    records, skipped = [], 0
    for line in lines:
        if not line.strip():
            continue
        try:
            record = json.loads(line)
            if not (parse_time(record["arrived"]) and isinstance(record["body"], str)
                    and isinstance(record.get("forward"), (dict, type(None)))):
                raise ValueError
        except (ValueError, KeyError, TypeError, RecursionError):
            skipped += 1
        else:
            records.append(record)
    return records, skipped


def _unreadable(record: dict) -> str | None:
    """Why a machine cannot read this message, or None."""
    if record.get("binary"):
        return "not text"
    if record.get("truncated"):
        return "over 256 KB"
    if record.get("incomplete"):
        return "body was cut off on the way"
    report = check_text(record["body"], received=True)
    return None if report.readable else report.problems[-1]


def _row(record: dict, copy: bool) -> Row:
    reason = _unreadable(record)
    sent = record.get("forward")
    status = sent.get("status") if sent else None
    refused = sent is not None and not (status and 200 <= status < 300)
    if reason:
        stopped = "not readable"
    elif refused:
        stopped = "refused by the receiver"
        reason = f"it answered {status}" if status else sent.get("error") or "no answer"
    else:
        stopped, reason = "-", ""
    return Row(
        arrived=record["arrived"],
        source="TradingView" if record.get("from_tradingview") else str(record.get("sender", "?")),
        readable=_unreadable(record) is None,
        copy=copy,
        forward="not forwarded" if sent is None else str(status) if status else "no answer",
        stopped=stopped,
        reason=reason,
    )


def _checklist() -> list[str]:
    lines = []
    for title, items in (
        ("never left TradingView (the alert log shows no trigger)", NEVER_LEFT),
        ("never arrived (the alert log shows a trigger)", NEVER_ARRIVED),
    ):
        lines += ["", f"If it {title}:"]
        for text, page in items:
            lines += [f"  [ ] {text}", f"      {page}"]
    lines += ["", f"Help pages read {CHECKED}."]
    return lines


def _table(rows: list[Row]) -> list[str]:
    head = ("arrived (UTC)", "from", "readable", "copy", "forward", "stopped at")
    cells = [
        (r.arrived, printable(r.source), "yes" if r.readable else "no", "yes" if r.copy else "no", r.forward, r.stopped)
        for r in rows
    ]
    widths = [max(len(line[i]) for line in [head, *cells]) for i in range(len(head))]
    lines = ["  ".join(value.ljust(width) for value, width in zip(line, widths)).rstrip() for line in [head, *cells]]
    reasons = [f"  {n}. {r.arrived}: {printable(r.reason)}" for n, r in enumerate(rows, start=1) if r.reason]
    return lines + (["", "Why:", *reasons] if reasons else [])


def explain(records: list[dict], window: float = 60, since: datetime | None = None) -> Explanation:
    rows: list[Row] = []
    last_seen: dict[tuple, datetime] = {}
    shown: list[dict] = []
    for record in sorted(records, key=lambda r: parse_time(r["arrived"])):
        when = parse_time(record["arrived"])
        key = (record["body"], record.get("size"), record.get("sha256"))
        copy = key in last_seen and when - last_seen[key] <= timedelta(seconds=window)
        last_seen[key] = when
        if since is None or when >= since:
            rows.append(_row(record, copy))
            shown.append(record)

    if not rows:
        lines = ["Nothing arrived. Open the alert log in TradingView: did the alert trigger?", *_checklist()]
        return Explanation(rows, "\n".join(lines), 1)

    lines = _table(rows)
    failed = any(row.stopped != "-" for row in rows)
    if not any(r.get("from_tradingview") for r in shown):
        # A tunnel or proxy connects from a local address or adds X-Forwarded-For.
        hidden = any(r.get("forwarded_for") or _is_local(str(r.get("sender", ""))) for r in shown)
        if hidden:
            lines += ["", "These came from a local address: a tunnel, a proxy or your own test. I can't tell which were TradingView's."]
        else:
            failed = True
            lines += ["", "These arrived, but none came from a TradingView address.", *_checklist()]
    return Explanation(rows, "\n".join(lines), 1 if failed else 0)


def _is_local(address: str) -> bool:
    """Loopback or a private network: where a tunnel or proxy connects from."""
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return False
    return parsed.is_loopback or any(parsed in network for network in _PRIVATE)
