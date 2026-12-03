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


def gui_socket(environ=None, where=None, proc="/proc"):
    """The socket of the WezTerm GUI `wezterm cli` should talk to, or None
    when no GUI is running."""
    environ = os.environ if environ is None else environ
    where = Path(where) if where else run_dir()
    own = environ.get("WEZTERM_UNIX_SOCKET")
    if own and gui_alive(own, proc):
        return Path(own)
    display = environ.get("DISPLAY") or ""
    try:
        links = sorted(where.glob(f"*{LINK_SUFFIX}"),
                       key=lambda p: p.name != f"x11-{display}{LINK_SUFFIX}")
        socks = list(where.glob("gui-sock-*"))
    except OSError:
        return None
    for link in links:
        try:
            target = link.resolve()
        except OSError:
            continue
        if gui_alive(target, proc):
            return target
    alive = [s for s in socks if gui_alive(s, proc)]
    if not alive:
        return None
    return max(alive, key=lambda s: (s.stat().st_mtime, _gui_pid(s)))


def session_display(run=subprocess.run):
    """DISPLAY and friends as the user manager has them now, or {}."""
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
        if sep and key in DISPLAY_KEYS and value:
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
