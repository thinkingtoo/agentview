"""The server finds what is installed in `~/.local/bin` (sheaf, claude) although
the PATH it was started with lacks it: a user service that starts at boot, before
the desktop session hands its PATH to systemd, has only the system's folders."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import server

PROBE = """
import server, desk, goal_page, snapshot
print(desk.SHEAF)
print(goal_page._run(["status"])[1].strip())
print(snapshot.claude_bin())
"""


class BarePath(unittest.TestCase):
    def test_the_server_finds_sheaf_and_claude_in_the_users_local_bin(self):
        with tempfile.TemporaryDirectory() as home:
            bin_dir = Path(home, ".local", "bin")
            bin_dir.mkdir(parents=True)
            for name in ("sheaf", "claude"):
                fake = bin_dir / name
                fake.write_text("#!/bin/sh\necho fake hub\n")
                fake.chmod(0o755)
            got = subprocess.run([sys.executable, "-c", PROBE], cwd=ROOT, capture_output=True, text=True,
                                 timeout=60, env={"HOME": home, "PATH": "/usr/bin:/bin",
                                                  "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(got.stdout.splitlines(), [str(bin_dir / "sheaf"), "fake hub", str(bin_dir / "claude")])


class TicketButton(unittest.TestCase):
    def test_a_new_ticket_conversation_names_claude_by_its_full_path(self):
        # The tab runs in WezTerm's environment, not the server's.
        with mock.patch.object(server, "ticket_repos", return_value={"o/r": str(ROOT)}), \
                mock.patch.object(server.tickets, "session_of", return_value=None), \
                mock.patch.object(server.tickets, "fetch", return_value={}), \
                mock.patch.object(server.tickets, "prompt", return_value="do it"), \
                mock.patch.object(server.snapshot, "seed_name"), \
                mock.patch.object(server.snapshot, "claude_bin", return_value="/x/bin/claude"), \
                mock.patch.object(server.jump, "open_tab", return_value={"ok": False}) as opened:
            server.open_ticket("o/r", 1)
        self.assertEqual(opened.call_args.args[0][0], "/x/bin/claude")


if __name__ == "__main__":
    unittest.main()
