"""What a track card shows live: which ticket each worker without a pane is on,
and the track's tickets in lanes (ticket live-tickets/01, prototype/live-tickets)."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import live
from providers import registry

TRACK = "shop"
BOSS = "b0550000-0000-0000-0000-000000000001"
NOW = 1_000_000.0


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})


class Fixture(unittest.TestCase):
    def setUp(self):
        self.disk = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.disk, True)
        self.cfg = self.disk / "dot-claude"
        (self.cfg / "sessions").mkdir(parents=True)
        (self.cfg / "pm").mkdir()
        was = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.cfg)
        self.addCleanup(lambda: os.environ.pop("CLAUDE_CONFIG_DIR") if was is None
                        else os.environ.__setitem__("CLAUDE_CONFIG_DIR", was))
        live.forget()
        self.addCleanup(live.forget)
        self.repo = self.disk / "shop"
        self.issues = self.repo / ".scratch" / TRACK / "issues"
        self.issues.mkdir(parents=True)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "remote", "add", "origin", "git@github.com:acme/shop.git")
        self.subagents = self.cfg / "projects" / registry._encode(str(self.repo)) / BOSS / "subagents"
        self.subagents.mkdir(parents=True)

    def ticket(self, name, title, status="ready", more=""):
        (self.issues / name).write_text(f"# {title}\n\n**Status:** {status}\n{more}\n")

    def subagent(self, aid, description, age=10, **meta):
        rec = {"agentType": "general-purpose", "description": description,
               "requestShape": "background", "spawnDepth": 1, **meta}
        (self.subagents / f"agent-{aid}.meta.json").write_text(json.dumps(rec))
        log = self.subagents / f"agent-{aid}.jsonl"
        log.write_text("{}\n")
        os.utime(log, (NOW - age, NOW - age))

    def card(self, sessions=()):
        return live.card(TRACK, BOSS, str(self.repo), "Reem", now=NOW, sessions=list(sessions))

    def ledger(self, *rows):
        (self.cfg / "pm" / f"{TRACK}.bg-workers").write_text(
            "".join(json.dumps(r) + "\n" for r in rows) + "not json\n")


class LiveWorkers(Fixture):
    def test_a_background_subagent_of_the_boss_is_on_the_ticket_its_description_names(self):
        self.ticket("08-retry.md", "08: Worker: the retry table")
        self.subagent("a1", "Ticket 08: retry table")
        got = self.card()["live"]
        self.assertEqual([(w["kind"], w["of"], w["sign"], w["ticket"]["ref"], w["ticket"]["title"])
                          for w in got],
                         [("subagent", "Reem", "busy", "shop/08", "Worker: the retry table")])

    def test_finished_foreground_and_long_silent_subagents_are_not_at_work(self):
        self.subagent("done", "Ticket 01: x", finished=True)
        self.subagent("fg", "Ticket 02: y", requestShape="foreground")
        self.subagent("old", "Ticket 03: z", age=7 * 3600)
        self.subagent("on", "Ticket 04: w", age=600)
        self.assertEqual([(w["id"], w["sign"], w["since_min"]) for w in self.card()["live"]],
                         [("on", "quiet", 10)])

    def test_a_reviewer_under_a_worker_shows_on_the_worker_and_not_as_a_worker(self):
        self.subagent("w1", "Ticket 05: build", age=300)
        self.subagent("r1", "review ticket 05", spawnDepth=2, parentAgentId="w1")
        self.assertEqual([(w["id"], w["sign"]) for w in self.card()["live"]], [("w1", "reviewing")])

    def test_a_label_without_a_ticket_still_shows_the_worker_with_no_ticket(self):
        self.subagent("x", "look into the flaky test")
        got = self.card()["live"]
        self.assertEqual([(w["label"], w["ticket"]) for w in got], [("look into the flaky test", None)])

    def test_a_ticket_named_as_track_slash_number_and_a_letter_suffix_both_resolve(self):
        self.ticket("10-stage.md", "10: The module's stage")
        self.subagent("a", "shop/10 stage")
        self.subagent("b", "Ticket 10b: Memorizer in stage")
        self.assertEqual(sorted((w["ticket"]["ref"], w["ticket"]["title"]) for w in self.card()["live"]),
                         [("shop/10", "The module's stage"), ("shop/10b", "The module's stage")])

    def test_a_background_session_in_the_tracks_ledger_is_on_the_ticket_its_name_names(self):
        self.ticket("13-door.md", "13: Door tool")
        self.ledger({"sid": "s-hassan", "jobId": "j1", "name": "Hassan", "role": "worker"},
                    {"sid": "s-gone", "jobId": "j2", "name": "Gone"})
        got = self.card([{"sessionId": "s-hassan", "name": "shop 13 door tool", "status": "busy", "kind": "bg"},
                         {"sessionId": "s-other", "name": "Ticket 01", "status": "busy", "kind": "bg"}])["live"]
        self.assertEqual([(w["name"], w["kind"], w["sign"], w["ticket"]["ref"]) for w in got],
                         [("Hassan", "bg", "busy", "shop/13")])

    def test_a_background_session_at_rest_is_quiet(self):
        self.ledger({"sid": "s1", "jobId": "j1", "name": "Ida"})
        got = self.card([{"sessionId": "s1", "name": "Ida", "status": "idle", "kind": "bg"}])["live"]
        self.assertEqual([(w["name"], w["sign"], w["ticket"]) for w in got], [("Ida", "quiet", None)])


class Board(Fixture):
    def test_each_ticket_has_a_lane_from_its_workers_status_and_blockers(self):
        self.ticket("01-a.md", "01: A", "done")
        self.ticket("02-b.md", "02: B", "in review")
        self.ticket("03-c.md", "03: C", "blocked", "**Blocked by:** 01")
        self.ticket("04-d.md", "04: D", "blocked", "**Blocked by:** 02, 03")
        self.ticket("05-e.md", "05: E", "ready")
        self.ticket("06-f.md", "06: F", "blocked", "**Blocked by:** 02")
        self.subagent("w", "Ticket 06: F")
        self.assertEqual([(t["ref"], t["lane"], [w["name"] for w in t["workers"]]) for t in self.card()["board"]],
                         [("shop/01", "done", []), ("shop/02", "review", []), ("shop/03", "ready", []),
                          ("shop/04", "blocked", []), ("shop/05", "ready", []),
                          ("shop/06", "working", ["Ticket 06: F"])])

    def test_tickets_not_on_disk_are_read_from_the_remotes_default_branch(self):
        self.ticket("07-g.md", "07: G", "ready")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "tickets")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(self.repo, "rm", "-rq", ".scratch")
        self.assertFalse(self.issues.exists())
        self.subagent("w", "Ticket 07")
        got = self.card()
        self.assertEqual([(t["ref"], t["title"], t["lane"]) for t in got["board"]], [("shop/07", "G", "working")])
        self.assertEqual(got["live"][0]["ticket"]["title"], "G")

    def test_a_worktree_of_the_boss_reads_the_tickets_of_its_main_checkout(self):
        self.ticket("08-h.md", "08: H")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "root")
        tree = self.disk / "wt"
        git(self.repo, "worktree", "add", "-q", str(tree))
        got = live.card(TRACK, BOSS, str(tree), "Reem", now=NOW, sessions=[])
        self.assertEqual([t["ref"] for t in got["board"]], ["shop/08"])



class Links(Fixture):
    def published(self):
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "tickets")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")

    def links(self, n):
        return next(t for t in self.card()["board"] if t["n"] == n)["links"]

    def test_a_ticket_on_the_default_branch_links_to_its_file_on_github(self):
        self.ticket("01-a.md", "01: A")
        self.published()
        self.ticket("02-b.md", "02: B")             # on disk only: not on GitHub yet
        self.assertEqual(self.links(1)["file"],
                         "https://github.com/acme/shop/blob/main/.scratch/shop/issues/01-a.md")
        self.assertNotIn("file", self.links(2))

    def test_the_pull_requests_a_ticket_names_are_linked_once_each_in_its_order(self):
        self.ticket("03-c.md", "03: C", "done",
                    "Merged in PR 215 (and PR #9), see https://github.com/acme/shop/pull/215 and "
                    "https://github.com/other/lib/pull/4. Not a PR: PRD 7, #12.")
        self.assertEqual(self.links(3)["prs"], [
            {"n": 215, "url": "https://github.com/acme/shop/pull/215"},
            {"n": 9, "url": "https://github.com/acme/shop/pull/9"},
            {"n": 4, "url": "https://github.com/other/lib/pull/4"}])

    def test_a_repository_not_on_github_gives_no_github_links(self):
        git(self.repo, "remote", "set-url", "origin", "ssh://git@example.org/acme/shop.git")
        self.ticket("01-a.md", "01: A", "done", "PR 5")
        self.published()
        self.assertEqual(self.links(1), {"prs": []})

    def test_a_ticket_on_disk_links_to_its_page_on_the_sheaf_hub_when_the_hub_has_one(self):
        self.ticket("01-a.md", "01: A")
        self.ticket("02-b.md", "02: B")
        pages = {str(self.issues / "01-a.md"): {"url": "http://127.0.0.1:1/r/01-a.md", "door": "https://d:1/r/01-a.md"}}
        with unittest.mock.patch.object(live.goal_page, "page_of", lambda p: pages.get(str(p))):
            self.assertEqual((self.links(1)["page"], self.links(1)["door"]),
                             ("http://127.0.0.1:1/r/01-a.md", "https://d:1/r/01-a.md"))
            self.assertNotIn("page", self.links(2))

    def test_a_live_workers_ticket_carries_the_same_links(self):
        self.ticket("01-a.md", "01: A")
        self.published()
        self.subagent("w", "Ticket 01")
        self.assertEqual(self.card()["live"][0]["ticket"]["links"]["file"],
                         "https://github.com/acme/shop/blob/main/.scratch/shop/issues/01-a.md")


if __name__ == "__main__":
    unittest.main()
