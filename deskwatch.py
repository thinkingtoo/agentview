"""The merge desk's watcher: a ticked Merge item is merged, at the commit that was reviewed, and nothing else.

`start()` runs `tick()` every few seconds on a thread of the server. A tick presses, one item at
a time from the bottom of the page up (oldest first, the newest is on top), every item that is ticked and has no result yet:

1. the PR's head must still be the item's pinned commit, else "the branch changed after the review";
2. an item handed over `--after N` waits until PR N of the same repo is merged: "#N must go in first";
3. while GitHub answers UNKNOWN it is asked again every 2 s, for up to 60 s;
4. anything but MERGEABLE is "GitHub says <state>";
5. what merging ships is read again from the base branch (`deskships`) and must be what the item showed
   at hand-over, a Merge item included: "what ships changed: ...";
6. `gh pr merge --merge --match-head-commit <pinned>`.

The result goes under the item (`deskfile.settle`); a refused press unticks the box. Every press is
two records in `merge-desk.log`: `pressing` before the first `gh` call, `merged` or `refused` after
the result is on the page. A press that has no result (the service was restarted under it) is
settled from GitHub at the next tick, before anything is pressed: merged there means `merged`
is recorded and nothing is pressed again; still open means `refused`, and the person presses again.

A ticked Install item goes through the same press (`deskinstall.press`): the same lock, the same
`pressing` record, `installed` instead of `merged`; `deskinstall.scan_if_due` runs after each tick.

One at a time holds across processes: the whole tick is under a lock file that dies with its
holder. The desk file's own lock is never held across a `gh` call.

`gh` is the absolute path found once, in the system's own folders: no entry of the service's PATH
(`~/.local/bin` leads it) is consulted when a merge is made, and the child gets that PATH too.
"""
import contextlib
import datetime
import fcntl
import json
import os
import shutil
import subprocess
import threading
import time

import desk
import deskfile
import deskinstall
import deskscan
import deskships
import fleet
import log

SYSTEM_PATH = desk.SYSTEM_PATH
GH = shutil.which("gh", path=SYSTEM_PATH)
POLL = 3            # seconds between ticks
WAIT_MAX = 60       # how long GitHub may answer UNKNOWN
WAIT_STEP = 2
POST_POLLS = 5
CANNOT = -1         # gh could not be run or timed out: what it did at GitHub is not known
CALL_TIMEOUT = 120
sleep = time.sleep
GRACE = 120         # seconds a press may still be completing at GitHub before a restart calls it not merged
LOCK = ".merge-desk.press.lock"
_warned = set()


class NotMerged(Exception):
    """The press is refused; the text says why and goes under the item."""


class TakenBack(NotMerged):
    """The person unticked or replaced the item while the press waited: nothing is written on the page."""


class Unsure(Exception):
    """GitHub could not be asked; the press stays open and is settled at a later tick."""


def gh(*args):
    """(exit code, output) of one `gh` call; (1, why) when it cannot be run."""
    if not GH or not os.path.isabs(GH):
        return 1, "gh was not found in " + SYSTEM_PATH.replace(":", ", ")
    try:
        got = subprocess.run([GH, *args], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                             timeout=CALL_TIMEOUT, env={**os.environ, "PATH": SYSTEM_PATH, "GH_PROMPT_DISABLED": "1"})
    except (OSError, ValueError, subprocess.TimeoutExpired) as err:    # ValueError: output that is not text
        return CANNOT, str(err)
    return got.returncode, (got.stdout if got.returncode == 0 else got.stdout + got.stderr).strip()


def view(repo, n):
    """The PR as GitHub answers now: state, mergeable, headRefOid, mergeCommit."""
    code, out = gh("pr", "view", str(n), "-R", repo, "--json", "state,mergeable,headRefOid,mergeCommit,baseRefName")
    if code:
        raise Unsure(desk.flatten(out, 160))
    try:
        data = json.loads(out)
        ok = isinstance(data["state"], str) and isinstance(data["headRefOid"], str) \
            and isinstance(data.get("mergeable") or "", str)
    except (ValueError, KeyError, TypeError):
        ok = False
    if not ok:
        raise Unsure("GitHub's answer could not be read")
    return data


