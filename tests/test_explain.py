import json
import unittest
from datetime import datetime, timedelta, timezone

from alert_doctor.explain import explain, read_log
from alert_doctor.record import build_record

START = datetime(2026, 12, 29, 14, 30, tzinfo=timezone.utc)
GOOD = b'{"symbol":"AAPL","action":"buy","qty":1}'


def rec(body: bytes, seconds: int = 0, sender: str = "52.89.214.238", status=None, error=None, **kwargs):
    record = build_record(body, "application/json", sender, START + timedelta(seconds=seconds), **kwargs)
    if status or error:
        record["forward"] = {"status": status, "ms": 5, "error": error}
    return record


class ExplainTest(unittest.TestCase):
    def test_table_and_stops(self) -> None:
        report = explain([
            rec(GOOD, status=200),
            rec(GOOD, seconds=10, status=200),
            rec(b'{"a":1,}', seconds=200, status=200),
            rec(GOOD, seconds=400, status=403),
            rec(GOOD, seconds=600, error="timed out"),
            rec(GOOD, seconds=800),
        ])
        rows = report.rows
        self.assertEqual([r.copy for r in rows], [False, True, False, False, False, False])
        self.assertEqual([r.readable for r in rows], [True, True, False, True, True, True])
        self.assertEqual([r.stopped for r in rows],
                         ["-", "-", "not readable", "refused by the receiver", "refused by the receiver", "-"])
        self.assertEqual(rows[0].forward, "200")
        self.assertEqual(rows[4].forward, "no answer")
        self.assertEqual(rows[5].forward, "not forwarded")
        self.assertEqual(report.exit_code, 1)
        self.assertIn("refused by the receiver", report.text)

    def test_all_good(self) -> None:
        report = explain([rec(GOOD, status=204)])
        self.assertEqual(report.exit_code, 0)
        self.assertNotIn("never left TradingView", report.text)

    def test_copy_window(self) -> None:
        records = [rec(GOOD), rec(GOOD, seconds=90)]
        self.assertFalse(explain(records).rows[1].copy)
        self.assertTrue(explain(records, window=120).rows[1].copy)

    def test_unreadable_kinds(self) -> None:
        for record in (
            rec(b""),
            rec(b"\x00\xff"),
            rec(b"a", truncated=True, size=999999),
            rec(b'{"symbol":"{{ticker}}"}'),
            rec(b"buy {{ticker}}"),
            rec(b"{'a':1}"),
            rec(GOOD, incomplete=True),
        ):
            with self.subTest(body=record["body"]):
                self.assertEqual(explain([record]).rows[0].stopped, "not readable")

    def test_plain_text_is_readable(self) -> None:
        self.assertTrue(explain([rec(b"BTCUSD Greater Than 9000")]).rows[0].readable)

    def test_masked_secret_stays_readable(self) -> None:
        self.assertTrue(explain([rec(b'{"token":"abc","qty":1}')]).rows[0].readable)

    def test_nothing_arrived(self) -> None:
        report = explain([])
        self.assertEqual(report.exit_code, 1)
        for words in ("Nothing arrived", "never left TradingView", "never arrived",
                      "https://www.tradingview.com/support/solutions/43000529348"):
            self.assertIn(words, report.text)

    def test_only_own_tests_arrived(self) -> None:
        report = explain([rec(GOOD, sender="203.0.113.9")])
        self.assertIn("none came from a TradingView address", report.text)
        self.assertIn("never arrived", report.text)

    def test_proxy_hides_sender(self) -> None:
        report = explain([rec(GOOD, sender="127.0.0.1")])
        self.assertIn("a tunnel, a proxy or your own test", report.text)
        self.assertNotIn("never left TradingView", report.text)
        report = explain([rec(GOOD, sender="127.0.0.1", forwarded_for="52.89.214.238")])
        self.assertIn("a tunnel, a proxy or your own test", report.text)

    def test_since(self) -> None:
        records = [rec(GOOD)]
        self.assertIn("Nothing arrived", explain(records, since=START + timedelta(hours=1)).text)
        self.assertEqual(len(explain(records, since=START).rows), 1)

    def test_read_log_skips_damaged_lines(self) -> None:
        lines = [json.dumps(rec(GOOD)), json.dumps({**rec(GOOD), "forward": "200"}), "not json", '{"a":1}', "[1]", "", '{"arrived":"x","body":""}']
        records, skipped = read_log(lines)
        self.assertEqual((len(records), skipped), (1, 5))


if __name__ == "__main__":
    unittest.main()
