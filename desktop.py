"""The environment a command needs to reach the screen the person is looking at.

agentview runs as a systemd user service. Two things a terminal has and the
service may not:

- **A display.** The service can start before the graphical session has put
  `DISPLAY` into the user manager, and then never has it. `wezterm start` from
  the service died with "XOpenDisplay failed", every 20 seconds, while a
  restore waited for a window that could not open (2026-12-03). The user
  manager is asked at the moment of the call, so a display that arrived later
  is found.
- **The right WezTerm.** `wezterm cli` with no `WEZTERM_UNIX_SOCKET` follows
  the link `$XDG_RUNTIME_DIR/wezterm/x11-<display>-org.wezfurlong.wezterm` and
  nothing else; it never falls back to another GUI's `gui-sock-<pid>`. When a
  WezTerm crashes the link stays behind, pointing at a dead socket, and a
  WezTerm opened afterwards with `--always-new-process` does not replace it.
  Every jump, reopen and restore then failed with "failed to connect to
  Socket(.../gui-sock-24787)" although a WezTerm was open on screen
  (2026-12-03). So the socket is chosen here and passed explicitly: the
  caller's own if its GUI is alive, else the link's if its GUI is alive, else
  the newest GUI that is alive.

`env()` is meant for the programs in `SCREEN_PROGRAMS`; a tmux server started
with it would hand `WEZTERM_UNIX_SOCKET` on to every pane.
"""
import os
import subprocess
import time
from pathlib import Path

DISPLAY_KEYS = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY")
SCREEN_PROGRAMS = frozenset({"wezterm", "wmctrl", "xdotool"})
LINK_SUFFIX = "-org.wezfurlong.wezterm"


def run_dir():
    return Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "wezterm"


def _gui_pid(sock):
    """The pid in a `gui-sock-<pid>` name, or None."""
    head, _, pid = Path(sock).name.rpartition("-")
    return int(pid) if head == "gui-sock" and pid.isdigit() else None


def gui_alive(sock, proc="/proc"):
    """Whether the WezTerm GUI that made this socket is still running. The
    command name is checked, not just the pid: pids are handed out again."""
    pid = _gui_pid(sock)
    if pid is None or not Path(sock).exists():
        return False
    try:
        return Path(proc, str(pid), "comm").read_text().strip() == "wezterm-gui"
    except OSError:
        return False


def _gui_display(sock, proc="/proc"):
    """The DISPLAY the GUI behind a socket was started on, or ""."""
    try:
        raw = Path(proc, str(_gui_pid(sock)), "environ").read_bytes()
    except OSError:
        return ""
    for item in raw.split(b"\0"):
        if item.startswith(b"DISPLAY="):
            return item[len(b"DISPLAY="):].decode(errors="replace")
    return ""


def gui_socket(environ=None, where=None, proc="/proc"):
    """The socket of the WezTerm GUI `wezterm cli` should talk to, or None
    when no GUI is running. With a DISPLAY known, a GUI on another display is
    taken only when none runs on this one."""
    environ = os.environ if environ is None else environ
    where = Path(where) if where else run_dir()
    own = environ.get("WEZTERM_UNIX_SOCKET")
    if own and gui_alive(own, proc):
        return Path(own)
    display = environ.get("DISPLAY") or ""
    try:
        links = ([where / f"x11-{display}{LINK_SUFFIX}"] if display
                 else sorted(where.glob(f"*{LINK_SUFFIX}")))
        socks = list(where.glob("gui-sock-*"))
    except OSError:
        return None
    for link in links:
        try:
            target = link.resolve(strict=True)
        except OSError:
            continue
        if gui_alive(target, proc):
            return target
    alive = []
    for sock in socks:
        if not gui_alive(sock, proc):
            continue
        try:
            mtime = sock.stat().st_mtime      # a GUI may close in between
        except OSError:
            continue
        here = not display or _gui_display(sock, proc) in ("", display)
        alive.append((here, mtime, _gui_pid(sock), sock))
    return max(alive)[3] if alive else None


def gui_pid():
    """The pid of the WezTerm GUI `wezterm cli` talks to under `env()`: the
    window to raise after a spawn there. None when there is none."""
    sock = env().get("WEZTERM_UNIX_SOCKET")
    return _gui_pid(sock) if sock else None


DISPLAY_TTL = 30      # seconds the user manager's answer is kept
_DISPLAY = {"at": None, "got": {}}


def session_display(run=subprocess.run, now=time.monotonic):
    """DISPLAY and friends as the user manager has them, or {}. Kept for
    DISPLAY_TTL: a service with no display asks on every screen command."""
    at = _DISPLAY["at"]
    if at is not None and now() - at < DISPLAY_TTL:
        return dict(_DISPLAY["got"])
    got = _ask_user_manager(run)
    _DISPLAY.update(at=now(), got=got)
    return dict(got)


def _ask_user_manager(run):
    try:
        res = run(["systemctl", "--user", "show-environment"],
                  capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return {}
    if res.returncode != 0:
        return {}
    got = {}
    for line in res.stdout.splitlines():
        key, sep, value = line.partition("=")
        # A value systemd had to quote ($'…', "…") is left out: passed on
        # as printed it would be wrong, and no value beats a wrong one.
        if sep and key in DISPLAY_KEYS and value and value[0] not in "$'\"":
            got[key] = value
    return got


def env(socket=True, environ=None, display=session_display, find=gui_socket):
    """A copy of the environment that reaches the screen: a display if the
    caller has none, and, with `socket`, the WezTerm GUI to talk to.

    `socket=False` is for `wezterm start`: a new GUI must not be pointed at
    another one's socket."""
    out = dict(os.environ if environ is None else environ)
    if not out.get("DISPLAY") and not out.get("WAYLAND_DISPLAY"):
        for key, value in display().items():
            out.setdefault(key, value)
    if socket:
        sock = find(out)
        if sock is not None and str(sock) != out.get("WEZTERM_UNIX_SOCKET"):
            out["WEZTERM_UNIX_SOCKET"] = str(sock)
            # A pane id belongs to the GUI it came from.
            out.pop("WEZTERM_PANE", None)
    return out


def env_for(argv):
    """`env()` for a command that reaches the screen, None (inherit) for any other."""
    if argv and os.path.basename(argv[0]) in SCREEN_PROGRAMS:
        return env()
    return None