def merge_sha(pr):
    commit = pr.get("mergeCommit")
    return (commit.get("oid") or "") if isinstance(commit, dict) else ""


def record(event, k, **fields):
    with deskfile.locked():
        desk.log(event, k, **fields)


def last_event(k):
    return next((r for r in reversed(desk.history(k)) if r["event"] in desk.PRESSED), None)


def split(k):
    repo, _, n = k.rpartition("#")
    return repo, n


def finish(k, pinned, event, text, untick=False, **fields):
    """Page and log together, under the desk lock. An item handed over again since the press began
    is not written on, and a refusal that was never about it is not logged over its `ready`."""
    with deskfile.locked():
        cur = item(k)
        same = bool(cur) and cur.pinned == pinned
        page = fields.pop("page", True)
        if same and page:
            deskfile.edit(lambda t: deskfile.settle(t, k, desk.flatten(text), untick, pinned))
        last = last_event(k)
        if event in ("merged", "installed") or not (last and last["event"] == "ready"):   # a newer hand-over already closed this press
            desk.log(event, k, **fields)


def merged_text(sha, already=False):
    when = time.strftime("%H:%M")
    return (f"Already merged as {sha[:7]}" if already and sha else "Already merged" if already
            else f"Merged as {sha[:7]}" if sha else "Merged") + f" at {when}"


@contextlib.contextmanager
def press_lock():
    path = deskfile.path().parent / LOCK
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True


def item(k):
    return next((i for i in deskfile.items() if i.key == k), None)


def check_after(k, repo):
    """Refuse while the PR this item must go after is not merged."""
    it = item(k)
    if not it or not it.after:
        return
    try:
        first = view(repo, it.after)
    except Unsure as why:
        raise NotMerged(f"GitHub could not be asked about #{it.after}: {why}") from None
    if first["state"] == "CLOSED":
        raise NotMerged(f"#{it.after} was closed without merging; hand this over again without --after")
    if first["state"] != "MERGED":
        raise NotMerged(f"#{it.after} must go in first")


def taken_back(k, pinned):
    """The person may have unticked or replaced the item while the press waited."""
    now = item(k)
    if not now or not now.ticked or now.pinned != pinned:
        raise TakenBack("the press was taken back before the merge")


def handed_over(k, pinned):
    """The `ready` record of this pinned commit: it holds the raw lines `desk ready` read and the base they were read
    from. None when there is none, or when it predates them."""
    ready = next((r for r in reversed(desk.history(k)) if r["event"] == "ready" and r.get("pinned") == pinned), None)
    lines = ready.get("ships") if ready else None
    return ready if isinstance(lines, list) and all(isinstance(l, str) for l in lines) else None


FOUND_REPOS = ["sweatshop-ai/sheaf", "thinkingtoo/agentview"]   # when config.json has no `desk_found_repos`


def vouched(repo):
    """Whether the person vouched, in `desk_found_repos` of config.json, that this repo ships only through GitHub
    workflows, which is all `deskships` can read. Anything but a list of names there, `null` too, vouches for nothing."""
    got = fleet.read_config().get("desk_found_repos", FOUND_REPOS)
    return isinstance(got, list) and all(isinstance(r, str) for r in got) and repo.lower() in {r.lower() for r in got}


