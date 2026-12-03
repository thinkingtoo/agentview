#!/usr/bin/env python3
"""PROTOTYPE, throwaway (branch prototype/live-tickets): which ticket each worker of a track is on, live.

Question: what should agentview show so the owner sees, live, which ticket and objective each worker
of a track works on, when the workers are background sessions (`claude --bg`) or a boss's background
subagents, neither of which has a pane?

A read-only proxy in front of the running agentview (8765): it serves this worktree's index.html
(three variants, ?variant=A|B|C), passes every GET through, adds `track.live` to each track card of
/api/roster, and refuses every POST, so a click here changes nothing.

Run:  python3 prototype_live_tickets.py            -> http://127.0.0.1:8799/?variant=A
      PROTO_DEMO=1 python3 prototype_live_tickets.py   adds one made-up bg worker, marked demo
"""
import json
import os
import re
import subprocess
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

UP = "http://127.0.0.1:8765"
PORT = 8799
HERE = Path(__file__).resolve().parent
CLAUDE = Path.home() / ".claude"
BUSY_S = 90                 # a transcript written this recently: a turn in flight
STALE_S = 6 * 3600          # an unfinished subagent silent this long is an orphan, not a worker
TICKET = re.compile(r"(?i)\b(?:ticket|t)\s*0*(\d{1,3})([a-z]?)\b")
FEATURE_REF = re.compile(r"\b([a-z][a-z0-9-]*)[/ ]0*(\d{1,3})([a-z]?)\b")


def registry():
    out = {}
    for f in (CLAUDE / "sessions").glob("*.json"):
        try:
            rec = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if Path(f"/proc/{rec.get('pid')}").exists():
            out[rec.get("sessionId")] = rec
    return out


def enc(cwd):
    return re.sub(r"[/.]", "-", cwd)


def tickets_of(cwd, track):
    """{number: {file, title, status}} from the checkout's .scratch/<track>/issues, on disk or on origin/main."""
    out = {}
    folder = Path(cwd) / ".scratch" / track / "issues"
    files = {}
    if folder.is_dir():
        for p in folder.glob("*.md"):
            files[p.name] = p.read_text(errors="replace")[:20000]
    else:
        try:
            names = subprocess.run(["git", "-C", cwd, "ls-tree", "--name-only", "origin/main", f".scratch/{track}/issues/"],
                                   capture_output=True, text=True, timeout=3).stdout.split()
            for n in names:
                files[Path(n).name] = subprocess.run(["git", "-C", cwd, "show", f"origin/main:{n}"],
                                                     capture_output=True, text=True, timeout=3).stdout[:20000]
        except (OSError, subprocess.SubprocessError):
            pass
    for name, text in files.items():
        m = re.match(r"^(\d{1,4})-", name)
        if not m:
            continue
        title = next((l[2:].strip() for l in text.splitlines() if l.startswith("# ")), name)
        status = next((re.sub(r"[*_]", "", l).split(":", 1)[1].strip() for l in text.splitlines()
                       if re.match(r"^\s*[*_]*status:", l, re.I)), "")
        out[int(m.group(1))] = {"file": name, "title": re.sub(r"^\d+[a-z]?\s*[:.-]\s*", "", title), "status": status}
    return out


def resolve(text, track, tickets):
    """The ticket a worker's label names: `Ticket 09`, `T7`, `headless-workers/34`, `headless-workers 34`."""
    m = FEATURE_REF.search(text or "")
    if m and m.group(1) == track:
        n, suffix = int(m.group(2)), m.group(3)
    else:
        m = TICKET.search(text or "")
        if not m:
            return None
        n, suffix = int(m.group(1)), m.group(2)
    t = tickets.get(n) or {}
    return {"ref": f"{track}/{n:02d}{suffix}", "title": t.get("title") or "", "status": t.get("status") or "",
            "known": bool(t)}


def row_of(ticket, rows):
    """The objective row that names this ticket, if any."""
    if not ticket:
        return None
    base = re.sub(r"[a-z]$", "", ticket["ref"])
    for r in rows or []:
        if any(t.get("ref") == base for t in r.get("tickets") or []) or base in (r.get("text") or ""):
            return r.get("text")
    return None


