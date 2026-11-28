"""Run a session's command from the page, the phone above all: the run button.

Two kinds of command reach a tile, and running each means something different:

- **The command of a permission prompt** (`stuck.context.command`). The
  session is already waiting to run it: running it is answering "1. Yes". So
  the server presses Enter in its pane, and only when the screen shows that
  dialog with that command between its dashed rules and the cursor on
  "1. Yes". No Escape: in this dialog Escape is "No".
- **A command guessed in the session's line** (`guessedCommands`): something
  the session asked you to run. It is typed into the session as `! <command>`,
  Claude Code's shell mode, the way you would type it: it runs in the
  session's folder, the output lands in its conversation, and Claude reads it
  and carries on (seen 2026-11-28 on a test pane: `! echo ...` ran, and the
  session answered its output in a new turn). An open question is closed with
  Escape first, exactly as `remotectl` does for `/rc`.

What is typed comes from the roster on the server, never from the page: the
page names the session and which of its commands, and that is all. Every key
goes only into a pane that is confirmed to be the session's, not in copy mode,
running Claude in front, and whose screen was read just before (2026-11-28: on
a test pane a second permission prompt opened between two reads, and text
meant for the prompt went into the dialog).
"""
import re
import threading
import time

import jump
import remotectl

SETTLE = remotectl.SETTLE
HOLD = 20            # seconds a command that was sent is not sent again (a double tap)
_BUSY = threading.Lock()
_SENT = {}           # (session id, command) -> when it was sent

DASHED = "╌"
PROCEED = "Do you want to proceed?"


def _squash(text):
    """The text with every run of whitespace taken out: a long command wraps on screen."""
    return re.sub(r"\s+", "", text)


def permission_shows(screen, command):
    """True when the screen is Claude Code's permission dialog for exactly this
    command, with the cursor on "1. Yes".

    The command sits between the last two dashed rules above "Do you want to
    proceed?", and the last `❯` on screen is "1. Yes" below that question."""
    lines = screen.splitlines()
    ask = next((i for i in range(len(lines) - 1, -1, -1) if lines[i].strip() == PROCEED), None)
    if ask is None:
        return False
    cursor = [i for i, line in enumerate(lines) if line.lstrip().startswith("❯")]
    if not cursor or cursor[-1] < ask or not re.fullmatch(r"❯\s*1\.\s*Yes", lines[cursor[-1]].strip()):
        return False
    rules = [i for i in range(ask) if lines[i].strip().startswith(DASHED)]
    if len(rules) < 2:
        return False
    # A long command wraps, and Claude Code draws a `│` gutter before each of its lines
    # (seen 2026-11-28 on a three-line team-line call).
    shown = "".join(re.sub(r"^\s*│", "", line) for line in lines[rules[-2] + 1:rules[-1]])
    return bool(_squash(command)) and _squash(shown) == _squash(command)


def shell_mode_is_empty(screen):
    """True when the last prompt on screen is the input box in shell mode, empty:
    a `!` alone between two rules of `─`."""
    lines = screen.splitlines()
    at = next((i for i in range(len(lines) - 1, -1, -1) if lines[i].strip() in ("!", "❯")), None)
    if at is None or at == 0 or at == len(lines) - 1:
        return False
    rule = lambda line: line.strip().startswith("─")
    return lines[at].strip() == "!" and rule(lines[at - 1]) and rule(lines[at + 1])


def _pane(s):
    """The session's tmux pane id, or "" when it cannot be confirmed: pane ids
    repeat from one tmux server to the next, so the pane is believed only when
    the shell tmux started there is an ancestor of the session."""
    pid = s.get("pid")
    pane = str(s.get("tmux") or "").rpartition(".")[2]
    if not isinstance(pid, int) or not pane.startswith("%") or \
            jump.tmux_target(pid).rpartition(".")[2] != pane:
        return ""
    return pane


def _screen(pane, run):
    shot = run(["tmux", "capture-pane", "-p", "-t", pane])
    return shot.stdout if shot and shot.returncode == 0 else None


def _keys(pane, run, *keys, literal=False):
    got = run(["tmux", "send-keys", "-t", pane] + (["-l"] if literal else []) + list(keys))
    return bool(got) and got.returncode == 0


