"""The run button: a permission prompt is answered Yes only when its screen shows
that command, and a guessed command is typed as `! <command>` only into an
empty prompt that switched to shell mode.

PERMISSION is copied from a real pane on 2026-11-28 (Claude Code 2.1.326,
Haiku, a test session in a private tmux server); SHELL_EMPTY and IDLE follow
the box drawn on the same pane.
"""
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import jump
import runcmd

RULE = "─" * 60
DASH = "╌" * 60
COMMAND = "ls -la /tmp/claude-1000 | head -3 && echo permission-screen-check"
PERMISSION = f""" Tip: auto mode handles these prompts for you — choose "switch to auto mode" below
 List the claude-1000 temp directory and print a check marker
{DASH}
 {COMMAND}
{DASH}
 Do you want to proceed?
 ❯ 1. Yes
   2. Yes, allow reading from /tmp/claude-1000 from this project
   3. Yes, and switch to auto mode · auto mode handles these prompts for you
   4. No

 Esc to cancel · Tab to amend
"""
IDLE = f"""✻ Baked for 7s · done 10:13 PM
{RULE}
❯
{RULE}
  Vikram │ Model: Haiku 5.5 | Ctx: 64.8k | ⎇ no git | (no git)
"""
SHELL_EMPTY = f"""✻ Baked for 7s · done 10:13 PM
{RULE}
!
{RULE}
  Vikram │ Model: Haiku 5.5 | Ctx: 64.8k
  ! for shell mode
"""
def shell_typed(command):
    return SHELL_EMPTY.replace("\n!\n", f"\n! {command}\n")


LONG = ("/home/tiroir/Projects/agentview/hooks/team-line f4fbc08f-504b-4061-97db-dd1e29e05c40 "
        "--did 'Ran the echo permission check; it printed run-button-permission-check.' --n 0")
# The same day, a longer command: wrapped, each line behind a gutter.
GUTTER = f""" Report session status to the dashboard
{DASH}
 │ /home/tiroir/Projects/agentview/hooks/team-line
 │ f4fbc08f-504b-4061-97db-dd1e29e05c40 --did 'Ran the echo permission check;
 │ it printed run-button-permission-check.' --n 0
{DASH}
 This command requires approval
 Do you want to proceed?
 ❯ 1. Yes
   2. Yes, and don’t ask again for:
      /home/tiroir/Projects/agentview/hooks/team-line
      f4fbc08f-504b-4061-97db-dd1e29e05c40 *
   3. Yes, and switch to auto mode · auto mode handles these prompts for you
   4. No
 Esc to cancel · Tab to amend
"""
QUESTION = f"""{RULE}
 Doorgaan?
❯ 1. Ja, alle zes (Recommended)
{RULE}
Enter to select · ↑/↓ to navigate · Esc to cancel
"""


def session(**kw):
    s = {"id": "s1", "name": "Vikram", "pid": 4242, "status": "idle", "tmux": "t:@3.%168"}
    s.update(kw)
    return s


class Screens(unittest.TestCase):
    def test_the_real_prompt_for_this_command_is_recognised(self):
        self.assertTrue(runcmd.permission_shows(PERMISSION, COMMAND))

    def test_a_wrapped_command_still_matches(self):
        wrapped = PERMISSION.replace(f" {COMMAND}\n", " ls -la /tmp/claude-1000 | head -3 &&\n echo permission-screen-check\n")
        self.assertTrue(runcmd.permission_shows(wrapped, COMMAND))

    def test_a_long_command_behind_its_gutter_matches(self):
        self.assertTrue(runcmd.permission_shows(GUTTER, LONG))
        self.assertFalse(runcmd.permission_shows(GUTTER, LONG.replace("--n 0", "--n 1")))

    def test_a_break_must_stand_for_exactly_one_space(self):
        cut = PERMISSION.replace(f" {COMMAND}\n", " ls -la /tmp/claude-10\n 00 | head -3 && echo permission-screen-check\n")
        self.assertFalse(runcmd.permission_shows(cut, COMMAND))
        wrapped = PERMISSION.replace(f" {COMMAND}\n", " ls -la /tmp/claude-1000 | head -3 &&\n echo permission-screen-check\n")
        self.assertFalse(runcmd.permission_shows(wrapped, COMMAND.replace("&& echo", "&&  echo")))

    def test_whitespace_inside_a_line_counts(self):
        spaced = PERMISSION.replace("| head -3", "|  head -3")
        self.assertFalse(runcmd.permission_shows(spaced, COMMAND))
        self.assertFalse(runcmd.permission_shows(PERMISSION, COMMAND.replace("| head", "|  head")))

    def test_another_command_is_not_this_one(self):
        self.assertFalse(runcmd.permission_shows(PERMISSION, "ls -la /tmp/claude-1000"))
        self.assertFalse(runcmd.permission_shows(PERMISSION, COMMAND + " ; rm -rf ~"))

    def test_the_cursor_on_another_option_is_refused(self):
        moved = PERMISSION.replace(" ❯ 1. Yes", "   1. Yes").replace("   4. No", " ❯ 4. No")
        self.assertFalse(runcmd.permission_shows(moved, COMMAND))

    def test_a_question_or_an_idle_prompt_is_no_permission_prompt(self):
        self.assertFalse(runcmd.permission_shows(QUESTION, COMMAND))
        self.assertFalse(runcmd.permission_shows(IDLE, COMMAND))

    def test_shell_mode_box(self):
        self.assertTrue(runcmd.shell_mode_is_empty(SHELL_EMPTY))
        self.assertFalse(runcmd.shell_mode_is_empty(IDLE))
        self.assertFalse(runcmd.shell_mode_is_empty(SHELL_EMPTY.replace("\n!\n", "\n! echo half\n")))

    def test_shell_mode_with_the_command(self):
        self.assertTrue(runcmd.shell_mode_shows(shell_typed("git push origin dev"), "git push origin dev"))
        self.assertFalse(runcmd.shell_mode_shows(shell_typed("git push origin dev; x"), "git push origin dev"))
        self.assertFalse(runcmd.shell_mode_shows(IDLE.replace("\n❯\n", "\n❯ git push\n"), "git push"))