def check_ships(k, repo, base, pinned):
    """Refuse when what merging ships is not what the hand-over read. Read now, just before the merge, from the
    base branch's workflow files and the commits, and compared with the lines stored at the hand-over, character
    for character: never with the text on the page, which the person and sheaf may rewrite. A Merge item that
    shows nothing must still ship nothing."""
    if not base:
        raise NotMerged("GitHub gave no base branch to read what ships from")
    ready = handed_over(k, pinned)
    if ready is None or not isinstance(ready.get("base"), str):
        raise NotMerged("no record of what ships was kept at the hand-over; hand it over again")
    if (ready.get("found") is True or ready.get("by") == deskscan.BY) and not vouched(repo):     # `found` since ticket 17, `by` for older records; the scan cannot see a deploy that runs outside GitHub
        raise NotMerged("found by the scan on a repo that may ship outside GitHub: ask the session that made the PR to hand it over")
    if ready["base"] != base:
        raise NotMerged(f"the base branch changed after the hand-over (handed over into {ready['base']}, now {base}); hand it over again")
    shown = ready["ships"]
    try:
        now = deskships.read(repo, base, pinned, gh, commits=bool(shown))
    except deskships.Unreadable as why:
        raise NotMerged(f"could not read what ships: {desk.flatten(str(why), 100).rstrip('. …')}. {deskships.HELP}.") from None      # the page cuts a line at 300: the advice must fit
    gone = deskships.changed(shown, now)
    if gone:
        raise NotMerged(f"what ships changed: {gone}")


