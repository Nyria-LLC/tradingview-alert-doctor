import json
import unittest

from alert_doctor.masking import mask


class MaskTest(unittest.TestCase):
    def test_json_values_of_named_keys(self) -> None:
        body = '{"key":"k1","api_token":"t1","Secret":12345,"password":{"a":"p1"},"passphrase":["p2"],"qty":1}'
        out = mask(body)
        for leaked in ("k1", "t1", "12345", "p1", "p2"):
            self.assertNotIn(leaked, out)
        self.assertEqual(json.loads(out)["qty"], 1)

    def test_nested_json(self) -> None:
        out = mask('[{"auth":{"apiKey":"zzz9"}}]')
        self.assertNotIn("zzz9", out)

    def test_clean_json_is_left_exactly_as_sent(self) -> None:
        body = '{ "symbol" : "AAPL" }'
        self.assertEqual(mask(body), body)

    def test_json_held_inside_a_string(self) -> None:
        out = mask(json.dumps({"msg": json.dumps({"token": "abc123"})}))
        self.assertNotIn("abc123", out)

    def test_broken_json_and_plain_text(self) -> None:
        for body, leaked in [
            ('{"token":"abc123",}', "abc123"),
            ("{“secret”: “abc123”}", "abc123"),
            ("buy AAPL token=abc123 qty=1", "abc123"),
            ("password: abc123", "abc123"),
            ('{"key": abc123}', "abc123"),
            ('{"secret":"ab\\"c123"', "c123"),
            ("passphrase='two words'", "words"),
            ('{"token": "unterminated123', "unterminated123"),
        ]:
            with self.subTest(body=body):
                self.assertNotIn(leaked, mask(body))

    def test_very_deep_json_does_not_crash(self) -> None:
        body = "[" * 100000 + "]" * 100000
        self.assertEqual(mask(body), body)


if __name__ == "__main__":
    unittest.main()
