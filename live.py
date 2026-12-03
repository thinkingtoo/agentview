"""Which ticket each worker of a track is on, live, and the track's tickets in
lanes (ticket live-tickets/01; the shape was chosen on prototype/live-tickets).

A pane worker is found by its pane and the Roster table (`objectives.workers`);
the card hands the tickets its busy pane workers name to `card(pane=...)`.
The workers this module finds have no pane: the boss's own background
subagents, read from the meta files Claude Code writes next to the boss's
transcript, and the background sessions (`claude --bg`) claude-boss lists in
`pm/<track>.bg-workers`. Each is put on the ticket its own label names
(`Ticket 08: ...`, `<feature>/08`): the label is written by the boss when it
hands the ticket out, where a ticket's `Claimed by` and `Status` are kept by
hand and fall behind.

The tickets are those of the folder the goal's `## Tickets` section names
(`.scratch/<feature>/issues`), else of `.scratch/<track>/issues`: on disk in
the boss's main checkout, else on the remote's default branch, where a boss
that works in worktrees merges them.
"""
import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import context
import goal_page
import objectives
import projects
from providers import registry

LEDGER_READ = 1_000_000
GOAL_READ = 200_000
GIT_TIMEOUT = 5
TICKETS_MAX = 400        # tickets read per track: a ceiling against a runaway folder, not a page size

BUSY_S = 90                 # a transcript written this recently: a turn in flight
STALE_S = 6 * 3600          # an unfinished subagent silent this long is gone, not working
STATUS_LINE = re.compile(r"^\s*[_*]*status:[_*\s]*(.*?)[_*\s]*$", re.IGNORECASE)
PR = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d{1,7})\b|\bPR\s*#?(\d{1,7})\b")
PRS_MAX = 5
REVIEW = re.compile(r"^(?:in\s+)?review\b")
BLOCKED = re.compile(r"^blocked\b(?:[\s-]*by\b)?[:\s]*(.*)")
TICKET = re.compile(r"(?i)\b(?:ticket|t)\s*#?0*(\d{1,3})([a-z]?)\b")
SOURCE = re.compile(r"(\S*\.scratch/([a-z][a-z0-9-]*)/issues)/?\s*$")
AT_WORK = ("busy", "reviewing")


_kept = {}    # (checkout, feature, commit) -> {file name: text}: a branch's tickets are read once per commit
_disk = {}    # path -> (mtime_ns, size, text): a ticket on disk is read again when it changes


def forget():
    """Drop what is kept between looks (a test starts from nothing)."""
    _kept.clear()
    _disk.clear()


def _number_title(title):
    """A ticket's heading without the number it repeats: `08: Worker` -> `Worker`."""
    return re.sub(r"^\d{1,4}[a-z]?\s*[:.–-]\s*", "", title)


