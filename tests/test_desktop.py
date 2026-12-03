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

    def gui(self, pid, alive=True, comm="wezterm-gui", age=0, display=""):
        sock = self.run_dir / f"gui-sock-{pid}"
        sock.touch()
        if age:
            past = time.time() - age
            os.utime(sock, (past, past))
        if alive:
            (self.proc / str(pid)).mkdir()
            (self.proc / str(pid) / "comm").write_text(comm + "\n")
            (self.proc / str(pid) / "environ").write_bytes(
                f"HOME=/h\0DISPLAY={display}\0".encode() if display else b"HOME=/h\0")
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

    def test_a_gui_on_another_display_does_not_win_over_one_on_this_display(self):
        """A stale :0 link, a live :1 link, and a new GUI on :0 with no link:
        the tabs belong on :0."""
        self.link(self.gui(100, alive=False), ":0")
        self.link(self.gui(200, display=":1"), ":1")
        here = self.gui(300, display=":0", age=600)
        self.assertEqual(self.pick({"DISPLAY": ":0"}), here)

    def test_a_gui_on_another_display_is_still_better_than_none(self):
        other = self.gui(200, display=":1")
        self.assertEqual(self.pick({"DISPLAY": ":0"}), other)

    def test_a_socket_gone_while_choosing_is_passed_over(self):
        live, going = self.gui(200), self.gui(300)
        real_stat = Path.stat

        def stat(p, *a, **k):
            if p == going:
                raise FileNotFoundError(p)
            return real_stat(p, *a, **k)
        with mock.patch.object(Path, "stat", stat):
            self.assertEqual(self.pick(), live)

    def test_no_gui_running_is_none(self):
        self.link(self.gui(100, alive=False))
        self.assertIsNone(self.pick())


def ran(stdout, code=0):
    return lambda *a, **k: mock.Mock(returncode=code, stdout=stdout)


class Env(unittest.TestCase):
    SYSTEMD = "HOME=/h\nDISPLAY=:0\nXAUTHORITY=/run/user/1000/xauth\nPATH=/bin\n"

    def setUp(self):
        p = mock.patch.dict(desktop._DISPLAY, {"at": None, "got": {}})
        p.start()
        self.addCleanup(p.stop)

    def test_the_user_manager_is_asked_once_in_a_while_not_per_command(self):
        clock = [100.0]
        run = mock.Mock(return_value=mock.Mock(returncode=0, stdout=self.SYSTEMD))
        for _ in range(3):
            desktop.session_display(run=run, now=lambda: clock[0])
        self.assertEqual(run.call_count, 1)
        clock[0] += desktop.DISPLAY_TTL
        self.assertEqual(desktop.session_display(run=run, now=lambda: clock[0])["DISPLAY"], ":0")
        self.assertEqual(run.call_count, 2)

    def test_a_value_systemd_quoted_is_left_out(self):
        got = desktop.session_display(run=ran("DISPLAY=:0\nXAUTHORITY=$'/home/a b/.Xauthority'\n"))
        self.assertEqual(got, {"DISPLAY": ":0"})

    def test_the_display_comes_from_the_user_manager_when_the_service_has_none(self):
        got = desktop.session_display(run=ran(self.SYSTEMD))
        self.assertEqual(got, {"DISPLAY": ":0", "XAUTHORITY": "/run/user/1000/xauth"})

    def test_a_user_manager_that_does_not_answer_gives_nothing(self):
        self.assertEqual(desktop.session_display(run=ran("", code=1)), {})
        desktop._DISPLAY["at"] = None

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
