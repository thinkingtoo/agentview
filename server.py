#!/usr/bin/env python3
"""Serve the fleet page on localhost.

Bound to 127.0.0.1 on purpose: the page shows your prompts verbatim, which is
client work, and occasionally a credential someone pasted into an error.
"""
import hashlib
import json
import os
import sqlite3
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import userbin
userbin.add()   # before the imports below: desk looks for `sheaf` as it is imported

import archive
import context
import desk
import deskrelay
import deskring
import desktable
import deskwatch
import embedder
import fleet
import hand
import jump
import log
import marks
import notes
import paste
import questions
import poll
import projects
import remotectl
import runcmd
import snapshot
import subprocess
import tickets
import sys
import threading
import time
from providers import claude, registry

HERE = Path(__file__).resolve().parent


def setting(key, default):
    try:
        return type(default)(fleet.read_config().get(key, default))
    except (ValueError, TypeError):
        return default


EXTRA_ORIGINS = "AGENTVIEW_EXTRA_ORIGINS"
DEFAULT_PORT = {"http": 80, "https": 443}


def _site(origin):
    """(scheme, host, port) of an origin written exactly, or None: http or https, a host name
    or IPv4 address, no path, query, fragment or user. A left-out port is the scheme's default;
    port 0 and an IPv6 address (`.hostname` drops its brackets) are refused, not guessed."""
    try:
        if any(c.isspace() or c in "?#\x00" for c in origin):  # `…org?` parses with an empty query
            return None
        parts = urllib.parse.urlsplit(origin)
        port = DEFAULT_PORT.get(parts.scheme) if parts.port is None else parts.port
    except ValueError:
        return None
    if (parts.scheme not in DEFAULT_PORT or not parts.hostname or "@" in parts.netloc
            or "[" in parts.netloc or not port or parts.path or parts.query or parts.fragment):
        return None
    return parts.scheme, parts.hostname, port


def extra_entries():
    """Each entry of $AGENTVIEW_EXTRA_ORIGINS (commas or spaces between them) with its site,
    None for one written wrong. Read on every request, so a test can set it."""
    return [(e, _site(e)) for e in os.environ.get(EXTRA_ORIGINS, "").replace(",", " ").split()]


def extra_origins():
    """The origins in front of this server, such as `tailscale serve`, that may reach it besides
    127.0.0.1 and localhost. Unset, there are none."""
    return {site for _, site in extra_entries() if site}


TIROIR_ROUTES = ("/api/jump", "/api/reopen")


def tiroir_origins():
    """The sites in `tiroir_origins` of config.json: tiroir pages that may raise a terminal pane
    from the browser. Only an entry written exactly as `scheme://host[:port]` counts; anything
    else, or a value that is not a list, opens nothing. Read on every request, so adding a
    tiroir is one line in the file."""
    listed = fleet.read_config().get("tiroir_origins")
    if not isinstance(listed, list):
        return set()
    return {site for entry in listed if isinstance(entry, str) and (site := _site(entry))}


def desk_roster():
    """The merge desk's two fields of the roster: the Merges button's count and the daily ring."""
    return {"merges": deskring.waiting(), "merges_ring": deskring.ring_pending()}


def build(raw=None):
    """Which index.html is on disk: the page carries the one it was served with and
    reloads itself when the roster names another (a restart, or a deploy).
    `raw` is the bytes `page()` already read, so the page and its build cannot disagree."""
    raw = (HERE / "index.html").read_bytes() if raw is None else raw
    return hashlib.sha1(raw).hexdigest()[:12]


def page():
    """The page, with the configured scale baked in.

    Substituted server-side rather than applied by script, so the page never
    renders once at the wrong size and then jumps.
    """
    raw = (HERE / "index.html").read_bytes()
    html = raw.decode("utf-8")
    return (html.replace("{{ZOOM}}", str(setting("zoom", 1.5)))
                .replace("{{HOME}}", str(Path.home()))
                .replace("{{BUILD}}", build(raw)))


_SNAP = {"files": None, "snap": None, "latest": None, "all": []}


def _snapshots():
    """Read the snapshot folder again only when a file came or went."""
    try:
        files = tuple(sorted(p.name for p in snapshot.store().glob("*.json")))
    except OSError:
        return False
    # A WezTerm that died changes the choice before any file does.
    files += tuple(snapshot.wez_guis())
    if files != _SNAP["files"]:
        snaps, boot = snapshot.load_all(), snapshot.boot_id()
        _SNAP.update(files=files, all=snaps, snap=snapshot.choose(snaps, boot, snapshot.wez_guis()),
                     latest=snapshot.latest(snaps, boot))
    return True


def saved_at():
    """When this boot last wrote down where every session lives."""
    if not _snapshots() or not _SNAP["latest"]:
        return None
    return _SNAP["latest"]["taken_at"]


