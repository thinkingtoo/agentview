"""`_site`: an origin entry is exactly `scheme://host[:port]` and nothing else.

A trailing `?` or `#` parses with an empty query or fragment, and whitespace inside a host is
not a host: a malformed entry is ignored, never read as the origin it looks like.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server


class SiteStrict(unittest.TestCase):
    def test_only_scheme_host_and_port_is_accepted(self):
        self.assertEqual(server._site("https://example.org"), ("https", "example.org", 443))
        self.assertEqual(server._site("http://example.org:8080"), ("http", "example.org", 8080))
        self.assertEqual(server._site("http://127.0.0.1:9"), ("http", "127.0.0.1", 9))

    def test_a_trailing_query_or_fragment_mark_is_refused(self):
        for entry in ("https://example.org?", "https://example.org#", "https://example.org:8443?",
                      "https://example.org/?", "https://example.org/#", "https://example.org?a=1"):
            with self.subTest(entry=entry):
                self.assertIsNone(server._site(entry))

    def test_a_path_userinfo_or_whitespace_is_refused(self):
        for entry in ("https://example.org/", "https://example.org/x", "https://a@example.org",
                      " https://example.org", "https://example.org ", "https://example.org\n",
                      "https://example.org\t", "https://exa mple.org", "https://example.org\x00"):
            with self.subTest(entry=entry):
                self.assertIsNone(server._site(entry))


if __name__ == "__main__":
    unittest.main()
