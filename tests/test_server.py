import http.client
import io
import json
import socket
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from alert_doctor.server import make_server


class Target(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.seen.append((body, self.headers["Content-Type"]))
        status = self.server.status
        self.send_response(status)
        if status == 302:
            self.send_header("Location", "/elsewhere")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args) -> None:
        pass


def serve(test: unittest.TestCase, server) -> int:
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    test.addCleanup(server.server_close)
    test.addCleanup(server.shutdown)
    return server.server_address[1]


def target(test: unittest.TestCase, status: int):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Target)
    server.seen, server.status = [], status
    serve(test, server)
    return server, f"http://127.0.0.1:{server.server_address[1]}/hook?token=abc123"


class ListenTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.log = Path(folder.name) / "alerts.jsonl"
        self.out = io.StringIO()

    def start(self, **kwargs) -> int:
        return serve(self, make_server("127.0.0.1", 0, log=self.log, out=self.out, **kwargs))

    def post(self, port: int, body: bytes, headers: dict | None = None, **kwargs) -> int:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        self.addCleanup(conn.close)
        conn.request("POST", "/any/path?token=zzz", body, headers or {"Content-Type": "text/plain"}, **kwargs)
        return conn.getresponse().status

    def records(self, count: int = 1) -> list[dict]:
        deadline = time.time() + 10
        while time.time() < deadline:
            if self.log.exists():
                lines = self.log.read_text(encoding="utf-8").splitlines()
                if len(lines) >= count:
                    return [json.loads(line) for line in lines]
            time.sleep(0.02)
        self.fail("record not written")

    def test_accepts_and_stores(self) -> None:
        port = self.start()
        self.assertEqual(self.post(port, b"buy 1 AAPL"), 200)
        record = self.records()[0]
        self.assertEqual((record["body"], record["size"], record["sender"]), ("buy 1 AAPL", 10, "127.0.0.1"))
        self.assertIsNone(record["forward"])
        self.assertIn("buy 1 AAPL", self.out.getvalue())
        self.assertNotIn("zzz", self.out.getvalue() + self.log.read_text())

    def test_huge_body_is_cut(self) -> None:
        port = self.start()
        self.assertEqual(self.post(port, b"a" * (1024 * 1024)), 200)
        record = self.records()[0]
        self.assertEqual((record["truncated"], record["size"], len(record["body"])), (True, 1048576, 262144))

    def test_chunked_body(self) -> None:
        port = self.start()
        self.assertEqual(self.post(port, iter([b"buy ", b"AAPL"]), encode_chunked=True,
                                   headers={"Transfer-Encoding": "chunked"}), 200)
        self.assertEqual(self.records()[0]["body"], "buy AAPL")

    def test_huge_chunked_body_is_cut(self) -> None:
        port = self.start()
        chunks = iter([b"a" * 200000, b"b" * 200000])
        self.assertEqual(self.post(port, chunks, encode_chunked=True,
                                   headers={"Transfer-Encoding": "chunked"}), 200)
        record = self.records()[0]
        self.assertEqual((record["truncated"], len(record["body"])), (True, 262144))

    def raw(self, port: int, request: bytes) -> bytes:
        with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
            sock.sendall(request)
            sock.shutdown(socket.SHUT_WR)
            return sock.recv(1024)

    def test_bad_requests(self) -> None:
        port = self.start()
        for request in (
            b"POST / HTTP/1.1\r\nContent-Length: abc\r\n\r\n",
            b"POST / HTTP/1.1\r\nContent-Length: -5\r\n\r\n",
            b"POST / HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nbuyX\r\n0\r\n\r\n",
            b"POST / HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\nzz\r\n",
        ):
            with self.subTest(request=request):
                self.assertIn(b"400", self.raw(port, request).split(b"\r\n")[0])

    def test_body_shorter_than_announced_is_still_recorded(self) -> None:
        port = self.start()
        self.raw(port, b"POST / HTTP/1.1\r\nContent-Length: 50\r\n\r\nbuy")
        record = self.records()[0]
        self.assertEqual((record["body"], record["incomplete"]), ("buy", True))

    def test_stalled_upload_keeps_partial_body_without_forwarding(self) -> None:
        other, url = target(self, 200)
        port = self.start(forward=url)
        with socket.create_connection(("127.0.0.1", port), timeout=15) as sock:
            sock.sendall(b"POST / HTTP/1.1\r\nContent-Length: 10\r\n\r\nbuy")
            self.assertIn(b"200", sock.recv(1024).split(b"\r\n")[0])
        record = self.records()[0]
        self.assertEqual((record["body"], record["size"], record["incomplete"]), ("buy", 3, True))
        self.assertEqual(other.seen, [])

    def test_late_duplicate_alerts_are_recorded_separately(self) -> None:
        port = self.start()
        body = b'{"symbol":"AAPL","action":"buy","qty":1,"timenow":"2020-01-01T00:00:00Z"}'
        for _ in range(2):
            self.assertEqual(self.post(port, body, {"Content-Type": "application/json"}), 200)
        records = self.records(2)
        self.assertEqual([r["body"] for r in records], [body.decode()] * 2)
        for record in records:
            self.assertGreater(record["age_ms"], 60000)

    def test_get_is_not_an_alert(self) -> None:
        port = self.start()
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        self.addCleanup(conn.close)
        conn.request("GET", "/")
        self.assertEqual(conn.getresponse().status, 405)
        self.assertFalse(self.log.exists())

    def test_forward_records_status_and_passes_body(self) -> None:
        other, url = target(self, 201)
        port = self.start(forward=url)
        body = b'{"secret":"abc123"}'
        self.post(port, body, {"Content-Type": "application/json"})
        forward = self.records()[0]["forward"]
        self.assertEqual((forward["status"], forward["error"]), (201, None))
        self.assertGreaterEqual(forward["ms"], 0)
        self.assertEqual(other.seen, [(body, "application/json")])
        self.assertNotIn("abc123", self.out.getvalue() + self.log.read_text())

    def test_forward_refusal_and_redirect(self) -> None:
        for count, status in enumerate((403, 302), start=1):
            other, url = target(self, status)
            port = self.start(forward=url)
            self.post(port, b"x")
            self.assertEqual(self.records(count)[-1]["forward"]["status"], status)
            self.assertEqual(len(other.seen), 1)

    def test_forward_unreachable(self) -> None:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            free = sock.getsockname()[1]
        port = self.start(forward=f"http://127.0.0.1:{free}/")
        self.assertEqual(self.post(port, b"x"), 200)
        forward = self.records()[0]["forward"]
        self.assertIsNone(forward["status"])
        self.assertTrue(forward["error"])

    def test_truncated_body_is_not_forwarded(self) -> None:
        other, url = target(self, 200)
        port = self.start(forward=url)
        self.post(port, b"a" * 300000)
        self.assertIn("256 KB", self.records()[0]["forward"]["error"])
        self.assertEqual(other.seen, [])

    def test_unwritable_log_still_answers(self) -> None:
        self.log = self.log.parent
        port = self.start()
        self.assertEqual(self.post(port, b"x"), 200)
        deadline = time.time() + 10
        while "could not write" not in self.out.getvalue() and time.time() < deadline:
            time.sleep(0.02)
        self.assertIn("could not write", self.out.getvalue())


if __name__ == "__main__":
    unittest.main()