def coverage(live_ids):
    """What a shutdown now would bring back, against what is running."""
    if not _snapshots() or not _SNAP["latest"]:
        return None
    snap = _SNAP["latest"]
    kept = {s["sessionId"] for s in snap["sessions"]}
    return {"taken_at": snap["taken_at"], "live": len(live_ids),
            "kept": len(live_ids & kept), "unsaved": sorted(live_ids - kept)}


def restorable(live_ids):
    """What the last boot had running that is not running now, for the button."""
    if not _snapshots():
        return None
    snap = _SNAP["snap"]
    if not snapshot.still_offered(snap, snapshot.boot_time(), time.time()):
        return None
    gone = snapshot.missing(snap, live_ids)
    clients = snapshot.tmux_clients()
    tabs = snapshot.missing_tabs(snap, clients)
    tabs += [t for t in snapshot.unseen_tmux(snapshot.live_peers(), snapshot.tmux_panes(), clients)
             if t not in tabs]
    return {"taken_at": snap["taken_at"],
            "names": [s["name"] or s["sessionId"][:8] for s in gone] + [f"tmux {t}" for t in tabs],
            **restore_run()}


_RESTORE = {"lock": threading.Lock()}   # one restore at a time
RESTORE_MARK = "--- restore "    # opens a run in the log
RESTORE_PID = "--- pid "         # the run's process, written once it is started
RESTORE_DONE = snapshot.RESTORE_DONE


def restore_log():
    return snapshot.store().parent / "restore.log"


def restore_run():
    """Whether a restore is running now, and what the last one could not open.

    The page used to say "reopening…" from the click until the sessions showed
    up, and kept saying it after a restore had ended without opening them
    (2026-12-03). The answer comes from the process and its log instead."""
    try:
        text = restore_log().read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    head, mark, run = text.rpartition(RESTORE_MARK)
    if not mark:
        return {"running": False, "failed": [], "error": ""}
    lines = run.splitlines()
    pid = next((ln[len(RESTORE_PID):].strip() for ln in lines if ln.startswith(RESTORE_PID)), "")
    # Read from /proc, not kept in memory: the restore outlives a restart of
    # the server, and a click after one would start a second restore.
    running = _restore_alive(pid)
    # One outcome per thing that did not open: a tmux tab tried twice is one,
    # and a tab never tried because WezTerm would not start is one too.
    failed = {}
    for ln in lines:
        if ln.startswith(("failed ", "skip ")):
            what = ln.split(None, 1)[1] if " " in ln else ln
            failed[what.partition(": ")[0]] = what
    error = ""
    if not running and RESTORE_DONE not in lines:
        tail = [ln for ln in lines[1:] if ln.strip() and not ln.startswith(RESTORE_PID)]
        error = tail[-1].strip() if tail else "the restore stopped before its end"
    return {"running": running, "failed": list(failed.values()), "error": error}


def _restore_alive(pid):
    if not pid.isdigit():
        return False
    try:
        argv = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    except OSError:
        return False
    # Pids are handed out again: it must still be `… snapshot.py restore`.
    return any(Path(a.decode(errors="replace")).name == "snapshot.py" and argv[i + 1:i + 2] == [b"restore"]
               for i, a in enumerate(argv))


_TITLES = {}


def _title(rec):
    """Claude's own title for a closed conversation. Names are handed out
    again during the day, so the name alone does not say which one it was."""
    sid = rec["sessionId"]
    if sid not in _TITLES:
        _TITLES[sid] = claude.last_title(claude.transcript_for(sid, rec.get("cwd") or ""))
    return _TITLES[sid]


def found(query, limit=30):
    """The search box: conversations from any day, running ones included.

    Its own request, never part of the roster poll -- the poll has to stay
    fast, and a search only runs when you type one.

    The answer says whether meaning search took part: with the embedder out
    of reach the rows are the keyword ones alone, and the page says so."""
    live = {r.get("sessionId") for r in registry.live(claude.claude_dir())}
    hits, meaning = archive.find(query, limit=limit, live=live, emb=embedder.load())
    shelves, names = fleet.config(), fleet.config_value("names", {})
    for h in hits or []:
        project = fleet.resolve_project(h["cwd"], shelves)
        h["project"] = names.get(project, project) if project else ""
    return {"query": query, "results": hits or [], "index": archive.stats(), "meaning": meaning}


_REOPEN = threading.Lock()   # asking whether it runs and opening it are one step
_OPENING = {}                # id -> when a tab was last opened for it
OPENING_GRACE = 30           # seconds; covers the moment before the new claude has a process


def reopen(sid):
    """A click on a search result: jump to the conversation if it runs, open
    it in a new WezTerm tab if it does not. Never both, and never twice.

    Clicks are answered one at a time, because the server takes them on
    threads and two that both found it closed would both open it. Running is
    asked of the same registry a live row's jump uses. A claude launched a
    moment ago is not in it yet: it shows up as a process first
    (`snapshot.starting`), and a tab that was just opened may not even have
    that, so a click inside the grace period waits as well."""
    with _REOPEN:
        return _reopen(sid)


