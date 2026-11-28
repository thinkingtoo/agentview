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
  session answered its output in a new turn). A question the session waits
  on is closed with Escape first, as `remotectl` does for `/rc`; a permission
  dialog or a draft in its prompt gets no key at all. Enter is pressed only
  once the input box shows `! <command>` exactly. A Claude command (`/...`) is
  not run: shell mode would take it for a path.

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

import ask_commands
import jump
import remotectl

SETTLE = remotectl.SETTLE
HOLD = 20            # seconds a command that was sent is not sent again (a double tap)
_BUSY = threading.Lock()
_SENT = {}           # (session id, command) -> when it was sent

DASHED = "╌"
PROCEED = "Do you want to proceed?"


def _wraps_to(pieces, command):
    """True when `command` is exactly the screen lines `pieces` (each stripped)
    laid end to end, with exactly one space where the screen wrapped a line.

    Whitespace inside a line is compared as it is: `"a  b"` is not `"a b"`. A
    wrap drops the space it breaks at, so a break is accepted only where the
    command has one space: a break with none (a word longer than the line, cut)
    or with several could stand for more than one command, and is refused."""
    pieces = [p for p in pieces if p]
    command = command.strip()
    if not pieces or not command:
        return False
    at = 0
    for n, piece in enumerate(pieces):
        if n:
            if command[at:at + 1] != " " or command[at + 1:at + 2].isspace():
                return False
            at += 1
        if not command.startswith(piece, at):
            return False
        at += len(piece)
    return at == len(command)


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
    shown = [re.sub(r"^\s*│", "", line).strip() for line in lines[rules[-2] + 1:rules[-1]]]
    return _wraps_to(shown, command)


def permission_dialog(screen):
    """True when the screen shows a permission dialog of any command: "Do you
    want to proceed?" below a dashed rule. A question with the same words sits
    between `─` rules, not dashed ones."""
    lines = screen.splitlines()
    ask = next((i for i in range(len(lines) - 1, -1, -1) if lines[i].strip() == PROCEED), None)
    return ask is not None and any(lines[i].strip().startswith(DASHED) for i in range(ask))


def _input_box(screen):
    """The lines inside the last input box on screen (between two rules of `─`),
    stripped, or None."""
    lines = screen.splitlines()
    rules = [i for i, line in enumerate(lines) if line.strip().startswith("─")]
    for a, b in zip(reversed(rules[:-1]), reversed(rules[1:])):
        if b - a > 1:
            return [line.strip() for line in lines[a + 1:b]]
    return None


def shell_mode_shows(screen, command):
    """True when the input box is in shell mode and holds exactly `command`."""
    box = _input_box(screen)
    if not box or not box[0].startswith("!"):
        return False
    return _wraps_to([box[0][1:].strip()] + box[1:], command)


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


def start(s, command, permission, reread=None, run=jump._run, sleep=time.sleep, clock=time.monotonic,
          question=False):
    """Run `command` in session `s`: approve its permission prompt when
    `permission`, else type it as `! <command>`. `question` is whether the
    roster says the session waits on a question: only then may Escape close it.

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
    if not permission and ask_commands.is_claude_command(command):
        # A Claude command (`/compact ...`): shell mode would run it as a path.
        return {"ok": False, "reason": "a Claude command, not a shell command: copy it into the session"}
    sid = s.get("id")
    with _BUSY:
        if clock() - _SENT.get((sid, command), -HOLD) < HOLD:
            return {"ok": False, "reason": "sent already a moment ago"}
        _SENT[(sid, command)] = clock()
    # One action types into a pane at a time, whatever the route (`/rc` holds it too).
    if not remotectl.KEYS.acquire(blocking=False):
        out = {"ok": False, "reason": "another action is typing into a session; try again"}
    else:
        try:
            out = _approve(s, command, run) if permission else \
                _type(s, command, reread, run, sleep, clock, question)
        finally:
            remotectl.KEYS.release()
    if not out.get("ok") and not out.get("touched"):     # no key reached it: the next tap may try again
        with _BUSY:
            _SENT.pop((sid, command), None)
    out.pop("touched", None)
    return out


def _approve(s, command, run):
    pane = _pane(s)
    if not pane:
        return {"ok": False, "reason": "its tmux pane could not be confirmed"}
    why = remotectl.pane_ready(pane, run)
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


def _type(s, command, reread, run, sleep, clock, question):
    pane = _pane(s)
    if not pane:
        return {"ok": False, "reason": "its tmux pane could not be confirmed"}
    why = remotectl.pane_ready(pane, run)
    if why:
        return {"ok": False, "reason": why}
    screen = _screen(pane, run)
    if screen is None:
        return {"ok": False, "reason": "could not read its screen"}
    touched = False
    if not (s.get("status") == "idle" and remotectl.prompt_is_empty(screen)):
        # Escape only what the run replaces: a question the session is waiting on.
        # On a permission dialog Escape is "No", and on a draft it would be a key
        # nobody asked for.
        if permission_dialog(screen):
            return {"ok": False, "reason": "a permission prompt is open: answer that first"}
        if s.get("status") != "waiting" or not question:
            return {"ok": False, "reason": "its prompt is not empty"}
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
    if not _keys(pane, run, command, literal=True):
        return {"ok": False, "reason": "could not type into its pane", "touched": True}
    sleep(0.3)
    screen = _screen(pane, run)
    if screen is None or not shell_mode_shows(screen, command):
        # Enter only on the text that was meant: someone else may be typing there.
        return {"ok": False, "reason": "typed, but its input box does not show the command: not sent", "touched": True}
    if not _keys(pane, run, "Enter"):
        return {"ok": False, "reason": "could not press Enter in its pane", "touched": True}
    return {"ok": True, "did": "ran"}
