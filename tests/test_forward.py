import unittest

from alert_doctor.forward import forward, validate_url


class ForwardUrlTest(unittest.TestCase):
    def test_accepts_http_and_https(self) -> None:
        validate_url("http://localhost:5000/x")
        validate_url("https://example.com/x")

    def test_rejects_other_urls_without_echoing_them(self) -> None:
        for url in ("file:///etc/passwd", "example.com/abc123", "http://", "http://h:abc123/"):
            with self.subTest(url=url):
                with self.assertRaises(ValueError) as caught:
                    validate_url(url)
                self.assertNotIn("abc123", str(caught.exception))

    def test_bad_host_is_an_error_not_a_crash(self) -> None:
        result = forward("http://nothing.invalid/abc123", b"x", "text/plain")
        self.assertIsNone(result["status"])
        self.assertNotIn("abc123", result["error"])


if __name__ == "__main__":
    unittest.main()