def _reopen(sid):
    key = f"claude:{sid}"
    hit = fleet.find(key)
    if hit:
        provider, session = hit
        done = fleet.jump_to(provider, session)
        if done.get("ok") and done.get("did") != "opening":
            fleet.mark_seen(key, session)
        log.event("jumped", key=key, pid=session.get("pid"), name=session.get("name"),
                  source="search", **done)
        # Attaching a background session may answer "opening": a tab is on its
        # way and nothing is reached yet, which "jumped" would claim.
        return {"did": "jumped", **done}
    if snapshot.starting(sid) or time.time() - _OPENING.get(sid, 0) < OPENING_GRACE:
        return {"ok": True, "did": "opening"}
    _snapshots()
    rec = snapshot.revive_record(sid, _SNAP["all"], transcript=claude.transcript_for(sid, ""),
                                 name=archive.name_of(sid))
    if not rec:
        return {"ok": False, "reason": "no transcript for that conversation any more"}
    _OPENING[sid] = time.time()
    done = snapshot.revive(rec)
    if not done.get("ok"):
        _OPENING.pop(sid, None)
    log.event("revived", id=sid, name=rec.get("name"), source=rec["from"], **done)
    return {**done, "did": "opened"}


def ticket_repos():
    """repo -> the directory its Claude starts in. Only these are served."""
    got = fleet.config_value("ticket_repos", {})
    return {k: os.path.expanduser(v) for k, v in got.items() if isinstance(v, str)}


def ticket_status(repo, number):
    """"running", "closed" or "none": what a click on the ticket would find."""
    sid = tickets.session_of(repo, number)
    if not sid:
        return "none"
    if fleet.find(f"claude:{sid}"):
        return "running"
    return "closed" if claude.transcript_for(sid, ticket_repos().get(repo, "")) else "none"


def open_ticket(repo, number):
    """A click on a ticket's button: its conversation, or a new one.

    Same lock as a search result's reopen, so two clicks never start two
    conversations for one ticket."""
    cwd = ticket_repos().get(repo)
    if not cwd:
        return {"ok": False, "reason": f"{repo} is not under ticket_repos in config.json"}
    if not os.path.isdir(cwd):
        return {"ok": False, "reason": f"its directory is gone: {cwd}"}
    with _REOPEN:
        sid = tickets.session_of(repo, number)
        if sid and time.time() - _OPENING.get(sid, 0) < OPENING_GRACE:
            return {"ok": True, "did": "opening"}
        live = bool(sid and fleet.find(f"claude:{sid}"))
        known = bool(sid and claude.transcript_for(sid, cwd))
        if tickets.decide(sid, live, known) == "reopen":
            return _reopen(sid)
        info = tickets.fetch(repo, number)
        if "error" in info:
            return {"ok": False, "reason": info["error"]}
        sid = tickets.new_session_id()
        snapshot.seed_name(sid, tickets.name_for(repo, number))
        argv = tickets.command(sid, tickets.prompt(repo, number, info))
        # The tab runs in WezTerm's environment, whose PATH may lack `claude`.
        done = jump.open_tab([snapshot.claude_bin(), *argv[1:]], cwd=cwd)
        if done.get("ok"):
            tickets.remember(repo, number, sid)
            _OPENING[sid] = time.time()
        log.event("ticket-started", repo=repo, number=number, id=sid, **done)
        return {**done, "did": "started"}


def _live_procs():
    return [{**p, "started": snapshot.started_at(p["pid"])} for p in snapshot.live_peers()]


def closed_now(live_ids):
    """What this boot had running and does not any more, for the closed list."""
    if not _snapshots():
        return []
    gone = [r for r in snapshot.closed(_SNAP["all"], snapshot.boot_id(), live_ids,
                                        skip=snapshot.dismissed(), live=_live_procs())
            if claude.transcript_for(r["sessionId"], r.get("cwd") or "")]
    return [{"id": r["sessionId"], "name": r.get("name") or "", "cwd": r.get("cwd") or "",
             "title": _title(r), "at": r["last_seen"]} for r in gone]



def signs_of(roster):
    """`{track: {name: sign}}` of every track card in a roster round that carries signs."""
    return {c["raw"]: c["track"]["signs"] for c in roster.get("columns", [])
            if c.get("kind") == "track" and (c.get("track") or {}).get("signs")}


def live_tile(key):
    """The tile of one live session as the roster draws it now, or None: what a
    run button may run is what the page was shown, read again on the server."""
    with fleet.POLL:
        rows, answered, _ = fleet.live()
        data = fleet.roster(rows=rows, answered=answered)
    return next((t for col in data["columns"] for t in col["sessions"] if t.get("key") == key), None)