def live_workers(col, reg):
    track = col["raw"]
    boss = next((s for s in col.get("sessions") or [] if "boss" in (s.get("tags") or [])), None)
    brec = next((r for r in reg.values() if boss and r.get("name") == boss.get("name")), None)
    cwd = (brec or {}).get("cwd") or ""
    tickets = tickets_of(cwd, track) if cwd else {}
    rows = (col.get("track") or {}).get("rows") or []
    now, out = time.time(), []
    # 1. the boss's background subagents
    if brec:
        sub = CLAUDE / "projects" / enc(cwd) / brec["sessionId"] / "subagents"
        metas = {}
        for meta in sub.glob("agent-*.meta.json"):
            try:
                m = json.loads(meta.read_text())
            except (OSError, ValueError):
                continue
            log = meta.with_name(meta.name.replace(".meta.json", ".jsonl"))
            age = now - log.stat().st_mtime if log.exists() else 1e9
            if m.get("finished") or m.get("requestShape") != "background" or age > STALE_S:
                continue
            metas[meta.name[6:-10]] = (m, age)
        reviewing = {m.get("parentAgentId") for m, _ in metas.values() if m.get("spawnDepth", 1) > 1}
        for aid, (m, age) in metas.items():
            if m.get("spawnDepth", 1) > 1:
                continue
            t = resolve(m.get("description"), track, tickets)
            out.append({"name": m.get("description") or aid, "id": aid, "kind": "subagent", "of": boss["name"],
                        "sign": "reviewing" if aid in reviewing else "busy" if age < BUSY_S else "quiet",
                        "since_min": int(age // 60), "ticket": t, "row": row_of(t, rows),
                        "label": m.get("description") or ""})
    # 2. background sessions in the track's ledger
    ledger = CLAUDE / "pm" / f"{track}.bg-workers"
    if ledger.exists():
        for line in ledger.read_text().splitlines():
            try:
                w = json.loads(line)
            except ValueError:
                continue
            rec = reg.get(w.get("sid"))
            if not rec:
                continue
            label = rec.get("name") or w.get("name")
            t = resolve(label, track, tickets)
            out.append({"name": w.get("name"), "id": w.get("jobId"), "kind": "bg", "of": boss and boss["name"],
                        "sign": "busy" if rec.get("status") == "busy" else "quiet", "since_min": 0,
                        "ticket": t, "row": row_of(t, rows), "label": label})
    # 3. one made-up background worker, so the page shows a mix (PROTO_DEMO=1)
    if os.environ.get("PROTO_DEMO") and track == "transcription-module":
        t = resolve("Ticket 13", track, tickets)
        out.append({"name": "Hassan", "id": "demo0001", "kind": "bg", "of": boss and boss["name"], "demo": True,
                    "sign": "busy", "since_min": 4, "ticket": t, "row": row_of(t, rows),
                    "label": "door tool transcribe_recording: MCP Apps button"})
    on = {}
    for w in out:
        if w.get("ticket"):
            on.setdefault(int(re.sub(r"\D", "", w["ticket"]["ref"].rsplit("/", 1)[1])), []).append(w)
    done = {n for n, v in tickets.items() if v["status"].lower().startswith(("done", "resolved", "wontfix"))}

    def lane(n, v):
        s = v["status"].lower()
        if n in on:
            return "bezig"
        if n in done:
            return "klaar"
        if s.startswith("in review"):
            return "review"
        if s.startswith("blocked"):
            need = {int(x) for x in re.findall(r"\d+", s)}
            return "klaar-om-te-starten" if need <= done else "geblokkeerd"
        return "klaar-om-te-starten"
    board = [{"ref": f"{track}/{n:02d}", "n": n, "title": v["title"], "status": v["status"], "lane": lane(n, v),
              "workers": [{"name": w["name"], "sign": w["sign"], "kind": w["kind"], "demo": w.get("demo", False)}
                          for w in on.get(n, [])]}
             for n, v in sorted(tickets.items())]
    return out, board


class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        raw = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path.split("?")[0] in ("/", "/index.html"):
            html = (HERE / "index.html").read_text().replace("{{ZOOM}}", "1.5").replace("{{HOME}}", str(Path.home())) \
                .replace("{{BUILD}}", "prototype")
            return self._send(200, html, "text/html; charset=utf-8")
        try:
            with urllib.request.urlopen(UP + self.path, timeout=10) as r:
                body, ctype = r.read(), r.headers.get("Content-Type", "application/json")
        except Exception as why:  # noqa: BLE001 - a prototype says what failed and goes on
            return self._send(502, json.dumps({"error": str(why)}))
        if self.path.startswith("/api/roster"):
            data = json.loads(body)
            data.pop("build", None)            # the live page's build would reload this one
            reg = registry()
            for col in data.get("columns", []):
                if col.get("kind") == "track":
                    col["track"]["live"], col["track"]["board"] = live_workers(col, reg)
            body = json.dumps(data).encode()
        self._send(200, body, ctype)

    def do_POST(self):
        self._send(200, json.dumps({"ok": False, "reason": "prototype: read-only, nothing was changed"}))

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"PROTOTYPE live tickets on http://127.0.0.1:{PORT}/?variant=A (B, C)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
