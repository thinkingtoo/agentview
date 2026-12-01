"""Questions a session put to the person with `boss-ask` (the claude-boss plugin).

One question each, in `<claude config>/pm/questions/<track>/`:

    <id>.json         written by `boss-ask`: {"v": 1, "id", "track", "sid", "asker", "asked_at",
                       "text", "multi", "options": [{"label", "description"?, "recommended"?}]}
    <id>.answer.json  written here, once: {"v": 1, "id", "answered_at", "choices": [label],
                       "text", "no_answer"}

A question is open while it has no answer file. It is a card on the page, and the
row of `sid`, the session that asked, rings. The files are read as untrusted: a
file that is not a question is no card. Any session of the machine can write
here, so an answer is a choice, never consent.
"""
import contextlib
import fcntl
import json
import math
import os
import re
import stat
import tempfile
import time

import lines
import projects

TRACK = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}")     # no dot: `<id>.answer` is a file
MAX_BYTES = 256 * 1024     # `boss-ask` allows about 8,000 characters, each at most 12 bytes once escaped
TEXT_MAX = 4000


class Refused(Exception):
    """An answer that was not written: an HTTP `code`, and why."""

    def __init__(self, code, why):
        super().__init__(why)
        self.code = code


def store():
    return projects.pm_dir() / "questions"


def _plain(track, qid):
    return (isinstance(track, str) and isinstance(qid, str) and TRACK.fullmatch(track) is not None
            and ".." not in track and ID.fullmatch(qid) is not None)


def _option(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get("label"), str) or not raw["label"]:
        raise ValueError("not an option")
    description = raw.get("description")
    return {"label": raw["label"], "description": description if isinstance(description, str) else "",
            "recommended": raw.get("recommended") is True}


def _read(path, bounded=False):
    """The question in this file, or None when it holds none.

    `bounded`: give up after a deadline, for the read made on every poll. A click, which holds only
    its own lock, reads without waiting on the file."""
    read = lines.read_bounded if bounded else lines.read_plain
    return _parse(path, read(str(path), MAX_BYTES + 1))


def _parse(path, data):
    if data is None or len(data) > MAX_BYTES:
        return None
    try:
        raw = json.loads(data)
        if raw["id"] != path.stem or not isinstance(raw["text"], str) or not raw["text"]:
            return None
        asked_at = raw.get("asked_at")
        return {"track": path.parent.name, "id": path.stem, "sid": str(raw.get("sid") or ""),
                "asker": str(raw.get("asker") or ""),
                "asked_at": asked_at if isinstance(asked_at, (int, float)) and math.isfinite(asked_at) else 0,
                "text": raw["text"], "multi": raw.get("multi") is True,
                "options": [_option(o) for o in raw["options"]]}
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return None


def _answer_path(path):
    return path.with_name(path.stem + ".answer.json")


# The open cards the last poll drew, by path. A read that gives up is not a question answered or
# withdrawn: the card it had stays, so a half-typed answer is not lost (headless-workers 27).
_held = {}


def waiting(root=None):
    """Every open question, oldest first."""
    root = root or store()
    found, now_held = [], {}
    try:
        paths = list(root.glob("*/*.json"))
    except OSError:
        return []
    for path in paths:
        if _plain(path.parent.name, path.stem) and not os.path.lexists(_answer_path(path)):
            data = lines.read_bounded(str(path), MAX_BYTES + 1)
            # None: the read gave up (or the file is no plain file). The file is still here and
            # not answered, so the card it had stays.
            # (a directory or a pipe in its place gave up too, but holds no question: no card)
            stalled = data is None and path.is_file()
            question = _held.get(path) if stalled else _parse(path, data)
            if question:
                found.append(question)
                now_held[path] = question
    for path in [p for p in _held if root in p.parents]:     # another root's cards are not this poll's to drop
        del _held[path]
    _held.update(now_held)
    found.sort(key=lambda q: (q["asked_at"], q["track"], q["id"]))
    return found


@contextlib.contextmanager
def _locked(folder):
    """The lock `boss-ask` holds while it withdraws: a question is not answered and withdrawn both."""
    # Opened without waiting: a FIFO named `.lock` would hold the click for ever, and only a
    # regular file is a lock.
    try:
        fd = os.open(folder / ".lock", os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NONBLOCK | os.O_NOCTTY, 0o666)
    except FileNotFoundError:
        raise Refused(404, "no such question") from None
    except OSError as err:
        raise Refused(500, f"could not lock the question: {err.strerror}") from None
    held = os.fdopen(fd, "a")
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Refused(500, "could not lock the question: not a plain file")
    except BaseException:
        held.close()
        raise
    with held:
        fcntl.flock(held, fcntl.LOCK_EX)    # released on close
        yield


def answer(track, qid, choices=None, text="", no_answer=False, root=None):
    """Write the answer beside the question, once. `Refused` otherwise."""
    if not _plain(track, qid):
        raise Refused(400, "expected {track, id}")
    choices = [] if choices is None else choices
    if (not isinstance(choices, list) or not all(isinstance(c, str) for c in choices)
            or not isinstance(text, str) or not isinstance(no_answer, bool)):
        raise Refused(400, "expected {choices, text, no_answer}")
    text = text.strip()
    path = (root or store()) / track / f"{qid}.json"
    with _locked(path.parent):
        _write_answer(path, qid, choices, text, no_answer)


def _write_answer(path, qid, choices, text, no_answer):
    """The checks against the question, then the file. Called with the lock held."""
    question = _read(path)
    if question is None:
        raise Refused(404, "no such question")
    labels = [o["label"] for o in question["options"]]
    if (len(set(choices)) != len(choices) or any(c not in labels for c in choices)
            or (len(choices) > 1 and not question["multi"])):
        raise Refused(400, "not what the question offers")
    if len(text) > TEXT_MAX:
        raise Refused(400, f"the text is at most {TEXT_MAX} characters")
    if no_answer and choices:
        raise Refused(400, "no answer, or a choice")
    if not (choices or text or no_answer):
        raise Refused(400, "nothing chosen or typed")
    body = {"v": 1, "id": qid, "answered_at": time.time(), "choices": choices, "text": text,
            "no_answer": no_answer}
    # Written beside and linked in: `boss-ask --wait` never reads half a file, and the first click wins.
    try:
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".answer-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                json.dump(body, out)
            os.link(tmp, _answer_path(path))
        finally:
            os.unlink(tmp)
    except FileExistsError:
        raise Refused(409, "answered already") from None
    except OSError as err:
        raise Refused(500, f"could not write the answer: {err.strerror}") from None
