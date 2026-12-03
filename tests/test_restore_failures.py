"""A restore says what it could not open, and does not count it as opened.

2026-12-03: WezTerm crashed, the dashboard's restore spawned five tmux tabs
into a WezTerm socket that no longer answered, logged each one as opened, and
the page said "reopening 5…" for good. Every leaf here is faked."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import snapshot  # noqa: E402


def res(code=0, stdout="", stderr=""):
    return SimpleNamespace(returncode=code, stdout=stdout, stderr=stderr)


DEAD = "ERROR wezterm > failed to connect to Socket(\"/run/user/1000/wezterm/gui-sock-24787\")"
REC = {"sessionId": "s1", "name": "Ada", "cwd": "/tmp", "flags": ""}


class Restore(unittest.TestCase):
    gui = True          # whether a wezterm-gui runs
    spawn_code = 0      # what `wezterm cli spawn` answers
    unseen = []         # tmux sessions with Claude and no terminal

    def run_restore(self, snap, start=(1, "")):
        self.calls, self.lines = [], []

        def run(argv, timeout=5):
            self.calls.append(argv)
            if argv[:2] == ["tmux", "has-session"]:
                return res(1)
            if "spawn" in argv:
                return res(self.spawn_code, "7", "" if self.spawn_code == 0 else DEAD)
            return res()

        self.start = mock.Mock(return_value=start)
        patches = [
            mock.patch.object(snapshot, "_run", side_effect=run),
            mock.patch.object(snapshot, "live_peers", return_value=[]),
            mock.patch.object(snapshot, "tmux_clients", return_value=[]),
            mock.patch.object(snapshot, "tmux_panes", return_value=[]),
            mock.patch.object(snapshot, "unseen_tmux", side_effect=lambda *a: list(self.unseen)),
            mock.patch.object(snapshot, "wez_panes", return_value=[{"window_id": 0, "tty": "", "pane_id": 7}]),
            mock.patch.object(snapshot, "_gui_running", side_effect=lambda: self.gui),
            mock.patch.object(snapshot, "_start_gui", self.start),
            mock.patch.object(snapshot, "_wait_tmux_settled"),
            mock.patch.object(snapshot, "seed_name"),
            mock.patch.object(snapshot, "wait_named", return_value="Ada"),
            mock.patch.object(snapshot, "_tmux_argv", side_effect=lambda a: a),
            mock.patch.object(snapshot.time, "sleep"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return snapshot.restore(snap, log=self.lines.append)

    def failed(self):
        return [line for line in self.lines if line.startswith("failed")]

    def moved(self):
        return [line for line in self.lines if line.startswith("moved")]


class TabSpawns(Restore):
    def test_a_tmux_tab_that_did_not_open_is_reported_failed(self):
        self.spawn_code = 1
        snap = {"sessions": [], "tmux": [], "wezterm": [{"tabs": [{"kind": "tmux", "session": "13"}]}]}
        self.run_restore(snap)
        self.assertEqual(len(self.failed()), 1, self.lines)
        self.assertIn("tmux 13", self.failed()[0])
        self.assertIn("failed to connect", self.failed()[0])
        self.assertNotIn("tab     tmux 13", self.lines)

    def test_an_unseen_tmux_session_whose_tab_did_not_open_is_reported_failed(self):
        self.spawn_code, self.unseen = 1, ["Kenji"]
        self.run_restore({"sessions": [], "tmux": [], "wezterm": []})
        self.assertEqual(len(self.failed()), 1, self.lines)
        self.assertIn("tmux Kenji", self.failed()[0])

    def test_a_session_whose_tab_did_not_open_gets_its_own_tmux_session(self):
        self.spawn_code = 1
        snap = {"sessions": [REC], "tmux": [], "wezterm": [{"tabs": [{"kind": "claude", "sessionId": "s1"}]}]}
        started = self.run_restore(snap)
        made = [c for c in self.calls if c[:2] == ["tmux", "new-session"]]
        self.assertEqual(len(made), 1, self.calls)
        self.assertEqual(started, 1)
        # It did come back, so it is no failure on the page.
        self.assertEqual(self.failed(), [])
        self.assertEqual(len(self.moved()), 1, self.lines)

    def test_a_tab_that_opened_is_still_logged_as_before(self):
        self.unseen = ["Kenji"]
        snap = {"sessions": [], "tmux": [], "wezterm": [{"tabs": [{"kind": "tmux", "session": "13"}]}]}
        self.run_restore(snap)
        self.assertIn("tab     tmux 13", self.lines)
        self.assertIn("tab     tmux Kenji", self.lines)
        self.assertEqual(self.failed(), [])


class NoWindow(Restore):
    gui = False
    WHY = "wezterm start exited 1"

    def test_a_wezterm_that_cannot_start_is_tried_once_and_said(self):
        """It was tried for every tab, 20 seconds each, and each counted."""
        snap = {"sessions": [], "tmux": [], "wezterm": [{"tabs": [
            {"kind": "tmux", "session": "13"}, {"kind": "tmux", "session": "15"}]}]}
        self.unseen = ["Kenji"]
        self.run_restore(snap, start=(None, self.WHY))
        self.assertEqual(self.start.call_count, 1)
        self.assertEqual(self.failed(), [f"failed  tmux 13: {self.WHY}"])
        self.assertIn("skip    tmux 15: no WezTerm", self.lines)
        self.assertIn("skip    tmux Kenji: no WezTerm", self.lines)

    def test_a_session_whose_window_never_came_gets_its_own_tmux_session(self):
        snap = {"sessions": [REC], "tmux": [], "wezterm": [{"tabs": [{"kind": "claude", "sessionId": "s1"}]}]}
        started = self.run_restore(snap, start=(None, self.WHY))
        made = [c for c in self.calls if c[:2] == ["tmux", "new-session"]]
        self.assertEqual(len(made), 1, self.calls)
        self.assertEqual(started, 1)
        self.assertEqual(self.failed(), [])

    def test_a_window_still_starting_is_not_a_failure(self):
        """It may yet open, with the session in it: starting it a second
        time in tmux would run it twice."""
        snap = {"sessions": [REC], "tmux": [], "wezterm": [{"tabs": [{"kind": "claude", "sessionId": "s1"}]}]}
        started = self.run_restore(snap, start=(None, ""))
        self.assertEqual([c for c in self.calls if c[:2] == ["tmux", "new-session"]], [])
        self.assertEqual(self.failed(), [])
        self.assertEqual(started, 1)
        self.assertTrue(any("not confirmed" in line for line in self.lines), self.lines)


class StartGui(unittest.TestCase):
    """`_start_gui` itself: an exited `wezterm start` is a definite no."""

    def patches(self, proc, gui, panes):
        for p in (mock.patch.object(snapshot.subprocess, "Popen", return_value=proc),
                  mock.patch.object(snapshot, "_gui_running", side_effect=gui),
                  mock.patch.object(snapshot, "wez_panes", side_effect=panes),
                  mock.patch.object(snapshot.desktop, "env", return_value={}),
                  mock.patch.object(snapshot.scope, "wrap", side_effect=lambda c, w: c),
                  mock.patch.object(snapshot.time, "sleep")):
            p.start()
            self.addCleanup(p.stop)

    def test_an_exited_start_says_why(self):
        self.patches(mock.Mock(poll=mock.Mock(return_value=1)), lambda: False, lambda: [])
        window, why = snapshot._start_gui(None, ["tmux", "attach"], None)
        self.assertIsNone(window)
        self.assertIn("exited 1", why)

    def test_a_window_that_shows_up_is_returned(self):
        self.patches(mock.Mock(poll=mock.Mock(return_value=None)), lambda: True,
                     lambda: [{"window_id": 4}])
        self.assertEqual(snapshot._start_gui(None, ["tmux", "attach"], None), (4, ""))

    def test_a_window_still_starting_at_the_deadline_is_no_reason(self):
        self.patches(mock.Mock(poll=mock.Mock(return_value=None)), lambda: False, lambda: [])
        with mock.patch.object(snapshot, "GUI_WAIT", 0):
            self.assertEqual(snapshot._start_gui(None, ["tmux", "attach"], None), (None, ""))


if __name__ == "__main__":
    unittest.main()
