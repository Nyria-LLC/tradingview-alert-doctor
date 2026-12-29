"""The local receiver: answer 200 first, then record and forward."""

import json
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import BinaryIO, TextIO

from .forward import forward
from .message import LIMIT
from .record import build_record, render

# Bytes past LIMIT are read and dropped up to here, so the sender can finish and see the 200.
DRAIN = 8 * 1024 * 1024
_STEP = 64 * 1024


class BadRequest(ValueError):
    pass


class Body:
    def __init__(self) -> None:
        self.data = bytearray()
        self.size = 0
        self.incomplete = False

    def take(self, stream: BinaryIO, length: int) -> None:
        while length and self.size < DRAIN:
            # Keep bytes as they arrive, even if the next read times out.
            chunk = stream.read1(min(length, _STEP, DRAIN - self.size))
            if not chunk:
                self.incomplete = True
                return
            length -= len(chunk)
            self.size += len(chunk)
            self.data += chunk[: LIMIT - len(self.data)]


def read_body(stream: BinaryIO, length: str | None, encoding: str | None) -> Body:
    body = Body()
    try:
        if "chunked" in (encoding or "").lower():
            while body.size < DRAIN:
                count = int(stream.readline(100).split(b";")[0].strip(), 16)
                if count < 0:
                    raise BadRequest
                if not count:
                    break
                body.take(stream, count)
                if body.incomplete:
                    break
                if body.size < DRAIN and stream.readline(3) != b"\r\n":
                    raise BadRequest
        else:
            count = int(length or 0)
            if count < 0:
                raise BadRequest
            body.take(stream, count)
            body.size = max(body.size, count) if not body.incomplete else body.size
    except TimeoutError:
        body.incomplete = True
    except ValueError:
        raise BadRequest from None
    return body


class Receiver(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, address reuse would let a second copy silently share the port.
    allow_reuse_address = sys.platform != "win32"

    def __init__(self, address: tuple[str, int], log: Path | None, forward_url: str | None, out: TextIO) -> None:
        super().__init__(address, Handler)
        self.log = log
        self.forward_url = forward_url
        self.out = out
        self.lock = threading.Lock()

    def keep(self, record: dict) -> None:
        with self.lock:
            print(render(record), file=self.out, flush=True)
            if self.log:
                try:
                    with open(self.log, "a", encoding="utf-8") as handle:
                        handle.write(json.dumps(record) + "\n")
                except OSError as error:
                    print(f"  could not write {self.log}: {error.strerror}", file=self.out, flush=True)


class Handler(BaseHTTPRequestHandler):
    server: Receiver
    server_version = "alert-doctor"
    sys_version = ""
    timeout = 10

    def log_message(self, format: str, *args: object) -> None:
        """Silent: the default line prints the request path, which may hold a token."""

    def _answer(self, status: int) -> None:
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.flush()

    def do_GET(self) -> None:
        self._answer(405)

    def do_POST(self) -> None:
        arrived = datetime.now(timezone.utc)
        try:
            body = read_body(self.rfile, self.headers["Content-Length"], self.headers["Transfer-Encoding"])
        except BadRequest:
            self._answer(400)
            return
        try:
            self._answer(200)
        except OSError:
            pass  # The sender left; what it sent is still worth recording.
        data = bytes(body.data)
        content_type = self.headers["Content-Type"] or ""
        record = build_record(
            data,
            content_type,
            self.client_address[0],
            arrived,
            size=body.size,
            truncated=body.size > LIMIT,
            incomplete=body.incomplete,
            forwarded_for=self.headers["X-Forwarded-For"],
        )
        url = self.server.forward_url
        if url:
            if record["truncated"] or record["incomplete"]:
                record["forward"] = {"status": None, "ms": 0, "error": "not sent: body over 256 KB or incomplete"}
            else:
                record["forward"] = forward(url, data, content_type)
        self.server.keep(record)


def make_server(
    host: str, port: int, *, log: Path | None = None, forward: str | None = None, out: TextIO | None = None
) -> Receiver:
    return Receiver((host, port), log, forward, out or sys.stdout)
