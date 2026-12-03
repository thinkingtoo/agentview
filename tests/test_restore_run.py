"""The restore button follows the restore process and its log.

2026-12-03: the page said "reopening 5…" from the click until the sessions
showed up, and they never did: the restore had ended long before."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server  # noqa: E402

OLD_RUN = "tab     tmux 9\nfailed  tmux 9: old\nresumed 0 session(s)\n"


class RestoreRun(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "restore.log"
        p = mock.patch.object(server, "restore_log", return_value=self.log)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.dict(server._RESTORE, {"proc": None})
        p.start()
        self.addCleanup(p.stop)

    def test_no_log_and_no_process_is_quiet(self):
        self.assertEqual(server.restore_run(), {"running": False, "failed": []})

    def test_only_the_last_run_is_read(self):
        self.log.write_text(f"{server.RESTORE_MARK}one\n{OLD_RUN}"
                            f"{server.RESTORE_MARK}two\n"
                            "failed  tmux 13: failed to connect\n"
                            "skip    tmux 15: no WezTerm\n"
                            "tab     tmux Kenji\n"
                            "resumed 0 session(s)\n")
        self.assertEqual(server.restore_run()["failed"], ["tmux 13: failed to connect"])

    def test_a_log_from_before_the_marks_is_not_read(self):
        self.log.write_text(OLD_RUN)
        self.assertEqual(server.restore_run()["failed"], [])

    def test_running_is_the_process_not_the_click(self):
        proc = mock.Mock()
        server._RESTORE["proc"] = proc
        proc.poll.return_value = None
        self.assertTrue(server.restore_run()["running"])
        proc.poll.return_value = 0
        self.assertFalse(server.restore_run()["running"])


if __name__ == "__main__":
    unittest.main()
