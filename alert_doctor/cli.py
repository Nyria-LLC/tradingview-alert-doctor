"""Command line: listen, check, explain."""

import argparse
import os
import sys
import urllib.parse
from pathlib import Path

from . import __version__
from .explain import explain, read_log
from .forward import validate_url
from .message import LIMIT, Report, check_bytes
from .record import parse_time, printable
from .server import make_server


class CliError(Exception):
    pass


def _listen(args: argparse.Namespace) -> int:
    if not 0 <= args.port <= 65535:
        raise CliError("--port must be between 0 and 65535")
    if args.forward:
        try:
            validate_url(args.forward)
        except ValueError as error:
            raise CliError(str(error)) from None
    try:
        server = make_server(args.host, args.port, log=args.log, forward=args.forward)
    except OSError as error:
        raise CliError(f"cannot listen on {args.host}:{args.port}: {error.strerror or error}") from None
    print(f"Listening on {args.host} port {server.server_address[1]}. Ctrl+C stops.", flush=True)
    if args.log:
        print(f"Writing each alert to {args.log}", flush=True)
    if args.forward:
        # The path and query can hold a token, so only the host is shown.
        parts = urllib.parse.urlsplit(args.forward)
        print(f"Forwarding to {parts.scheme}://{parts.hostname}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def _read_message(source: str) -> bytes:
    if source == "-":
        return sys.stdin.buffer.read(LIMIT + 1)
    # A message is never a path: skip the lookup for anything that cannot be one.
    if len(source) < 1000 and "\n" not in source and "\0" not in source and os.path.exists(source):
        try:
            with open(source, "rb") as handle:
                return handle.read(LIMIT + 1)
        except OSError as error:
            raise CliError(f"cannot read {source}: {error.strerror}") from None
    if source.endswith((".json", ".txt")) and not any(c in source for c in " {\"'"):
        raise CliError(f"no such file: {source}")
    return source.encode("utf-8", "surrogateescape")


def _render_report(report: Report) -> str:
    lines = [f"format: {report.format}"]
    if report.readable:
        for name in ("symbol", "action", "size"):
            lines.append(f"{name}: {printable(getattr(report, name) or 'not found')}")
    lines += [f"note: {printable(note)}" for note in report.notes]
    lines += [f"PROBLEM: {printable(problem)}" for problem in report.problems]
    lines.append("clean" if report.ok else f"{len(report.problems)} problem(s)")
    return "\n".join(lines)


def _check(args: argparse.Namespace) -> int:
    report = check_bytes(_read_message(args.message))
    print(_render_report(report))
    return 0 if report.ok else 1


def _explain(args: argparse.Namespace) -> int:
    since = None
    if args.since:
        since = parse_time(args.since)
        if not since:
            raise CliError("--since needs a time such as 2026-01-31T14:30:00Z")
    try:
        with open(args.log, encoding="utf-8", errors="replace") as handle:
            records, skipped = read_log(handle)
    except OSError as error:
        raise CliError(f"cannot read {args.log}: {error.strerror}") from None
    if skipped:
        print(f"skipped {skipped} damaged line(s) in {args.log}", file=sys.stderr)
    result = explain(records, window=args.window, since=since)
    print(result.text)
    return result.exit_code


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="alert-doctor", description="My TradingView alert fired. Why was no order placed?"
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    listen = commands.add_parser("listen", help="receive alerts and record each one")
    listen.add_argument("--port", type=int, default=8787, help="default 8787")
    listen.add_argument("--host", default="127.0.0.1", help="default 127.0.0.1 (this computer only); 0.0.0.0 accepts from outside")
    listen.add_argument("--log", type=Path, help="append one JSON line per alert to this file")
    listen.add_argument("--forward", metavar="URL", help="also send each body on to URL")
    listen.set_defaults(run=_listen)

    check = commands.add_parser("check", help="read one alert message")
    check.add_argument("message", help="the message, a file holding it, or - for stdin")
    check.set_defaults(run=_check)

    explain_ = commands.add_parser("explain", help="say where each alert in a log stopped")
    explain_.add_argument("log", type=Path, help="a file written by listen --log")
    explain_.add_argument("--window", type=float, default=60, metavar="SECONDS",
                          help="the same body within this long is a copy (default 60)")
    explain_.add_argument("--since", metavar="TIME", help="only alerts that arrived from this time on")
    explain_.set_defaults(run=_explain)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        # A console that cannot show a character prints a stand-in instead of failing.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = _parser().parse_args(argv)
    try:
        return args.run(args)
    except CliError as error:
        print(f"alert-doctor: {error}", file=sys.stderr)
        return 2