def start(s, command, permission, reread=None, run=jump._run, sleep=time.sleep, clock=time.monotonic):
    """Run `command` in session `s`: approve its permission prompt when
    `permission`, else type it as `! <command>`.

    `reread()` returns the session as its peer file says now (None once it is
    gone). Returns {ok, did} or {ok: False, reason}."""
    if not isinstance(command, str) or not command.strip() or "\n" in command:
        return {"ok": False, "reason": "no command to run"}
    if not s.get("tmux"):
        return {"ok": False, "reason": "not in a tmux pane"}
    if s.get("status") not in ("idle", "waiting"):
        return {"ok": False, "reason": f"busy: {s.get('status') or 'unknown'}"}
    if permission and s.get("status") != "waiting":
        return {"ok": False, "reason": "its permission prompt is no longer open"}
    sid = s.get("id")
    with _BUSY:
        if clock() - _SENT.get((sid, command), -HOLD) < HOLD:
            return {"ok": False, "reason": "sent already a moment ago"}
        _SENT[(sid, command)] = clock()
    out = _approve(s, command, run) if permission else _type(s, command, reread, run, sleep, clock)
    if not out.get("ok") and not out.get("touched"):     # no key reached it: the next tap may try again
        with _BUSY:
            _SENT.pop((sid, command), None)
    out.pop("touched", None)
    return out


def _approve(s, command, run):
    pane = _pane(s)
    if not pane:
        return {"ok": False, "reason": "its tmux pane could not be confirmed"}
    why = remotectl._pane_ready(pane, run)
    if why:
        return {"ok": False, "reason": why}
    screen = _screen(pane, run)
    if screen is None:
        return {"ok": False, "reason": "could not read its screen"}
    if not permission_shows(screen, command):
        return {"ok": False, "reason": "its screen does not show this prompt with Yes selected"}
    if not _keys(pane, run, "Enter"):
        return {"ok": False, "reason": "could not press Enter in its pane"}
    return {"ok": True, "did": "allowed"}


def _type(s, command, reread, run, sleep, clock):
    pane = _pane(s)
    if not pane:
        return {"ok": False, "reason": "its tmux pane could not be confirmed"}
    why = remotectl._pane_ready(pane, run)
    if why:
        return {"ok": False, "reason": why}
    screen = _screen(pane, run)
    if screen is None:
        return {"ok": False, "reason": "could not read its screen"}
    touched = False
    if not (s.get("status") == "idle" and remotectl.prompt_is_empty(screen)):
        # A question or a menu is open: Escape closes it, as for /rc.
        if not _keys(pane, run, "Escape"):
            return {"ok": False, "reason": "could not type into its pane"}
        touched = True
        sleep(SETTLE)
        screen = _screen(pane, run)
        if screen is None or not remotectl.prompt_is_empty(screen):
            return {"ok": False, "reason": "something is still open on its screen", "touched": touched}
    # Claude draws the same empty box while it works: only the status says it is not.
    until = clock() + SETTLE * 6
    now = reread() if reread else s
    while now and now.get("status") == "waiting" and clock() < until:
        sleep(SETTLE)
        now = reread()
    if not now or now.get("status") != "idle":
        return {"ok": False, "reason": f"busy: {(now or {}).get('status') or 'gone'}", "touched": touched}
    screen = _screen(pane, run)
    if screen is None or not remotectl.prompt_is_empty(screen):
        return {"ok": False, "reason": "something opened on its screen", "touched": touched}
    if not _keys(pane, run, "!", literal=True):
        return {"ok": False, "reason": "could not type into its pane", "touched": touched}
    sleep(0.3)
    screen = _screen(pane, run)
    if screen is None or not shell_mode_is_empty(screen):
        # Whatever took the `!`, it was not an empty shell-mode box: take it back.
        _keys(pane, run, "BSpace")
        return {"ok": False, "reason": "its prompt did not switch to shell mode", "touched": True}
    if not (_keys(pane, run, command, literal=True) and _keys(pane, run, "Enter")):
        return {"ok": False, "reason": "could not type into its pane", "touched": True}
    return {"ok": True, "did": "ran"}
