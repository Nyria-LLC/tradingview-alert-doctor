import time
import unittest
from pathlib import Path

from alert_doctor.message import check_bytes, check_text

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8").rstrip("\n")


def joined(items: list[str]) -> str:
    return " | ".join(items)


class CheckTest(unittest.TestCase):
    def test_clean_filled_strategy_alert(self) -> None:
        r = check_text(fixture("strategy_order.json"))
        self.assertTrue(r.ok, r.problems)
        self.assertEqual((r.symbol, r.action, r.size), ("BTCUSD", "buy", "0.05"))
        self.assertEqual(r.format, "json")

    def test_template_with_known_placeholders_is_clean(self) -> None:
        r = check_text(fixture("strategy_template.json"))
        self.assertTrue(r.ok, r.problems)
        self.assertIn("{{strategy.order.contracts}}", joined(r.notes))

    def test_curly_quotes(self) -> None:
        r = check_text(fixture("curly_quotes.txt"))
        self.assertFalse(r.ok)
        self.assertIn("line 1, column 2", joined(r.problems))
        self.assertIn("curly quotes", joined(r.problems))

    def test_trailing_comma(self) -> None:
        r = check_text(fixture("trailing_comma.txt"))
        self.assertIn("trailing comma", joined(r.problems))
        self.assertIn("line 1, column", joined(r.problems))

    def test_unquoted_ticker(self) -> None:
        r = check_text(fixture("unquoted_ticker.txt"))
        self.assertIn('"{{ticker}}"', joined(r.problems))

    def test_line_break_in_string(self) -> None:
        r = check_text(fixture("linebreak.txt"))
        self.assertIn("line break inside", joined(r.problems))
        self.assertIn("line 1", joined(r.problems))

    def test_single_quotes(self) -> None:
        r = check_text("{'symbol': 'AAPL'}")
        self.assertIn("single quotes", joined(r.problems))

    def test_other_json_error_still_gives_position(self) -> None:
        r = check_text('{"symbol": "AAPL" "action": "buy"}')
        self.assertIn("line 1, column 19", joined(r.problems))

    def test_nan_is_not_json(self) -> None:
        r = check_text('{"symbol":"AAPL","action":"buy","qty":NaN}')
        self.assertIn("NaN", joined(r.problems))

    def test_unknown_placeholder(self) -> None:
        r = check_text('{"symbol":"{{symbol}}","action":"buy","qty":1}')
        self.assertIn("{{symbol}}", joined(r.problems))

    def test_plot_placeholders_are_known(self) -> None:
        r = check_text('{"symbol":"AAPL","action":"buy","qty":1,"a":"{{plot_19}}","b":"{{plot("MA")}}"}')
        self.assertNotIn("doesn't know", joined(r.problems))
        r = check_text("buy 1 AAPL {{plot_20}}")
        self.assertIn("{{plot_20}}", joined(r.problems))

    def test_received_message_must_not_hold_placeholders(self) -> None:
        r = check_text(fixture("strategy_template.json"), received=True)
        self.assertFalse(r.ok)
        self.assertIn("not filled in", joined(r.problems))

    def test_plain_text_default_alert(self) -> None:
        r = check_text(fixture("plain_default.txt"))
        self.assertEqual(r.format, "text")
        self.assertEqual(r.symbol, "BTCUSD")
        self.assertIn("no action", joined(r.problems))
        self.assertIn("no size", joined(r.notes))

    def test_plain_text_with_everything(self) -> None:
        for text in ("buy 5 AAPL", "SELL BTCUSD qty=0.5", "NASDAQ:AAPL long 10 shares"):
            with self.subTest(text=text):
                r = check_text(text)
                self.assertTrue(r.ok, r.problems)

    def test_missing_fields_in_json(self) -> None:
        r = check_text('{"note":"hello"}')
        for word in ("no symbol", "no action"):
            self.assertIn(word, joined(r.problems))
        self.assertIn("no size", joined(r.notes))

    def test_the_words_traders_use(self) -> None:
        for text, symbol, action in (
            ("open long SPY", "SPY", "open"),
            ('{"action":"OPEN","direction":"LONG","ticker":"SPY"}', "SPY", "OPEN"),
            ('{"symbol":"AAPL","action":"sell_short"}', "AAPL", "sell_short"),
            ('{"symbol":"AAPL","action":"Buy to Open"}', "AAPL", "Buy to Open"),
            ("STC 1 NQ", "NQ", "STC"),
            ("BTO SPY 1/15 740C", "SPY", "BTO"),
            ("BTC SPY 4/01 460p @ 2.40", "SPY", "BTC"),
            ("buy BTC", "BTC", "buy"),
            ("BTC long", "BTC", "long"),
        ):
            with self.subTest(text=text):
                r = check_text(text)
                self.assertTrue(r.ok, r.problems)
                self.assertEqual((r.symbol, r.action), (symbol, action))

    def test_unrecognised_action_and_zero_size(self) -> None:
        r = check_text('{"symbol":"AAPL","action":"go","qty":0}')
        self.assertIn('"go"', joined(r.problems))
        self.assertIn("size is 0", joined(r.problems))

    def test_size_that_is_not_a_number(self) -> None:
        r = check_text('{"symbol":"AAPL","action":"buy","qty":"lots"}')
        self.assertIn("not a number", joined(r.problems))

    def test_percent_size_and_nested_fields(self) -> None:
        r = check_text('{"order":{"ticker":"ES1!","side":"short","quantity":"10%"}}')
        self.assertTrue(r.ok, r.problems)

    def test_bar_volume_is_not_a_size(self) -> None:
        r = check_text('{"symbol":"AAPL","action":"buy","volume":12000}')
        self.assertIsNone(r.size)

    def test_secrets_never_echoed(self) -> None:
        r = check_text('{"symbol":"AAPL","action":"zzsecret","qty":1,"token":"abc123"}')
        self.assertNotIn("abc123", joined(r.problems + r.notes))
        r = check_text('{"token":"abc123" "a":1}')
        self.assertNotIn("abc123", joined(r.problems + r.notes))

    def test_empty(self) -> None:
        self.assertIn("empty", joined(check_text("  ").problems))

    def test_binary(self) -> None:
        r = check_bytes(b"\x00\x01\xff\xfe")
        self.assertIn("not text", joined(r.problems))

    def test_too_big(self) -> None:
        r = check_bytes(b"a" * (256 * 1024 + 1))
        self.assertIn("256 KB", joined(r.problems))

    def test_error_position_is_that_of_the_message_as_written(self) -> None:
        r = check_text('{"token":"abcdefghij","qty":1,}')
        self.assertIn("line 1, column 30:", joined(r.problems))

    def test_spaced_placeholder_is_not_one_tradingview_lists(self) -> None:
        r = check_text("buy 1 AAPL {{ ticker }}")
        self.assertIn("doesn't know", joined(r.problems))

    def test_bom(self) -> None:
        r = check_bytes(b'\xef\xbb\xbf{"symbol":"AAPL","action":"buy","qty":1}')
        self.assertIn("byte order mark", joined(r.notes))
        self.assertTrue(r.ok)
        r = check_text('\ufeffbuy 1 AAPL', received=True)
        self.assertIn("byte order mark", joined(r.problems))

    def test_enormous_number_does_not_crash(self) -> None:
        r = check_text("1" * 10000)
        self.assertFalse(r.ok)
        r = check_text('{"qty": ' + "1" * 10000 + "}")
        self.assertIn("too long to read", joined(r.problems))

    def test_hostile_input_is_read_quickly(self) -> None:
        for body in ("a" * 262144, "{{" + " " * 262000, "key" + " " * 262000, '{"' + '\\"' * 100000):
            with self.subTest(start=body[:8]):
                started = time.monotonic()
                check_text(body)
                self.assertLess(time.monotonic() - started, 5)

    def test_deep_nesting_does_not_crash(self) -> None:
        r = check_text("[" * 100000)
        self.assertFalse(r.ok)


if __name__ == "__main__":
    unittest.main()
