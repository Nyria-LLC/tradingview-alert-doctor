import unittest
from datetime import datetime, timezone

from alert_doctor.record import build_record, printable, render

NOW = datetime(2026, 12, 29, 14, 30, 6, 250000, tzinfo=timezone.utc)


def record(body: bytes, sender: str = "52.89.214.238", **kwargs):
    return build_record(body, "application/json", sender, NOW, **kwargs)


class RecordTest(unittest.TestCase):
    def test_basic_fields(self) -> None:
        r = record(b'{"a":1}')
        self.assertEqual(r["arrived"], "2026-12-29T14:30:06.250Z")
        self.assertEqual((r["content_type"], r["size"], r["body"]), ("application/json", 7, '{"a":1}'))
        self.assertTrue(r["from_tradingview"])
        self.assertIsNone(r["age_ms"])

    def test_other_sender(self) -> None:
        self.assertFalse(record(b"x", sender="203.0.113.9")["from_tradingview"])

    def test_ipv4_mapped_sender(self) -> None:
        self.assertTrue(record(b"x", sender="::ffff:34.212.75.30")["from_tradingview"])

    def test_age_from_timenow_wins_over_time(self) -> None:
        r = record(b'{"time":"2026-12-29T14:00:00Z","timenow":"2026-12-29T14:30:05Z"}')
        self.assertEqual((r["age_ms"], r["age_from"]), (1250, "timenow"))

    def test_age_from_time_and_epoch_and_text(self) -> None:
        self.assertEqual(record(b'{"time":"2026-12-29T14:30:00Z"}')["age_ms"], 6250)
        self.assertEqual(record(b'{"timenow":1798554605}')["age_ms"] is not None, True)
        self.assertEqual(record(b"buy AAPL time=2026-12-29T14:30:05Z")["age_ms"], 1250)
        r = record(b'{"fired":"2026-12-29T14:30:05Z"}')
        self.assertEqual((r["age_ms"], r["age_from"]), (1250, "timestamp in body"))

    def test_unusable_time_values(self) -> None:
        for body in (b'{"time":"soon"}', b'{"time":true}', b'{"timenow":1e400}', b'{"time":"2026-13-99T00:00:00Z"}'):
            with self.subTest(body=body):
                self.assertIsNone(record(body)["age_ms"])

    def test_secrets_masked(self) -> None:
        self.assertNotIn("abc123", record(b'{"secret":"abc123"}')["body"])

    def test_binary_and_truncated(self) -> None:
        r = record(b"\x00\xff\x10")
        self.assertTrue(r["binary"])
        self.assertIn("sha256", r)
        r = record(b"a" * 100, truncated=True, size=999999)
        self.assertEqual((r["truncated"], r["size"]), (True, 999999))

    def test_render_and_control_characters(self) -> None:
        r = record(b"buy\x1b[2J AAPL")
        text = render(r)
        self.assertNotIn("\x1b", text)
        self.assertIn("TradingView address", text)
        self.assertEqual(printable("a\nb\x00"), "a\nb\\x00")

    def test_render_forward_outcomes(self) -> None:
        r = record(b"x", sender="127.0.0.1", forwarded_for="52.89.214.238")
        r["forward"] = {"status": 500, "ms": 12, "error": None}
        self.assertIn("500", render(r))
        self.assertIn("X-Forwarded-For", render(r))
        r["forward"] = {"status": None, "ms": 9, "error": "timed out"}
        self.assertIn("timed out", render(r))
        r["truncated"] = True
        self.assertIn("cut at 256 KB", render(r))


if __name__ == "__main__":
    unittest.main()
