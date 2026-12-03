"""desktop.py: the display and the WezTerm socket a command from the service gets.

Everything runs against a fake runtime dir and a fake /proc: the real WezTerm
on this machine is never asked."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import desktop  # noqa: E402


class Box(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name) / "wezterm"
        self.proc = Path(tmp.name) / "proc"
        self.run_dir.mkdir()
        self.proc.mkdir()

    def gui(self, pid, alive=True, comm="wezterm-gui", age=0):
        sock = self.run_dir / f"gui-sock-{pid}"
        sock.touch()
        if age:
            past = time.time() - age
            os.utime(sock, (past, past))
        if alive:
            (self.proc / str(pid)).mkdir()
            (self.proc / str(pid) / "comm").write_text(comm + "\n")
        return sock

    def link(self, target, display=":0"):
        link = self.run_dir / f"x11-{display}{desktop.LINK_SUFFIX}"
        link.symlink_to(target)
        return link

    def pick(self, environ=None):
        return desktop.gui_socket(environ or {}, self.run_dir, self.proc)


class Socket(Box):
    def test_the_link_is_used_while_its_gui_lives(self):
        old = self.gui(100)
        self.gui(200)
        self.link(old)
        self.assertEqual(self.pick(), old)

    def test_a_link_left_by_a_crashed_gui_gives_way_to_the_one_running(self):
        """2026-12-03: the link pointed at gui-sock-24787 after a crash, and
        every call from the service failed although a WezTerm was open."""
        dead = self.gui(100, alive=False)
        live = self.gui(200)
        self.link(dead)
        self.assertEqual(self.pick(), live)

    def test_a_reused_pid_is_not_a_gui(self):
        dead = self.gui(100, comm="bash")
        self.link(dead)
        self.assertIsNone(self.pick())

    def test_the_newest_live_gui_wins_when_no_link_helps(self):
        self.gui(300, age=600)
        new = self.gui(200)
        self.assertEqual(self.pick(), new)

    def test_the_callers_own_socket_stays_while_its_gui_lives(self):
        own = self.gui(100)
        other = self.gui(200)
        self.link(other)
        self.assertEqual(self.pick({"WEZTERM_UNIX_SOCKET": str(own)}), own)

    def test_a_dead_own_socket_is_replaced(self):
        own = self.gui(100, alive=False)
        live = self.gui(200)
        self.assertEqual(self.pick({"WEZTERM_UNIX_SOCKET": str(own)}), live)

    def test_the_link_for_the_callers_display_comes_first(self):
        a, b = self.gui(100), self.gui(200)
        self.link(a, ":0")
        self.link(b, ":1")
        self.assertEqual(self.pick({"DISPLAY": ":1"}), b)

    def test_no_gui_running_is_none(self):
        self.link(self.gui(100, alive=False))
        self.assertIsNone(self.pick())


def ran(stdout, code=0):
    return lambda *a, **k: mock.Mock(returncode=code, stdout=stdout)


class Env(unittest.TestCase):
    SYSTEMD = "HOME=/h\nDISPLAY=:0\nXAUTHORITY=/run/user/1000/xauth\nPATH=/bin\n"

    def test_the_display_comes_from_the_user_manager_when_the_service_has_none(self):
        got = desktop.session_display(run=ran(self.SYSTEMD))
        self.assertEqual(got, {"DISPLAY": ":0", "XAUTHORITY": "/run/user/1000/xauth"})

    def test_a_user_manager_that_does_not_answer_gives_nothing(self):
        self.assertEqual(desktop.session_display(run=ran("", code=1)), {})

        def boom(*a, **k):
            raise OSError("no systemctl")
        self.assertEqual(desktop.session_display(run=boom), {})

    def test_env_fills_a_missing_display_and_names_the_socket(self):
        out = desktop.env(environ={"PATH": "/bin", "WEZTERM_PANE": "3"},
                          display=lambda: {"DISPLAY": ":0"}, find=lambda e: Path("/s/gui-sock-9"))
        self.assertEqual(out["DISPLAY"], ":0")
        self.assertEqual(out["WEZTERM_UNIX_SOCKET"], "/s/gui-sock-9")
        self.assertNotIn("WEZTERM_PANE", out)

    def test_a_display_the_caller_has_is_kept(self):
        out = desktop.env(environ={"DISPLAY": ":5"}, display=lambda: {"DISPLAY": ":0"},
                          find=lambda e: None)
        self.assertEqual(out["DISPLAY"], ":5")

    def test_the_callers_own_live_socket_keeps_its_pane(self):
        out = desktop.env(environ={"DISPLAY": ":0", "WEZTERM_UNIX_SOCKET": "/s/a", "WEZTERM_PANE": "3"},
                          find=lambda e: Path("/s/a"))
        self.assertEqual(out["WEZTERM_PANE"], "3")

    def test_wezterm_start_is_not_pointed_at_another_gui(self):
        out = desktop.env(socket=False, environ={}, display=lambda: {"DISPLAY": ":0"},
                          find=lambda e: Path("/s/gui-sock-9"))
        self.assertEqual(out["DISPLAY"], ":0")
        self.assertNotIn("WEZTERM_UNIX_SOCKET", out)

    def test_only_commands_that_reach_the_screen_get_it(self):
        with mock.patch.object(desktop, "env", return_value={"X": "1"}):
            self.assertEqual(desktop.env_for(["wezterm", "cli", "list"]), {"X": "1"})
            self.assertEqual(desktop.env_for(["/usr/bin/wmctrl", "-ia", "0x1"]), {"X": "1"})
            self.assertIsNone(desktop.env_for(["tmux", "new-session"]))
            self.assertIsNone(desktop.env_for([]))


if __name__ == "__main__":
    unittest.main()
