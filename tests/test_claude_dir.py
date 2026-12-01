"""An empty CLAUDE_CONFIG_DIR is unset: the config folder is ~/.claude.

The boss tools and providers/registry.py already read it so; an empty value
used to make claude_dir() the server's working directory.
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from providers import claude  # noqa: E402


class ClaudeDir(unittest.TestCase):
    def test_empty_means_home_claude(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": ""}):
            self.assertEqual(claude.claude_dir(), Path.home() / ".claude")

    def test_unset_means_home_claude(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
            self.assertEqual(claude.claude_dir(), Path.home() / ".claude")

    def test_set_value_is_used(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "/somewhere/cfg"}):
            self.assertEqual(claude.claude_dir(), Path("/somewhere/cfg"))


if __name__ == "__main__":
    unittest.main()
