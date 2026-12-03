"""Which ticket each worker of a track is on, live, and the track's tickets in
lanes (ticket live-tickets/01; the shape was chosen on prototype/live-tickets).

A pane worker is found by its pane and the Roster table (`objectives.workers`).
The workers this module finds have no pane: the boss's own background
subagents, read from the meta files Claude Code writes next to the boss's
transcript, and the background sessions (`claude --bg`) claude-boss lists in
`pm/<track>.bg-workers`. Each is put on the ticket its own label names
(`Ticket 08: ...`, `<track>/08`): the label is written by the boss when it
hands the ticket out, where a ticket's `Claimed by` and `Status` are kept by
hand and fall behind.
"""
import json
import re
import subprocess
from urllib.parse import quote

import context
import goal_page
import objectives
import projects
from providers import claude, registry

LEDGER_READ = 1_000_000
GIT_TIMEOUT = 3
TICKETS_MAX = 60         # tickets read per track

BUSY_S = 90                 # a transcript written this recently: a turn in flight
STALE_S = 6 * 3600          # an unfinished subagent silent this long is gone, not working
STATUS_LINE = re.compile(r"^\s*[_*]*status:[_*\s]*(.*?)[_*\s]*$", re.IGNORECASE)
PR = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d{1,7})\b|\bPR\s*#?(\d{1,7})\b")
PRS_MAX = 5
REVIEW = re.compile(r"^(?:in\s+)?review\b")
TICKET = re.compile(r"(?i)\b(?:ticket|t)\s*#?0*(\d{1,3})([a-z]?)\b")


_kept = {}   # (checkout, track, commit) -> {file name: text}: a branch's tickets are read once per commit


def forget():
    """Drop what is kept between looks (a test starts from nothing)."""
    _kept.clear()


def _number_title(title):
    """A ticket's heading without the number it repeats: `08: Worker` -> `Worker`."""
    return re.sub(r"^\d{1,4}[a-z]?\s*[:.–-]\s*", "", title)