class Base(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, jump, "tmux_target", jump.tmux_target)
        jump.tmux_target = lambda pid, proc="/proc": "t:@3.%168"
        self.addCleanup(runcmd._SENT.clear)
        self.ran = []
        self.screens = []          # what capture-pane shows, one per read; the last one repeats
        self.front = "0 claude"
        self.t = 0

    def run_(self, argv, timeout=4):
        self.ran.append(argv)
        if argv[1] == "capture-pane":
            out = self.screens.pop(0) if len(self.screens) > 1 else self.screens[0]
        else:
            out = {"display-message": self.front}.get(argv[1], "")
        return subprocess.CompletedProcess(argv, 0, out, "")

    def sleep(self, n):
        self.t += n

    def start(self, s, command, permission, reread=None, question=False):
        return runcmd.start(s, command, permission, reread=reread or (lambda: s),
                            run=self.run_, sleep=self.sleep, clock=lambda: self.t, question=question)

    def typed(self):
        return [a[4:] for a in self.ran if a[1] == "send-keys"]


class Permission(Base):
    def test_enter_only_on_the_matching_prompt(self):
        self.screens = [PERMISSION]
        out = self.start(session(status="waiting"), COMMAND, True)
        self.assertEqual(out, {"ok": True, "did": "allowed"})
        self.assertEqual(self.typed(), [["Enter"]])

    def test_a_screen_with_another_prompt_gets_no_key(self):
        self.screens = [PERMISSION.replace(COMMAND, "rm -rf ~/Projects")]
        out = self.start(session(status="waiting"), COMMAND, True)
        self.assertFalse(out["ok"])
        self.assertEqual(self.typed(), [])

    def test_an_idle_session_has_no_prompt_to_answer(self):
        self.screens = [PERMISSION]
        out = self.start(session(status="idle"), COMMAND, True)
        self.assertFalse(out["ok"])
        self.assertEqual(self.ran, [])

    def test_copy_mode_is_refused_before_any_key(self):
        self.screens, self.front = [PERMISSION], "1 claude"
        self.assertFalse(self.start(session(status="waiting"), COMMAND, True)["ok"])
        self.assertEqual(self.typed(), [])

    def test_a_double_tap_presses_once(self):
        self.screens = [PERMISSION]
        self.start(session(status="waiting"), COMMAND, True)
        again = self.start(session(status="waiting"), COMMAND, True)
        self.assertFalse(again["ok"])
        self.assertEqual(self.typed(), [["Enter"]])