def check_and_merge(k, pinned):
    """Make the merge or raise NotMerged. Returns (sha, already_merged)."""
    repo, n = split(k)
    pr = None
    for waited in range(WAIT_MAX // WAIT_STEP + 1):
        try:
            pr = view(repo, n)
        except Unsure as why:                               # nothing was pressed yet: refuse, the person presses again
            raise NotMerged(f"GitHub could not be asked: {why}") from None
        if pr["state"] == "MERGED":
            if pr["headRefOid"] != pinned:
                raise NotMerged(f"the PR is already merged, but at {pr['headRefOid'][:7]}, not the reviewed {pinned[:7]}")
            return merge_sha(pr), True
        if pr["state"] != "OPEN":
            raise NotMerged(f"the PR is {pr['state'].lower()}, not open")
        if pr["headRefOid"] != pinned:
            raise NotMerged(f"the branch changed after the review (reviewed {pinned[:7]}, now {pr['headRefOid'][:7]})")
        if not waited:
            check_after(k, repo)
        if pr.get("mergeable") != "UNKNOWN":
            break
        if waited < WAIT_MAX // WAIT_STEP:
            sleep(WAIT_STEP)
    if pr.get("mergeable") == "UNKNOWN":
        raise NotMerged(f"GitHub still says UNKNOWN after {WAIT_MAX} s")
    if pr.get("mergeable") != "MERGEABLE":
        raise NotMerged(f"GitHub says {pr.get('mergeable')}")
    taken_back(k, pinned)
    check_after(k, repo)                                    # handed over again with an order while we waited
    check_ships(k, repo, pr.get("baseRefName"), pinned)     # read again just before the merge, not at the start: time passed in the wait
    taken_back(k, pinned)                                   # and again: reading what ships takes seconds
    code, out = gh("pr", "merge", str(n), "-R", repo, "--merge", "--match-head-commit", pinned)
    after = view(repo, n)                                   # an unreadable answer leaves the press open
    for _ in range(POST_POLLS if code == 0 else 0):         # accepted, but GitHub may still show it open for a moment
        if after["state"] != "OPEN":
            break
        sleep(WAIT_STEP)
        after = view(repo, n)
    if code == 0 and after["state"] == "OPEN":
        raise Unsure("the merge was accepted but GitHub still shows the PR open")
    if code == CANNOT and after["state"] == "OPEN":
        raise Unsure(f"the merge call did not finish: {desk.flatten(out, 120)}")
    if after["state"] == "MERGED":
        if after["headRefOid"] != pinned:
            raise NotMerged(f"the PR is merged, but at {after['headRefOid'][:7]}, not the reviewed {pinned[:7]}")
        return merge_sha(after), False
    raise NotMerged("the merge failed: " + desk.flatten(out or f"gh exited {code}", 200))


def press(k):
    with deskfile.locked():
        it = item(k)
        last = last_event(k)
        if not it or not it.ticked or (last and last["event"] in ("pressing", "merged")):
            return
        pinned = it.pinned
        desk.log("pressing", k, pinned=pinned)
    try:
        if not pinned:
            raise NotMerged("the item names no pinned commit")
        sha, already = check_and_merge(k, pinned)
    except TakenBack as why:
        finish(k, pinned, "refused", "", False, why=str(why), page=False)
    except NotMerged as why:
        finish(k, pinned, "refused", f"Not merged: {why}", True, why=str(why))
    except Unsure as why:
        log.error("desk-press", why, key=k)
        with deskfile.locked():                                 # the grace before recovery calls it unmerged starts now,
            last = last_event(k)                                # unless a newer hand-over already closed this press
            if last and last["event"] == "pressing" and last.get("pinned") == pinned:
                desk.log("pressing", k, pinned=pinned, again=True)
    else:
        finish(k, pinned, "merged", merged_text(sha, already), sha=sha, already=already)


def age(rec):
    try:
        return time.time() - datetime.datetime.strptime(rec["at"], "%Y-%m-%dT%H:%M:%S%z").timestamp()
    except (KeyError, ValueError, TypeError):
        return float("inf")


def recover():
    """Settle each press that began and never recorded a result. Never presses."""
    last = {}
    for rec in desk.history():
        if rec["event"] in desk.STATUS:
            last[rec["key"]] = rec
    for k, rec in last.items():
        if rec["event"] != "pressing":
            continue
        if k.startswith("install:"):
            deskinstall.recover(k, rec)
            continue
        repo, n = split(k)
        try:
            pr = view(repo, n)
        except Unsure:
            continue
        pinned = rec.get("pinned", "")
        if pr["state"] == "MERGED" and pr["headRefOid"] == pinned:
            sha = merge_sha(pr)
            finish(k, pinned, "merged", merged_text(sha, already=True), sha=sha, recovered=True)
        elif pr["state"] == "MERGED":
            why = f"the PR was merged, but at {pr['headRefOid'][:7]}, not the reviewed {pinned[:7]}"
            finish(k, pinned, "refused", f"Not merged: {why}", True, why=why, recovered=True)
        elif age(rec) >= GRACE:             # a merge that reached GitHub before the crash may still be completing
            why = "the press was interrupted before it finished; GitHub shows the PR not merged"
            finish(k, pinned, "refused", f"Not merged: {why}", True, why=why, recovered=True)


def tick():
    with press_lock() as got:
        if not got:
            return
        recover()
        # A merged item stays ticked, so most ticked items are finished. One read of the page and the log
        # per tick settles which ones `press` would leave anyway; reading both per item starved the server.
        on_page = deskfile.items()
        every = [i.key for i in on_page]
        last = {}
        for rec in desk.history():
            if rec["event"] in desk.PRESSED:
                last[rec["key"]] = rec["event"]
        for k in dict.fromkeys(i.key for i in reversed(on_page) if i.ticked):     # oldest first: the newest is on top
            if every.count(k) > 1:                              # which of two is meant? press neither
                if k not in _warned:
                    _warned.add(k)
                    log.error("desk-press", ValueError("two items with one key"), key=k)
                continue
            if last.get(k) in ("pressing", "installed" if k.startswith("install:") else "merged"):
                continue                                        # what `press` checks again under the lock
            (deskinstall.press if k.startswith("install:") else press)(k)


def run():
    while True:
        try:
            tick()
            deskinstall.scan_if_due()
            deskscan.scan_if_due()
        except Exception as exc:        # a watcher that dies leaves ticked boxes unanswered
            log.error("desk-watch", exc)
        time.sleep(POLL)


def start():
    threading.Thread(target=run, name="desk-watch", daemon=True).start()
