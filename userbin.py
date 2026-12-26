"""`~/.local/bin` on PATH, where `uv tool` and `pipx` put sheaf and where `claude` installs itself.

A user service has the PATH systemd held when it started, and one that starts at
boot, before the desktop session hands its own over, has only the system's
folders. Added here and not in the unit: a unit can only replace PATH, not extend
it, and not every install is started by this unit."""
import os
from pathlib import Path


def add(env=os.environ):
    """Put `~/.local/bin` last on PATH when it is not there: it shadows nothing."""
    local = str(Path.home() / ".local" / "bin")
    parts = (env.get("PATH") or os.defpath).split(os.pathsep)
    if local not in parts:
        env["PATH"] = os.pathsep.join([*parts, local])
