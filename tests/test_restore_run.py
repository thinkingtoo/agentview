"""The restore button follows the restore process and its log.

2026-12-03: the page said "reopening 5…" from the click until the sessions
showed up, and they never did: the restore had ended long before."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server  # noqa: E402

DONE = server.RESTORE_DONE
OLD_RUN = f"tab     tmux 9\nfailed  tmux 9: old\n{DONE}\n"


class RestoreRun(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "restore.log"
        p = mock.patch.object(server, "restore_log", return_value=self.log)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(server, "_restore_alive", side_effect=lambda pid: pid == "4242")
        p.start()
        self.addCleanup(p.stop)

    def run_of(self, body, pid="1"):
        return f"{server.RESTORE_MARK}t\n{server.RESTORE_PID}{pid}\n{body}"

    def test_no_log_is_quiet(self):
        self.assertEqual(server.restore_run(), {"running": False, "failed": [], "error": ""})

    def test_only_the_last_run_is_read(self):
        self.log.write_text(self.run_of(OLD_RUN) + self.run_of(
            "failed  tmux 13: failed to connect\n"
            "tab     tmux Kenji\n"
            f"{DONE}\n"))
        self.assertEqual(server.restore_run()["failed"], ["tmux 13: failed to connect"])

    def test_a_log_from_before_the_marks_is_not_read(self):
        self.log.write_text(OLD_RUN)
        self.assertEqual(server.restore_run()["failed"], [])

    def test_a_tab_never_tried_counts_and_a_retry_does_not_count_twice(self):
        self.log.write_text(self.run_of(
            "failed  tmux 13: wezterm start exited 1\n"
            "skip    tmux 15: no WezTerm\n"
            "skip    tmux 13: no WezTerm\n"
            f"{DONE}\n"))
        self.assertEqual(server.restore_run()["failed"],
                         ["tmux 13: no WezTerm", "tmux 15: no WezTerm"])

    def test_a_session_moved_to_tmux_is_no_failure(self):
        self.log.write_text(self.run_of(f"moved   Ada: exited 1; to its own tmux session\n{DONE}\n"))
        self.assertEqual(server.restore_run()["failed"], [])

    def test_running_is_the_process_in_the_log(self):
        """Not a handle in server memory: the restore outlives a restart."""
        self.log.write_text(self.run_of("tab     tmux 13\n", pid="4242"))
        got = server.restore_run()
        self.assertTrue(got["running"])
        self.assertEqual(got["error"], "")

    def test_a_run_that_broke_off_says_so(self):
        self.log.write_text(self.run_of("Traceback ...\nKeyError: 'tabs'\n"))
        self.assertEqual(server.restore_run()["error"], "KeyError: 'tabs'")

    def test_a_run_that_ended_early_says_why(self):
        self.log.write_text(self.run_of("no snapshot from an earlier boot\n"))
        self.assertEqual(server.restore_run()["error"], "no snapshot from an earlier boot")


class Alive(unittest.TestCase):
    def test_a_reused_pid_is_not_the_restore(self):
        self.assertFalse(server._restore_alive(str(os.getpid())))

    def test_no_pid_is_not_running(self):
        self.assertFalse(server._restore_alive(""))


if __name__ == "__main__":
    unittest.main()