def _git(checkout, *args, stdin=None):
    """A git command's output in a checkout, or None when it fails or hangs."""
    try:
        done = subprocess.run(["git", "-C", str(checkout), *args], capture_output=True, text=True,
                              input=stdin, timeout=GIT_TIMEOUT, errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def _default_ref(checkout):
    """`(branch, commit)` of the remote's default branch, `main` most often, or None. One git call."""
    out = _git(checkout, "for-each-ref", "--format=%(refname) %(objectname) %(symref)",
               "refs/remotes/origin/HEAD", "refs/remotes/origin/main", "refs/remotes/origin/master")
    if out is None:
        return None
    refs = {}
    for line in out.splitlines():
        name, sha, *target = line.split(" ")
        refs[name] = (sha, target[0] if target and target[0] else None)
    head = refs.get("refs/remotes/origin/HEAD")
    for ref in ([head[1]] if head and head[1] else []) + ["refs/remotes/origin/main", "refs/remotes/origin/master"]:
        if ref in refs:
            return ref.removeprefix("refs/remotes/").split("/", 1)[1], refs[ref][0]
    return None


def _blobs(checkout, sha, paths):
    """`{path: text}` of files at a commit, read in one `git cat-file --batch`; None when it fails."""
    out = _git(checkout, "cat-file", "--batch", stdin="".join(f"{sha}:{p}\n" for p in paths))
    if out is None:
        return None
    texts, at = {}, 0
    for path in paths:
        end = out.find("\n", at)
        if end < 0:
            return None
        head = out[at:end].split(" ")
        if len(head) != 3 or head[1] != "blob":
            at = end + 1                     # `<name> missing`: no body follows
            continue
        # The size is in bytes and the text decoded: read to the blank line git ends each body with.
        size = int(head[2])
        body = out[end + 1:end + 1 + size]
        while len(body.encode("utf-8", "replace")) > size and body:
            body = body[:-1]
        texts[path] = body[:objectives.TICKET_READ]
        at = end + 1 + len(body) + 1
    return texts


def _published(checkout, feature):
    """`(branch, {file name: text})` of the feature's ticket files on the remote's
    default branch, read once per commit; None when the checkout has no such branch.
    A read that fails is not kept: the last good one stands, and the next look tries again."""
    found = _default_ref(checkout)
    if not found:
        return None
    branch, sha = found
    key = (str(checkout), feature, sha)
    if key not in _kept:
        listed = _git(checkout, "ls-tree", "--name-only", sha, f".scratch/{feature}/issues/")
        paths = [p for p in (listed or "").splitlines() if objectives.TICKET_FILE.match(p.rsplit("/", 1)[-1])]
        texts = _blobs(checkout, sha, paths[:TICKETS_MAX]) if listed is not None else None
        if texts is None:
            older = [v for k, v in _kept.items() if k[:2] == key[:2]]
            return (branch, older[0]) if older else None
        for old in [k for k in _kept if k[:2] == key[:2]]:
            del _kept[old]                  # the feature's tickets at an older commit
        _kept[key] = {p.rsplit("/", 1)[-1]: t for p, t in texts.items()}
    return branch, _kept[key]


def _read(folder, name, checkout):
    """A ticket file on disk, read again only when it changed."""
    path = folder / name
    try:
        st = path.stat()
    except OSError:
        return ""
    seen = _disk.get(str(path))
    if seen and seen[:2] == (st.st_mtime_ns, st.st_size):
        return seen[2]
    text = context.read(path, objectives.TICKET_READ, base=checkout, judge=objectives.in_scratch)
    _disk[str(path)] = (st.st_mtime_ns, st.st_size, text)
    return text


def source(track, boss_cwd):
    """`(feature, folder or None)` of the tickets the goal's `## Tickets` section names
    (a `.scratch/<feature>/issues` folder, absolute or in the boss's checkout); else `(track, None)`."""
    path = projects.pm_dir() / f"{track}.goal.md"
    text = context.read(path, GOAL_READ) if projects.regular(str(path)) else ""
    section = re.search(r"^##\s+Tickets\s*$(.*?)(?=^##\s|\Z)", text, re.MULTILINE | re.DOTALL)
    for line in (section.group(1) if section else "").splitlines():
        m = SOURCE.search(line.strip().strip("`"))
        if m:
            folder = Path(m.group(1))
            if not folder.is_absolute():
                found = projects.checkouts(boss_cwd)
                folder = found[0] / folder if found else folder
            return m.group(2), folder
    return track, None


def _files(boss_cwd, feature, folder=None):
    """`(checkout, {file name: text}, published, folder)` of the feature's ticket files: in the
    folder the goal names, or on disk in the main checkout of the boss's repository (or the
    checkout it runs in), else on the remote's default branch. `published` is `_published` of
    that checkout, `folder` the folder read on disk or None. None when no checkout has them."""
    found = [folder.parents[2]] if folder is not None and len(folder.parents) > 2 else projects.checkouts(boss_cwd)
    for checkout in found:
        here = checkout / ".scratch" / feature / "issues"
        try:
            names = sorted(p.name for p in here.iterdir() if objectives.TICKET_FILE.match(p.name))
        except OSError:
            continue
        texts = {n: _read(here, n, checkout) for n in names[:TICKETS_MAX]}
        return checkout, texts, _published(checkout, feature), here
    for checkout in found[:1]:
        published = _published(checkout, feature)
        if published:
            return checkout, published[1], published, None
    return None


def _github(checkout):
    """`owner/name` of the checkout's repository on GitHub, or None."""
    found = projects._repository(str(checkout))
    address = projects._remote(found[0]) if found else None
    return address.removeprefix("github.com/") if address and address.startswith("github.com/") else None


def _prs(text, repo):
    """`[{n, url}]` of the pull requests a ticket names, in its order, once each:
    a GitHub pull URL anywhere, or `PR 215` / `PR #215` for the ticket's own repository."""
    found = []
    for m in PR.finditer(text):
        if m.group(1):
            n = int(m.group(2))
            url = f"https://github.com/{m.group(1)}/pull/{n}"
        elif repo:
            n = int(m.group(3))
            url = f"https://github.com/{repo}/pull/{n}"
        else:
            continue
        if url not in (p["url"] for p in found):
            found.append({"n": n, "url": url})
    return found[:PRS_MAX]


def _tickets(boss_cwd, feature, folder=None):
    """`(checkout or None, {number: ticket})` of the feature's tickets, each with its `links`."""
    got = _files(boss_cwd, feature, folder)
    out = {}
    if got is None:
        return None, out
    checkout, texts, published, here = got
    repo = _github(checkout)
    for name, text in sorted(texts.items()):
        m = objectives.TICKET_FILE.match(name)
        if not text:
            continue
        t = objectives._ticket(f"{feature}/{m.group(1)}", text)
        t["links"] = {"prs": _prs(text, repo)}
        if repo and published and name in published[1]:
            t["links"]["file"] = (f"https://github.com/{repo}/blob/{quote(published[0])}/.scratch/"
                                  f"{quote(feature)}/issues/{quote(name)}")
        page = goal_page.page_of(here / name) if here else None
        if page:
            t["links"].update({"page": page["url"], **({"door": page["door"]} if "door" in page else {})})
        t["title"] = _number_title(t["title"])
        # The whole Status line: `in review` is two words, and objectives keeps the first.
        said = next((s.group(1) for s in map(STATUS_LINE.match, text.splitlines()) if s), "")
        t["said"] = said.casefold()
        t["n"] = int(m.group(1))
        out[t["n"]] = t
    return checkout, out


def _resolve(label, feature, tickets):
    """The ticket a worker's label names, as `{ref, n, title, status, links}`, or None:
    `<feature>/08`, `<feature>/10b`, `<feature> 08`, `Ticket 08`, `T8`."""
    label = label or ""
    named, suffix = [n for f, n in objectives.refs_in(label) if f == feature], ""
    tail = rf"\s*#?0*(\d{{1,3}})([a-z]?)\b"
    for form in (rf"(?<![\w/.-]){re.escape(feature)}/0*(\d{{1,3}})([a-z])\b",
                 rf"(?<![\w/-]){re.escape(feature)}\s" + tail):
        if not named:
            m = re.search(form, label)
            if m:
                named, suffix = [int(m.group(1))], m.group(2)
    if not named:
        m = TICKET.search(label)
        if not m:
            return None
        named, suffix = [int(m.group(1))], m.group(2).lower()
    n = named[0]
    t = tickets.get(n) or {}
    return {"ref": f"{feature}/{n:02d}{suffix}", "n": n, "title": t.get("title", ""),
            "status": t.get("said", ""), "links": t.get("links", {"prs": []})}


def _subagents(boss_id, boss_cwd, now):
    """`[(id, meta, seconds since its transcript moved, seconds since it started)]` of the
    boss's background subagents still at work, found beside the boss's own transcript
    (filed under the folder the boss started in, which its cwd may have left)."""
    transcript = registry.transcript_of({"sessionId": boss_id, "cwd": boss_cwd})
    out = []
    if transcript is None:
        return out
    try:
        metas = sorted((transcript.parent / boss_id / "subagents").glob("agent-*.meta.json"))
    except OSError:
        return out
    for path in metas:
        try:
            meta = json.loads(path.read_text(encoding="utf-8"))
            started = path.stat().st_mtime        # written when the agent is spawned
            moved = path.with_name(path.name.replace(".meta.json", ".jsonl")).stat().st_mtime
        except (OSError, ValueError):
            continue
        if (not isinstance(meta, dict) or meta.get("finished") or meta.get("requestShape") != "background"
                or now - moved > STALE_S):
            continue
        out.append((path.name[len("agent-"):-len(".meta.json")], meta, now - moved, now - started))
    return out


def _ledger(track):
    """The rows claude-boss wrote to `pm/<track>.bg-workers`, one per spawned background session."""
    path = projects.pm_dir() / f"{track}.bg-workers"
    if not projects.regular(str(path)):
        return []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace")[:LEDGER_READ].splitlines()
    except OSError:
        return []
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and isinstance(row.get("sid"), str):
            rows.append(row)
    return rows


def _since(stamp, now):
    """Whole minutes since an ISO time (`2026-12-03T09:10:30Z`), or None."""
    try:
        return max(0, int((now - datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).timestamp()) // 60))
    except ValueError:
        return None


def card(track, boss_id, boss_cwd, boss_name, now, sessions=None, pane=()):
    """`{"live": [...], "board": [...]}` of a running track's card. `sessions` are the
    live Claude background session records (the registry's, when not given): a ledger row
    counts only while its session lives. `pane` are the `(feature, number)` tickets the
    track's busy pane workers name: they put a ticket in Working, and are not listed."""
    feature, folder = source(track, boss_cwd)
    _, tickets = _tickets(boss_cwd, feature, folder)
    live = []
    agents = _subagents(boss_id, boss_cwd, now)
    # An agent a subagent started (spawnDepth 2) is its review: a sign on its parent, no worker of its own.
    reviewed = {m.get("parentAgentId") for _, m, _, _ in agents if m.get("spawnDepth", 1) != 1}
    for aid, meta, quiet, age in agents:
        if meta.get("spawnDepth", 1) != 1:
            continue
        label = meta.get("description") or ""
        live.append(_worker(aid, label or aid, "subagent", boss_name, label, feature, tickets,
                            sign="reviewing" if aid in reviewed else "busy" if quiet < BUSY_S else "quiet",
                            since_min=int(quiet // 60), age_min=int(age // 60)))
    if sessions is None:
        sessions = [r for r in registry.live() if r.get("kind") == "bg"]
    alive = {r.get("sessionId"): r for r in sessions}
    for row in _ledger(track):
        rec = alive.get(row["sid"])
        if rec is None:
            continue
        name = row.get("name") or rec.get("name") or row["sid"]
        # The session's own name first: the boss renames a worker for its ticket.
        live.append(_worker(row.get("jobId") or row["sid"], name, "bg", boss_name, rec.get("name") or name,
                            feature, tickets, sign="busy" if rec.get("status") == "busy" else "quiet",
                            since_min=None, age_min=_since(row.get("spawned_at"), now)))
    on_panes = {n for f, n in pane if f == feature}
    return {"live": live, "board": _board(feature, tickets, live, on_panes, boss_cwd)}


def _worker(wid, name, kind, boss_name, label, feature, tickets, **state):
    return {"id": wid, "name": name, "kind": kind, "of": boss_name, **state,
            "label": label, "ticket": _resolve(label, feature, tickets)}


def _open_elsewhere(boss_cwd, feature, number):
    """Whether ticket `<feature>/<number>` of another feature is still open (or cannot be read:
    a blocker nobody can see is not lifted)."""
    for checkout in projects.checkouts(boss_cwd)[:1]:
        found = objectives._find(checkout, feature, number)
        if found:
            return objectives.is_open(objectives._ticket(f"{feature}/{found[0]}", found[1]))
    return True


def _lane(feature, ticket, on, tickets, boss_cwd):
    """working (a worker at work on it), review, done, blocked (by a ticket still open, or by
    its own Status with no ticket named), or ready. A worker at work beats the Status, which
    is kept by hand; a quiet worker's label does not keep a closed ticket in Working."""
    signs = {w["sign"] for w in on}
    if "reviewing" in signs:
        return "review"
    if signs & set(AT_WORK) or (on and objectives.is_open(ticket)):
        return "working"
    if not objectives.is_open(ticket):
        return "done"
    if REVIEW.match(ticket["said"]):
        return "review"
    named = objectives.blockers(feature, ticket)
    said = BLOCKED.match(ticket["said"])
    if not named and said:                 # `Status: blocked-by 04, 05`: the blockers in the Status line
        named = objectives.blockers(feature, {"blocked_by": said.group(1)})
    waits = [(f, n) for f, n in named
             if (f == feature and (n not in tickets or objectives.is_open(tickets[n])))
             or (f != feature and _open_elsewhere(boss_cwd, f, n))]
    return "blocked" if waits or (not named and said) else "ready"


def _board(feature, tickets, live, on_panes, boss_cwd):
    """The feature's tickets in their order, each with its lane and the live workers on it."""
    out = []
    for n, t in sorted(tickets.items()):
        on = [{"name": w["name"], "sign": w["sign"], "kind": w["kind"]}
              for w in live if w["ticket"] and w["ticket"]["n"] == n]
        if n in on_panes and objectives.is_open(t):     # a roster task outlives its closed ticket
            on.append({"name": "", "sign": "busy", "kind": "pane"})
        out.append({"ref": t["ref"], "n": n, "title": t["title"], "status": t["said"], "links": t["links"],
                    "lane": _lane(feature, t, on, tickets, boss_cwd),
                    "workers": [w for w in on if w["kind"] != "pane"]})
    return out