class Guessed(Base):
    def test_an_idle_session_gets_bang_then_the_command(self):
        self.screens = [IDLE, IDLE, SHELL_EMPTY, shell_typed("git push origin dev")]
        out = self.start(session(), "git push origin dev", False)
        self.assertEqual(out, {"ok": True, "did": "ran"})
        self.assertEqual(self.typed(), [["-l", "!"], ["-l", "git push origin dev"], ["Enter"]])

    def test_an_open_question_is_closed_first(self):
        self.screens = [QUESTION, IDLE, IDLE, SHELL_EMPTY, shell_typed("git push")]
        reads = iter([session(status="waiting")] + [session()] * 50)
        out = self.start(session(status="waiting"), "git push", False, reread=lambda: next(reads),
                         question=True)
        self.assertTrue(out["ok"])
        self.assertEqual(self.typed()[0], ["Escape"])
        self.assertEqual(self.typed()[1:], [["-l", "!"], ["-l", "git push"], ["Enter"]])

    def test_what_the_escape_did_not_close_gets_nothing_typed(self):
        self.screens = [QUESTION]
        out = self.start(session(status="waiting"), "git push", False, question=True)
        self.assertFalse(out["ok"])
        self.assertEqual(self.typed(), [["Escape"]])

    def test_a_bang_that_did_not_reach_shell_mode_is_taken_back(self):
        self.screens = [IDLE, IDLE, QUESTION]
        out = self.start(session(), "git push", False)
        self.assertFalse(out["ok"])
        self.assertEqual(self.typed(), [["-l", "!"], ["BSpace"]])

    def test_a_box_that_does_not_show_the_command_gets_no_enter(self):
        self.screens = [IDLE, IDLE, SHELL_EMPTY, shell_typed("git push --force")]
        out = self.start(session(), "git push", False)
        self.assertFalse(out["ok"])
        self.assertEqual(self.typed(), [["-l", "!"], ["-l", "git push"]])

    def test_a_permission_dialog_gets_no_escape(self):
        self.screens = [PERMISSION]
        out = self.start(session(status="waiting"), "git push", False, question=True)
        self.assertFalse(out["ok"])
        self.assertEqual(self.typed(), [])

    def test_a_draft_in_an_idle_prompt_gets_no_key(self):
        self.screens = [IDLE.replace("\n❯\n", "\n❯ half a thought\n")]
        out = self.start(session(), "git push", False)
        self.assertFalse(out["ok"])
        self.assertEqual(self.typed(), [])

    def test_a_claude_command_is_not_run_in_shell_mode(self):
        self.screens = [IDLE]
        self.assertFalse(self.start(session(), "/compact --keep-tools", False)["ok"])
        self.assertEqual(self.ran, [])

    def test_an_absolute_path_is_a_shell_command(self):
        self.screens = [IDLE, IDLE, SHELL_EMPTY, shell_typed("/home/alice/bin/sync.py now")]
        self.assertTrue(self.start(session(), "/home/alice/bin/sync.py now", False)["ok"])

    def test_a_menu_the_roster_calls_no_question_gets_no_escape(self):
        self.screens = [QUESTION]
        out = self.start(session(status="waiting"), "git push", False)
        self.assertFalse(out["ok"])
        self.assertEqual(self.typed(), [])

    def test_a_question_titled_like_a_permission_prompt_is_still_a_question(self):
        titled = QUESTION.replace(" Doorgaan?", " Do you want to proceed?")
        self.assertFalse(runcmd.permission_dialog(titled))
        self.assertTrue(runcmd.permission_dialog(PERMISSION))

    def test_nothing_is_typed_while_another_action_types(self):
        self.screens = [IDLE]
        runcmd.remotectl.KEYS.acquire()
        try:
            out = self.start(session(), "git push", False)
        finally:
            runcmd.remotectl.KEYS.release()
        self.assertFalse(out["ok"])
        self.assertEqual(self.ran, [])
        self.screens = [IDLE, IDLE, SHELL_EMPTY, shell_typed("git push")]
        self.assertTrue(self.start(session(), "git push", False)["ok"])

    def test_a_session_at_work_is_left_alone(self):
        self.screens = [IDLE]
        self.assertFalse(self.start(session(status="busy"), "git push", False)["ok"])
        self.assertEqual(self.ran, [])

    def test_a_session_that_starts_working_gets_nothing_typed(self):
        self.screens = [IDLE]
        out = self.start(session(), "git push", False, reread=lambda: session(status="busy"))
        self.assertEqual(out["reason"], "busy: busy")
        self.assertEqual(self.typed(), [])

    def test_a_pane_that_is_not_the_sessions_is_refused(self):
        jump.tmux_target = lambda pid, proc="/proc": "other:@1.%9"
        self.screens = [IDLE]
        self.assertFalse(self.start(session(), "git push", False)["ok"])
        self.assertEqual(self.ran, [])

    def test_no_multiline_command(self):
        self.screens = [IDLE]
        self.assertFalse(self.start(session(), "echo a\nrm -rf ~", False)["ok"])
        self.assertEqual(self.ran, [])


if __name__ == "__main__":
    unittest.main()