class Handler(BaseHTTPRequestHandler):
    def _send(self, body, ctype):
        raw = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _host_local(self):
        """The Host names this server by a loopback name and its own port. A page on a name the
        attacker controls, pointed at this machine by DNS rebinding, sends its own name here."""
        port = self.server.server_port
        names = [f"127.0.0.1:{port}", f"localhost:{port}"]
        if port == 80:  # a browser leaves the default port out
            names += ["127.0.0.1", "localhost"]
        return self.headers.get("Host", "").lower() in names  # a name is not case-sensitive

    def _host_extra(self):
        """The extra origins (`extra_origins`) whose host and port the Host names."""
        host = self.headers.get("Host", "").lower()
        return {site for site in extra_origins()
                if host == f"{site[1]}:{site[2]}"
                or (host == site[1] and site[2] == DEFAULT_PORT[site[0]])}

    def _host_ok(self):
        return self._host_local() or bool(self._host_extra())

    def _origin_ok(self):
        """No Origin is a command line or a same-origin GET. One that is sent must be this server,
        scheme, host and port compared exactly: a prefix test lets `localhost.attacker.example` in.
        Under an extra Host the Origin must be that same extra origin, and nothing else."""
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        if not self._host_local():
            return _site(origin) in self._host_extra()
        try:
            parts = urllib.parse.urlsplit(origin)
            return (parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost")
                    and (parts.port or 80) == self.server.server_port
                    and not (parts.path or parts.query or parts.fragment or parts.username))
        except ValueError:
            return False

    def _local(self):
        """A page on another origin can POST here; it cannot forge these.

        The damage would only be a switched terminal tab, but a jump is still
        an action, and actions get a guard: this server's own Origin and Host,
        and the custom header.
        """
        return self._origin_ok() and self._host_ok() and self.headers.get("X-Fleet") == "1"

    def _tiroir_origin(self):
        """The Origin of a request from a listed tiroir page for jump or reopen, else None.
        Scheme, host and port are compared exactly, and the Host must still name this server:
        the list lets a page send these two routes, it does not let a rebound name in."""
        origin = self.headers.get("Origin")
        if origin is None or self.path not in TIROIR_ROUTES or not self._host_local():
            return None
        return origin if _site(origin) in tiroir_origins() and origin == origin.strip() else None

    def end_headers(self):
        """A reply to a listed tiroir page, refusals included, names that origin, or the page
        cannot read it."""
        if getattr(self, "_cors", None):
            self.send_header("Access-Control-Allow-Origin", self._cors)
            self.send_header("Vary", "Origin")
        super().end_headers()

    def do_OPTIONS(self):
        """The preflight of a tiroir page's POST. Chrome also asks, in the same request, for
        private-network access; the answer is yes for a listed origin on these two routes only."""
        origin = self._tiroir_origin()
        if origin is None:
            log.event("refused", path=self.path, origin=self.headers.get("Origin"))
            return self.send_error(403, "not a local request")
        self._cors = origin
        self.send_response(204)
        self.send_header("Access-Control-Allow-Methods", "POST")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Fleet")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _local_get(self):
        """The text of a Paste may come out of the keyring, so its GET also needs the custom
        header, which a page on another origin cannot send without a preflight that is refused.
        do_GET has already checked the Host."""
        return self.headers.get("X-Fleet") == "1"

    def _body(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or "{}")
        if not isinstance(body, dict):  # `null`, `[]`, `1`: JSON, but nothing a route can `.get` from
            raise ValueError("expected a JSON object")
        return body

    def _answer(self, done):
        """The JSON a route answers with. A page on a listed tiroir origin reads only whether it
        worked and what was done: the command run, the working directory and a path in a reason
        stay on this machine."""
        # An origin that is exactly the one the request came to (scheme, host, port) is this server's own page.
        if getattr(self, "_cors", None) and _site(self._cors) != _site("http://" + self.headers.get("Host", "")):
            done = {k: v for k, v in done.items() if k in ("ok", "did")}
        return json.dumps(done)

    ROUTES = ("jump", "seen", "name", "line", "assign", "pin", "fold", "merge", "chime", "restore",
              "snapshot", "revive", "dismiss", "reopen", "ticket", "context", "notes", "keep",
              "paste_copied", "paste_done", "desk_page", "desk_rung", "desk_tick", "desk_discard", "remote", "run", "answer_question")

    PRIVATE = ("answer_question",)

    def _desk_post(self):
        """A POST the desk relay answers (the phone's press): the Host and Origin are judged here, the way
        `_local` judges them, but the page cannot send X-Fleet, so a POST with no Origin at all is refused instead."""
        if self.headers.get("Origin") is None or not (self._origin_ok() and self._host_ok()):
            log.event("refused", path=self.path.split("?", 1)[0], origin=self.headers.get("Origin"))
            return self.send_error(403, "not a local request")
        deskrelay.serve(self, "POST")

    def do_POST(self):
        if deskrelay.claims(self.path):
            return self._desk_post()
        origin = self._tiroir_origin()
        if origin is not None and self.headers.get("X-Fleet") == "1":
            self._cors = origin
        elif not self._local():
            log.event("refused", path=self.path, origin=self.headers.get("Origin"))
            return self.send_error(403, "not a local request")
        try:
            body = self._body()
        except ValueError:
            raw = json.dumps({"error": "expected a JSON object"}).encode("utf-8")
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            return self.wfile.write(raw)

        if self.path.startswith("/api/log"):
            return self._log(body)
        for name in self.ROUTES:
            if self.path.startswith(f"/api/{name}"):
                # Every action is written down. A tab that ends up called
                # something surprising can then be traced back to the click
                # that did it, which is exactly the trail that was missing.
                # An answer's words stay in its answer file, not in a log that is kept and read.
                shown = {k: body.get(k) for k in ("track", "id")} if name in self.PRIVATE else body
                log.event("action", what=name, asked=shown)
                with log.timed(f"action.{name}", 2.0, asked=shown):
                    return getattr(self, f"_{name}")(body)
        return self.send_error(404)

    def _log(self, body):
        """Errors from the page itself.

        A JavaScript exception used to be invisible: the poll stops, the page
        goes stale, and nothing anywhere says why.
        """
        log.event("page.error", **{k: str(v)[:2000] for k, v in body.items()
                                   if k in ("message", "stack", "source", "where")})
        self._send(json.dumps({"ok": True}), "application/json")

    def _seen(self, body):
        """You looked. That is all a click on a row without a terminal means,
        and it is enough: the tick goes, the count comes down."""
        key, stop = body.get("key"), body.get("stop")
        # `stop` is the overview's tile saying which stop's handover it showed;
        # a click without one only looks, and reads nothing.
        if not isinstance(key, str) or (stop is not None and (isinstance(stop, bool) or not isinstance(stop, int))):
            return self.send_error(400, "expected {key, stop?}")
        if not fleet.look(key, stop):
            return self.send_error(404, "no such live session")
        self._send(json.dumps({"ok": True}), "application/json")

    def _keep(self, body):
        """Pin a finished session open as a full tile, or let it shrink again.
        (`keep`, because `/api/pin` is the project's pin: this is the glossary's
        "Pin (a session)".)

        Kept with the seen marks, not in config.json: it is a click, and it
        ends with the session (`marks.forget`, on every poll). Only a
        session that is alive can be pinned, the way only one can be jumped to.
        """
        key, pinned = body.get("key"), body.get("pinned")
        if not isinstance(key, str) or not isinstance(pinned, bool):
            return self.send_error(400, "expected {key, pinned: true|false}")
        if not fleet.find(key):
            return self.send_error(404, "no such live session")
        marks.pin(key, pinned)
        self._send(json.dumps({"ok": True, "pinned": pinned}), "application/json")

    def _jump(self, body):
        key = body.get("key")
        if not isinstance(key, str):
            return self.send_error(400, "expected {key}")
        # The key names a provider and a session; the provider says whether
        # it is still alive. Only ever act on one that is.
        hit = fleet.find(key)
        if not hit:
            return self.send_error(404, "no such live session")
        provider, session = hit
        done = fleet.jump_to(provider, session)
        # Seen once the terminal was reached, not when the click arrived: a
        # jump that failed leaves what the session said unread, with the
        # reason on its tile, until the next poll. `did: opening` is a click
        # that found a tab opened moments ago and reached nothing itself.
        if done.get("ok") and done.get("did") != "opening":
            fleet.mark_seen(key, session)
        log.event("jumped", key=key, pid=session.get("pid"),
                  name=session.get("name"), **done)
        self._send(self._answer(done), "application/json")

    def _remote(self, body):
        """Put a session under Remote Control from the phone (`remotectl`): the page
        names the session, the server makes the name and types the one command."""
        key = body.get("key")
        if not isinstance(key, str):
            return self.send_error(400, "expected {key}")
        hit = fleet.find(key)
        if not hit:
            return self.send_error(404, "no such live session")
        provider, session = hit
        if provider.name != "claude":
            return self._send(json.dumps({"ok": False, "reason": f"{provider.name} sessions have no Remote Control"}),
                              "application/json")
        reread = lambda: (fleet.find(key) or (None, None))[1]
        done = remotectl.start(session, fleet.is_concierge(session), reread)
        log.event("remote", key=key, pid=session.get("pid"), name=session.get("name"), **done)
        self._send(json.dumps(done), "application/json")

    def _run(self, body):
        """The run button (`runcmd`): the page names the session and which of its
        commands (`i`, an index into its guessed commands, or none for its
        permission prompt); the command itself is read out of the roster here.
        `shown` is the command the page showed when it was confirmed: a tile
        whose command changed since is refused, never run with the new one."""
        key, i, shown = body.get("key"), body.get("i"), body.get("shown")
        if not isinstance(key, str) or not isinstance(shown, str) or \
                not (i is None or (isinstance(i, int) and not isinstance(i, bool))):
            return self.send_error(400, "expected {key, i?, shown}")
        hit = fleet.find(key)
        if not hit:
            return self.send_error(404, "no such live session")
        provider, session = hit
        if provider.name != "claude":
            return self._send(json.dumps({"ok": False, "reason": f"{provider.name} sessions cannot be typed into"}),
                              "application/json")
        tile = live_tile(key)
        if tile is None:
            return self.send_error(404, "no such tile")
        if i is None:
            stuck = tile.get("stuck") or {}
            c = stuck.get("context") or {}
            command = c.get("command") if stuck.get("source") == "permission" and c.get("copy") else None
        else:
            found = tile.get("guessedCommands") or []
            command = found[i] if 0 <= i < len(found) else None
        if not command:
            return self._send(json.dumps({"ok": False, "reason": "that command is no longer on its tile"}),
                              "application/json")
        if command != shown:
            return self._send(json.dumps({"ok": False, "reason": "its command changed since you confirmed: look again"}),
                              "application/json")
        reread = lambda: (fleet.find(key) or (None, None))[1]
        question = (tile.get("stuck") or {}).get("source") == "question"
        done = runcmd.start(session, command, i is None, reread, question=question)
        # Not the command itself: a permission prompt may carry a token inline.
        log.event("run", key=key, pid=session.get("pid"), name=session.get("name"),
                  command_sha=hashlib.sha256(command.encode()).hexdigest()[:12], permission=i is None, **done)
        self._send(json.dumps(done), "application/json")

    def _chime(self, body):
        """Ring, or stay quiet, when a session starts waiting on you.

        Lives in config.json with the pins and the labels: it is how you want
        the page to behave, and it should still be true tomorrow.
        """
        chime = body.get("chime")
        if not isinstance(chime, bool):
            return self.send_error(400, "expected {chime: true|false}")
        fleet.write_config({"chime": chime})
        self._send(json.dumps({"ok": True, "chime": chime}), "application/json")

    def _name(self, body):
        key, label = body.get("project"), body.get("label")
        if not isinstance(key, str) or not isinstance(label, str):
            return self.send_error(400, "expected {project, label}")
        # An empty label is how you take a rename back.
        self._correct(lambda config: hand.rename(config, key, label))

    def _assign(self, body):
        key, project = body.get("key"), body.get("project")
        if not isinstance(key, str) or not isinstance(project, str):
            return self.send_error(400, "expected {key, project}")
        # Empty puts it back where its directory says it belongs. A key that
        # names a project (`track:x`, `repo:…`) moves the whole project.
        self._correct(lambda config: hand.move(config, key, project, body.get("was")), project=project.strip())

    def _pin(self, body):
        self._correct(lambda config: hand.pin(config, body.get("project"), body.get("action"),
                                              body.get("with"), body.get("shown"), body.get("side")))

    def _fold(self, body):
        self._correct(lambda config: hand.merge(config, body.get("source"), body.get("target"), body.get("shown")))

    # The old path of `_fold`, for a page of the old code that is still open.
    _merge = _fold

    def _correct(self, change, **answer):
        """Make one correction to config.json -- alone, whatever else is being
        written -- or say why it makes no sense and change nothing. A request
        about a card another tab has changed since the page was drawn is 409:
        the page reads the roster again."""
        try:
            fleet.update_config(change)
        except hand.Stale as why:
            return self.send_error(409, str(why))
        except hand.Refused as why:
            return self.send_error(400, str(why))
        self._send(json.dumps({"ok": True, **answer}), "application/json")

    def _context(self, body):
        """Your own line for a project, kept under its identity. An empty one
        takes it back, and the source the roster finds takes its place."""
        project, text = body.get("project"), body.get("text")
        if not isinstance(project, str) or not isinstance(text, str):
            return self.send_error(400, "expected {project, text}")
        if projects.from_identity(project) is None:
            return self.send_error(400, "expected a project identity, like repo:host/owner/name")
        text = context.squash(text)[:context.PARAGRAPH_MAX]
        self._correct(lambda config: hand.line(config, project, text))

    def _notes(self, body):
        """A click on a card's notes link: one search of your notes."""
        query = body.get("query")
        if not isinstance(query, str):
            return self.send_error(400, "expected {query}")
        self._send(json.dumps(notes.search(query)), "application/json")

    def _paste_change(self, body, change):
        pid = body.get("id")
        if not isinstance(pid, str):
            return self.send_error(400, "expected {id}")
        try:
            changed = change(pid)
        except paste.Refused as why:
            return self.send_error(500, str(why))
        if not changed:
            return self.send_error(404, "no such Paste")
        self._send(json.dumps({"ok": True}), "application/json")

    def _answer_question(self, body):
        """A click on a question's card: write the answer where the asker waits for it."""
        try:
            questions.answer(body.get("track"), body.get("id"), body.get("choices"),
                             body.get("text", ""), body.get("no_answer", False))
        except questions.Refused as why:
            return self.send_error(why.code, str(why))
        self._send(json.dumps({"ok": True}), "application/json")

    def _desk_page(self, body):
        """The Merges button: open the merge desk's page, as `desk page` does."""
        try:
            url = desk.page()
        except desk.Refused as why:
            return self.send_error(500, str(why))
        self._send(json.dumps({"ok": True, "url": url}), "application/json")

    def _desk_tick(self, body):
        """The Merges table's button: tick the item's box on the page, as the person would; the watcher presses it."""
        key, pinned = body.get("key"), body.get("pinned")
        if not isinstance(key, str) or not isinstance(pinned, str):
            return self.send_error(400, "expected {key, pinned}")
        try:
            desktable.tick(key, pinned)
        except desktable.Refused as why:
            return self.send_error(why.code, str(why))
        except (OSError, ValueError) as why:
            return self.send_error(500, str(why))
        self._send(json.dumps({"ok": True}), "application/json")

    def _desk_discard(self, body):
        key, pinned = body.get("key"), body.get("pinned")
        if not isinstance(key, str) or not isinstance(pinned, str):
            return self.send_error(400, "expected {key, pinned}")
        try:
            desktable.discard(key, pinned)
        except desktable.Refused as why:
            return self.send_error(why.code, str(why))
        except (OSError, ValueError) as why:
            return self.send_error(500, str(why))
        self._send(json.dumps({"ok": True}), "application/json")

    def _desk_rung(self, body):
        """The page played the desk's daily ring: it is spent until tomorrow."""
        if not deskring.mark_rung():
            return self.send_error(500, "could not keep the day the desk rang")
        self._send(json.dumps({"ok": True}), "application/json")

    def _paste_copied(self, body):
        """The copy button of a Paste: it is on the clipboard now. It stays."""
        self._paste_change(body, paste.copied)

    def _paste_done(self, body):
        """The done button: you have used it, or you do not want it."""
        self._paste_change(body, paste.done)

    def _line(self, body):
        key, text = body.get("key"), body.get("text")
        if not isinstance(key, str) or not isinstance(text, str):
            return self.send_error(400, "expected {key, text}")
        text = text.strip()
        fleet.update_config(lambda config: hand.put(config, "lines", key, text))

        # The tab in the terminal has to say the same thing, or you end up
        # hunting for a session whose tab still carries the old title. A
        # session with no pid has no tab: the line in config.json is all.
        ran = []
        hit = fleet.find(key)
        if hit and isinstance(hit[1].get("pid"), int):
            ran = jump.set_title(hit[1]["pid"], hit[1].get("tmux") or "", text)
        # What was actually run on the terminal, not just what was intended:
        # an empty list here is a rename that silently did nothing.
        log.event("retitle", key=key, text=text, ran=ran)
        self._send(json.dumps({"ok": True, "ran": ran}), "application/json")

    def _restore(self, body):
        """Reopen what the last boot left running. In the background: resuming
        goes one session at a time and takes a while, and the page keeps polling."""
        out = restore_log()
        out.parent.mkdir(parents=True, exist_ok=True)
        with _RESTORE["lock"]:
            if restore_run()["running"]:
                return self._send(json.dumps({"ok": True, "log": str(out), "running": True}),
                                  "application/json")
            with open(out, "a") as fh:
                fh.write(f"{RESTORE_MARK}{time.strftime('%Y-%m-%d %H:%M:%S')}\n")
                fh.flush()
                proc = subprocess.Popen(
                    [sys.executable, str(HERE / "snapshot.py"), "restore"],
                    stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                    start_new_session=True, cwd=str(HERE))
                fh.write(f"{RESTORE_PID}{proc.pid}\n")
        self._send(json.dumps({"ok": True, "log": str(out)}), "application/json")

    def _revive(self, body):
        """Bring back one session closed earlier today, in a new WezTerm tab."""
        sid = body.get("id")
        if not isinstance(sid, str):
            return self.send_error(400, "expected {id}")
        live = {p["sessionId"] for p in snapshot.live_peers()}
        _snapshots()
        if sid in live:
            return self.send_error(409, "that session is already running")
        rec = next((r for r in snapshot.closed(_SNAP["all"], snapshot.boot_id(), live,
                                               live=_live_procs())
                    if r["sessionId"] == sid), None)
        if not rec:
            return self.send_error(404, "no closed session with that id")
        done = snapshot.revive(rec)
        log.event("revived", id=sid, name=rec.get("name"), **done)
        self._send(json.dumps(done), "application/json")

    def _reopen(self, body):
        sid = body.get("id")
        if not isinstance(sid, str) or not claude.SID_RE.match(sid):
            return self.send_error(400, "expected {id}")
        self._send(self._answer(reopen(sid)), "application/json")

    def _ticket(self, body):
        repo, number = body.get("repo"), body.get("number")
        if not isinstance(repo, str) or not isinstance(number, int) \
                or tickets.route(f"/ticket/{repo}/{number}") is None:
            return self.send_error(400, "expected {repo, number}")
        self._send(json.dumps(open_ticket(repo, number)), "application/json")

    def _dismiss(self, body):
        sid = body.get("id")
        if not isinstance(sid, str):
            return self.send_error(400, "expected {id}")
        snapshot.dismiss(sid)
        self._send(json.dumps({"ok": True}), "application/json")

    def _snapshot(self, body):
        """Save now rather than at the next 2-minute tick: the button you press
        before shutting down. A save that finds nothing moved writes no file,
        and the last one already describes this minute."""
        path = snapshot.save()
        self._send(json.dumps({"ok": True, "changed": bool(path), "taken_at": saved_at()}),
                   "application/json")

    def do_GET(self):
        # A GET carries no X-Fleet, but a page rebound onto this machine is same-origin with it
        # and could read the roster: the Host must name this server, on every route.
        if not self._host_ok():
            log.event("refused", path=self.path.split("?", 1)[0], host=self.headers.get("Host"))
            return self.send_error(403, "not a local request")
        if deskrelay.claims(self.path):
            return deskrelay.serve(self, "GET")
        if self.path.startswith("/api/roster"):
            # The round does the asking, the forgetting and the sweep
            # (`poll.py`); what is added here is Claude-only.
            data = poll.round()
            live_ids = {f["key"].partition(":")[2] for f in data["flags"]
                        if f["key"].startswith("claude:")}
            self._send(json.dumps({**data,
                                   "restore": restorable(live_ids),
                                   "closed": closed_now(live_ids),
                                   "saved": coverage(live_ids),
                                   "chime": fleet.config_value("chime", True),
                                   **desk_roster(),
                                   "build": build()}),
                       "application/json")
        elif self.path.startswith("/api/paste_text"):
            # The text of one Paste, on a click, exactly as the session left it.
            if not self._local_get():
                log.event("refused", path="/api/paste_text", origin=self.headers.get("Origin"))
                return self.send_error(403, "not a local request")
            ask = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            try:
                data = paste.text((ask.get("id") or [""])[0])
            except paste.Refused as why:
                return self.send_error(500, str(why))
            if data is None:
                return self.send_error(404, "no such Paste")
            self._send(data.decode("utf-8", "replace"), "text/plain; charset=utf-8")
        elif self.path.split("?", 1)[0] == "/api/desk_items":
            # The Merges table: one row per item on the merge desk page, in page order.
            if not self._local_get():
                log.event("refused", path="/api/desk_items", origin=self.headers.get("Origin"))
                return self.send_error(403, "not a local request")
            try:
                data = desktable.rows()
            except (OSError, ValueError) as why:
                return self.send_error(500, str(why))
            self._send(json.dumps({"items": data}), "application/json")
        elif self.path.split("?", 1)[0] == "/api/signs":
            # What each running track's workers are doing now, for claude-boss's ticket
            # graph in the goal page: {"signs": {track: {name: busy|watching|reviewing}}}.
            self._send(json.dumps({"signs": signs_of(poll.round())}), "application/json")
        elif self.path.startswith("/api/search"):
            ask = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            query = (ask.get("q") or [""])[0]
            try:
                limit = max(1, min(int((ask.get("limit") or ["30"])[0]), 100))
            except ValueError:
                limit = 30
            try:
                with log.timed("search", 1.0, query=query):
                    body = found(query, limit)
            except sqlite3.Error as exc:
                # A locked or damaged index is a message on the page, not a
                # dead request: the rest of the page has nothing to do with it.
                log.error("search", exc, query=query)
                body = {"query": query, "results": [], "error": str(exc)}
            self._send(json.dumps(body), "application/json")
        elif tickets.route(self.path):
            repo, number = tickets.route(self.path)
            if repo not in ticket_repos():
                return self.send_error(404, f"{repo} is not under ticket_repos in config.json")
            self._send(tickets.page(repo, number, tickets.fetch(repo, number), ticket_status(repo, number)),
                       "text/html; charset=utf-8")
        elif urllib.parse.urlsplit(self.path).path in ("/", "/index.html"):
            self._send(page(), "text/html; charset=utf-8")
        else:
            self.send_error(404)

    def log_message(self, *args):
        pass  # a polling page would fill the journal with noise


def main():
    p = setting("port", 8765)
    server = ThreadingHTTPServer(("127.0.0.1", p), Handler)
    # Stores written before providers existed are keyed by bare session id.
    migrated = fleet.migrate_keys()
    log.start(claude.claude_dir())
    if migrated:
        log.event("migrated", fields=migrated)
    deskwatch.start()
    print(f"fleet on http://127.0.0.1:{p}", flush=True)
    for entry, site in extra_entries():
        print(f"also     {entry}" if site else f"ignored  {entry} (not scheme://host[:port])",
              flush=True)
    print(f"log      {log.LOG}", flush=True)
    print(f"desk     {deskwatch.GH or 'no gh in the system folders: ticked merges are refused'}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
