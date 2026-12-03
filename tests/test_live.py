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
        (self.subagents.parent.parent / f"{BOSS}.jsonl").write_text("{}\n")      # the boss's own transcript

    def ticket(self, name, title, status="ready", more=""):
        (self.issues / name).write_text(f"# {title}\n\n**Status:** {status}\n{more}\n")

    def subagent(self, aid, description, age=10, **meta):
        rec = {"agentType": "general-purpose", "description": description,
               "requestShape": "background", "spawnDepth": 1, **meta}
        (self.subagents / f"agent-{aid}.meta.json").write_text(json.dumps(rec))
        log = self.subagents / f"agent-{aid}.jsonl"
        log.write_text("{}\n")
        os.utime(log, (NOW - age, NOW - age))

    def card(self, sessions=(), pane=()):
        return live.card(TRACK, BOSS, str(self.repo), "Reem", now=NOW, sessions=list(sessions), pane=list(pane))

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



class Review(Fixture):
    """The findings of the review round of PR 67."""

    def test_a_label_in_slash_form_keeps_its_letter_suffix(self):
        self.ticket("10-stage.md", "10: Stage")
        self.subagent("a", "shop/10b stage")
        self.assertEqual([(w["ticket"]["ref"], w["ticket"]["title"]) for w in self.card()["live"]],
                         [("shop/10b", "Stage")])

    def test_a_subagent_s_age_counts_from_its_start_and_a_bg_session_s_from_its_spawn(self):
        self.subagent("a", "Ticket 01", age=30)
        os.utime(self.subagents / "agent-a.meta.json", (NOW - 1500, NOW - 1500))
        self.ledger({"sid": "s1", "jobId": "j1", "name": "Ida", "spawned_at": "1970-01-12T13:26:40Z"})
        got = self.card([{"sessionId": "s1", "name": "Ida", "status": "busy", "kind": "bg"}])["live"]
        self.assertEqual([(w["kind"], w["age_min"]) for w in got], [("subagent", 25), ("bg", 20)])

    def test_the_goal_s_tickets_folder_is_read_when_it_names_another_feature(self):
        other = self.repo / ".scratch" / "fermeture" / "issues"
        other.mkdir(parents=True)
        (other / "05-a.md").write_text("# 05: Ferme\n\n**Status:** ready\n")
        (self.cfg / "pm" / f"{TRACK}.goal.md").write_text(f"# Goal\n\n## Tickets\n{other}\n\n## Next\n")
        self.subagent("w", "fermeture/05 close")
        got = self.card()
        self.assertEqual([(t["ref"], t["lane"]) for t in got["board"]], [("fermeture/05", "working")])
        self.assertEqual(got["live"][0]["ticket"]["title"], "Ferme")

    def test_more_than_sixty_tickets_are_all_on_the_board(self):
        for n in range(1, 71):
            self.ticket(f"{n:02d}-t.md", f"{n:02d}: T{n}")
        self.assertEqual(len(self.card()["board"]), 70)

    def test_a_ticket_blocked_by_an_open_ticket_of_another_feature_or_by_its_own_word_is_blocked(self):
        other = self.repo / ".scratch" / "infra" / "issues"
        other.mkdir(parents=True)
        (other / "02-x.md").write_text("# 02: X\n\n**Status:** ready\n")
        (other / "03-y.md").write_text("# 03: Y\n\n**Status:** done\n")
        self.ticket("01-a.md", "01: A", "ready", "**Blocked by:** infra/02")
        self.ticket("02-b.md", "02: B", "ready", "**Blocked by:** infra/03")
        self.ticket("03-c.md", "03: C", "blocked", "**Blocked by:** None")
        self.assertEqual([t["lane"] for t in self.card()["board"]], ["blocked", "ready", "blocked"])

    def test_blockers_named_in_the_status_line_are_read_as_blockers(self):
        self.ticket("01-a.md", "01: A", "done (pr #150)")
        self.ticket("02-b.md", "02: B", "in review")
        self.ticket("03-c.md", "03: C", "blocked-by 01")
        self.ticket("04-d.md", "04: D", "blocked-by 01, 02")
        self.assertEqual([t["lane"] for t in self.card()["board"]], ["done", "review", "ready", "blocked"])

    def test_a_ticket_a_busy_pane_worker_names_is_working(self):
        self.ticket("04-d.md", "04: D")
        self.ticket("05-e.md", "05: E", "done")
        self.assertEqual([t["lane"] for t in self.card(pane=[("shop", 4), ("shop", 5), ("other", 4)])["board"]],
                         ["working", "done"])

    def test_a_closed_ticket_whose_worker_is_quiet_is_done_and_a_reviewed_one_is_in_review(self):
        self.ticket("01-a.md", "01: A", "done")
        self.ticket("02-b.md", "02: B")
        self.subagent("q", "Ticket 01", age=600)
        self.subagent("w", "Ticket 02", age=300)
        self.subagent("r", "review", spawnDepth=2, parentAgentId="w")
        self.assertEqual([t["lane"] for t in self.card()["board"]], ["done", "review"])

    def test_subagents_are_found_beside_the_boss_s_transcript_when_its_cwd_moved(self):
        moved = self.cfg / "projects" / "-elsewhere" / BOSS / "subagents"
        moved.mkdir(parents=True)
        (self.subagents.parent.parent / f"{BOSS}.jsonl").rename(moved.parent.parent / f"{BOSS}.jsonl")
        moved.rmdir()
        self.subagents.rename(moved)
        self.subagents = moved
        self.subagent("a", "Ticket 01")
        self.assertEqual([w["id"] for w in self.card()["live"]], ["a"])

    def test_a_failed_read_of_the_published_tickets_is_not_kept(self):
        self.ticket("07-g.md", "07: G")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "tickets")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(self.repo, "rm", "-rq", ".scratch")
        real = live._git
        with unittest.mock.patch.object(live, "_git", lambda c, *a, **k: None if a[0] == "ls-tree" else real(c, *a, **k)):
            self.assertEqual(self.card()["board"], [])
        self.assertEqual([t["ref"] for t in self.card()["board"]], ["shop/07"])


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