def _git(checkout, *args):
    """A git command's output in a checkout, or None when it fails or hangs."""
    try:
        done = subprocess.run(["git", "-C", str(checkout), *args], capture_output=True, text=True,
                              timeout=GIT_TIMEOUT, errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def _default_ref(checkout):
    """The remote's default branch as a ref, `refs/remotes/origin/main` most often, or None."""
    head = (_git(checkout, "symbolic-ref", "-q", "refs/remotes/origin/HEAD") or "").strip()
    for ref in (head, "refs/remotes/origin/main", "refs/remotes/origin/master"):
        if ref and _git(checkout, "rev-parse", "--verify", "-q", ref + "^{commit}"):
            return ref
    return None


def _published(checkout, track):
    """`(branch, {file name: text})` of the track's ticket files on the remote's
    default branch, read once per commit; None when the checkout has no such branch."""
    ref = _default_ref(checkout)
    sha = ref and (_git(checkout, "rev-parse", ref) or "").strip()
    if not sha:
        return None
    key = (str(checkout), track, sha)
    if key not in _kept:
        listed = _git(checkout, "ls-tree", "--name-only", sha, f".scratch/{track}/issues/") or ""
        texts = {}
        for path in [p for p in listed.splitlines() if objectives.TICKET_FILE.match(p.rsplit("/", 1)[-1])][:TICKETS_MAX]:
            texts[path.rsplit("/", 1)[-1]] = (_git(checkout, "show", f"{sha}:{path}") or "")[:objectives.TICKET_READ]
        for old in [k for k in _kept if k[:2] == key[:2]]:
            del _kept[old]                  # the track's tickets at an older commit
        _kept[key] = texts
    return ref.removeprefix("refs/remotes/").split("/", 1)[1], _kept[key]


def _files(boss_cwd, track):
    """`(checkout, {file name: text}, published, folder)` of the track's ticket files: on disk
    in the main checkout of the boss's repository (or the checkout it runs in), else
    on the remote's default branch, where a boss that works in worktrees merges them.
    `published` is `_published` of that checkout, `folder` the folder read on disk
    or None. None when no checkout has them."""
    found = projects.checkouts(boss_cwd)
    for checkout in found:
        folder = checkout / ".scratch" / track / "issues"
        try:
            names = sorted(p.name for p in folder.iterdir() if objectives.TICKET_FILE.match(p.name))
        except OSError:
            continue
        texts = {n: context.read(folder / n, objectives.TICKET_READ, base=checkout, judge=objectives.in_scratch)
                 for n in names[:TICKETS_MAX]}
        return checkout, texts, _published(checkout, track), folder
    for checkout in found[:1]:
        published = _published(checkout, track)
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
            url = f"https://github.com/{m.group(1)}/pull/{int(m.group(2))}"
            n = int(m.group(2))
        elif repo:
            n = int(m.group(3))
            url = f"https://github.com/{repo}/pull/{n}"
        else:
            continue
        if url not in (p["url"] for p in found):
            found.append({"n": n, "url": url})
    return found[:PRS_MAX]


def _tickets(boss_cwd, track):
    """`{number: ticket}` of the track's tickets, each with its `links`."""
    got = _files(boss_cwd, track)
    out = {}
    if got is None:
        return out
    checkout, texts, published, folder = got
    repo = _github(checkout)
    for name, text in sorted(texts.items())[:TICKETS_MAX]:
        m = objectives.TICKET_FILE.match(name)
        if not text:
            continue
        t = objectives._ticket(f"{track}/{m.group(1)}", text)
        t["links"] = {"prs": _prs(text, repo)}
        if repo and published and name in published[1]:
            t["links"]["file"] = (f"https://github.com/{repo}/blob/{quote(published[0])}/.scratch/"
                                  f"{quote(track)}/issues/{quote(name)}")
        page = goal_page.page_of(folder / name) if folder else None
        if page:
            t["links"].update({"page": page["url"], **({"door": page["door"]} if "door" in page else {})})
        t["title"] = _number_title(t["title"])
        # The whole Status line: `in review` is two words, and objectives keeps the first.
        said = next((m.group(1) for m in map(STATUS_LINE.match, text.splitlines()) if m), "")
        t["said"] = said.casefold()
        t["n"] = int(m.group(1))
        out[t["n"]] = t
    return out


def _resolve(label, track, tickets):
    """The ticket a worker's label names, as `{ref, title, status}`, or None."""
    named = [n for f, n in objectives.refs_in(label or "") if f == track]
    suffix = ""
    spaced = re.search(rf"(?<![\w/-]){re.escape(track)}\s+#?0*(\d{{1,3}})([a-z]?)\b", label or "")
    if not named and spaced:
        named, suffix = [int(spaced.group(1))], spaced.group(2)
    if not named:
        m = TICKET.search(label or "")
        if not m:
            return None
        named, suffix = [int(m.group(1))], m.group(2).lower()
    n = named[0]
    t = tickets.get(n) or {}
    return {"ref": f"{track}/{n:02d}{suffix}", "n": n, "title": t.get("title", ""),
            "status": t.get("said", ""), "links": t.get("links", {"prs": []})}


def _subagents(boss_id, boss_cwd, now):
    """`[(id, meta, seconds since its transcript moved)]` of the boss's background
    subagents still at work."""
    folder = claude.claude_dir() / "projects" / registry._encode(boss_cwd) / boss_id / "subagents"
    out = []
    try:
        metas = sorted(folder.glob("agent-*.meta.json"))
    except OSError:
        return out
    for path in metas:
        try:
            meta = json.loads(path.read_text(encoding="utf-8"))
            moved = path.with_name(path.name.replace(".meta.json", ".jsonl")).stat().st_mtime
        except (OSError, ValueError):
            continue
        if (not isinstance(meta, dict) or meta.get("finished") or meta.get("requestShape") != "background"
                or now - moved > STALE_S):
            continue
        out.append((path.name[len("agent-"):-len(".meta.json")], meta, now - moved))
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


def card(track, boss_id, boss_cwd, boss_name, now, sessions=None):
    """`{"live": [...], "board": [...]}` of a running track's card. `sessions` are
    the live session records (the registry's, when not given): a ledger row counts
    only while its session lives."""
    tickets = _tickets(boss_cwd, track)
    live = []
    agents = _subagents(boss_id, boss_cwd, now)
    # An agent a subagent started (spawnDepth 2) is its review: a sign on its parent, no worker of its own.
    reviewed = {m.get("parentAgentId") for _, m, _ in agents if m.get("spawnDepth", 1) != 1}
    for aid, meta, age in agents:
        if meta.get("spawnDepth", 1) != 1:
            continue
        label = meta.get("description") or ""
        live.append({"id": aid, "name": label or aid, "kind": "subagent", "of": boss_name,
                     "sign": "reviewing" if aid in reviewed else "busy" if age < BUSY_S else "quiet", "since_min": int(age // 60),
                     "label": label, "ticket": _resolve(label, track, tickets)})
    alive = {r.get("sessionId"): r for r in (registry.live() if sessions is None else sessions)}
    for row in _ledger(track):
        rec = alive.get(row["sid"])
        if rec is None:
            continue
        name = row.get("name") or rec.get("name") or row["sid"]
        # The session's own name first: the boss renames a worker for its ticket.
        label = rec.get("name") or name
        live.append({"id": row.get("jobId") or row["sid"], "name": name, "kind": "bg", "of": boss_name,
                     "sign": "busy" if rec.get("status") == "busy" else "quiet", "since_min": None,
                     "label": label, "ticket": _resolve(label, track, tickets)})
    return {"live": live, "board": _board(track, tickets, live)}


def _lane(track, ticket, on, tickets):
    """working (a live worker is on it), done, review, blocked (by a ticket still
    open), or ready. A live worker beats the Status: the Status is kept by hand."""
    if on:
        return "working"
    if not objectives.is_open(ticket):
        return "done"
    if REVIEW.match(ticket["said"]):
        return "review"
    waits = [n for f, n in objectives.blockers(track, ticket) if f == track
             and n in tickets and objectives.is_open(tickets[n])]
    return "blocked" if waits else "ready"


def _board(track, tickets, live):
    """The track's tickets in their order, each with its lane and the live workers on it."""
    out = []
    for n, t in sorted(tickets.items()):
        on = [{"name": w["name"], "sign": w["sign"], "kind": w["kind"]}
              for w in live if w["ticket"] and w["ticket"]["n"] == n]
        out.append({"ref": t["ref"], "n": n, "title": t["title"], "status": t["said"], "links": t["links"],
                    "lane": _lane(track, t, on, tickets), "workers": on})
    return out
