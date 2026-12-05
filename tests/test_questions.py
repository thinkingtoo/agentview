"""Questions a session put to the person with `boss-ask` (the claude-boss plugin):
the card on the page, the row that rings, and the answer a click writes.

The question files here stand for the ones `boss-ask` writes. Names and texts are
invented.
"""
import fcntl
import json
import os
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ask_commands
import fleet
import questions
from test_paste import Case
from test_providers import minimal


class Cards(Case):
    def setUp(self):
        super().setUp()
        self.fake.sessions = [minimal(id=sid, name=name, cwd="/home/alice/Projects/maple")
                              for sid, name in (("a", "Ilse"), ("b", "Odile"))]
        self.root = self.tmp / "questions"
        patch = mock.patch("questions.store", lambda: self.root)
        patch.start()
        self.addCleanup(patch.stop)

    def ask(self, qid="q7", sid="a", asked_at=1.0, **over):
        body = {"v": 1, "id": qid, "track": "maple", "sid": sid, "asker": "Ilse", "asked_at": asked_at,
                "text": "Ship it today?", "multi": False,
                "options": [{"label": "Yes", "description": "ships at noon"},
                            {"label": "No", "recommended": True}], **over}
        (self.root / "maple").mkdir(parents=True, exist_ok=True)
        (self.root / "maple" / f"{qid}.json").write_text(json.dumps(body))

    def roster(self):
        return json.loads(self.get("/api/roster")[1])

    def flags(self):
        return {f["id"]: f["flag"] for f in self.roster()["flags"]}

    def answer(self, qid="q7", **body):
        return self.post("/api/answer_question", {"track": "maple", "id": qid, **body})

    def answered(self, qid="q7"):
        return json.loads((self.root / "maple" / f"{qid}.answer.json").read_text())


class WhatThereIsToCopy(Cards):
    def card(self):
        return self.roster()["questions"][0]

    def test_the_askers_pastes_are_on_the_card_and_nobody_elses(self):
        mine = self.make("restart maple", "sudo systemctl restart maple", session="a")
        self.make("not this one", "echo other", session="b")
        self.ask()
        self.assertEqual([p["id"] for p in self.card()["pastes"]], [mine])

    def test_commands_written_in_the_question_or_an_option_are_listed_once(self):
        self.ask(text="Two steps.\n! sudo systemctl restart maple\nThen run `git push origin dev`.",
                 options=[{"label": "Done", "description": "after `git push origin dev` and $ ./deploy.sh"},
                          {"label": "No"}])
        self.assertEqual(self.card()["commands"],
                         ["sudo systemctl restart maple", "git push origin dev", "./deploy.sh"])

    def test_a_command_in_a_long_question_is_still_found(self):
        self.ask(text="The review is long. " * 40 + "Run `git push origin dev`.")
        self.assertEqual(self.card()["commands"], ["git push origin dev"])

    def test_a_bang_line_is_offered_without_the_sentence_around_it(self):
        self.ask(text="! gcloud auth login\n!  ssh-add ~/.ssh/id_ed25519.\n"
                      "! gh auth login (choose HTTPS)\n! git push origin dev, then tell me\n"
                      "! rm -rf ~/.cache/maple/*.\n! git commit --allow-empty + git push")
        self.assertEqual(self.card()["commands"], ["gcloud auth login", "ssh-add ~/.ssh/id_ed25519"])

    def test_a_command_repeated_in_a_long_line_is_listed_once(self):
        self.ask(text="Run `git status` now. " * 40)
        self.assertEqual(self.card()["commands"], ["git status"])

    def test_a_line_padded_with_spaces_costs_little(self):
        started = time.process_time()
        self.assertEqual(ask_commands.in_texts(["! a" + " " * 40000 + "b"]), [])
        self.assertLess(time.process_time() - started, 1)

    def test_a_question_with_nothing_to_copy_lists_nothing(self):
        self.ask()
        self.assertEqual((self.card()["commands"], self.card()["pastes"]), ([], []))


class AnOpenDialog(Cards):
    def test_the_tile_lists_the_commands_written_in_it(self):
        self.fake._sessions = [minimal(id="a", name="Ilse", cwd="/home/alice/Projects/maple", status="waiting",
                                      asking={"kind": "question", "questions": [{
                                          "question": "Run this first:\n! sudo systemctl restart maple",
                                          "options": [{"label": "Done", "description": "then `git push origin dev`"}]}]})]
        tiles = [s for c in self.roster()["columns"] for s in c["sessions"]]
        self.assertEqual(tiles[0]["stuck"]["context"]["commands"],
                         ["sudo systemctl restart maple", "git push origin dev"])


class OnThePage(Cards):
    def test_a_stalled_read_keeps_the_open_card_it_had(self):
        # headless-workers 27: a read that gives up (None) is not an answered or withdrawn question.
        self.ask("q7")
        self.assertEqual([q["id"] for q in self.roster()["questions"]], ["q7"])
        with mock.patch.object(questions.lines, "read_bounded", lambda path, limit: None):
            self.assertEqual([q["id"] for q in self.roster()["questions"]], ["q7"])
        self.assertEqual([q["id"] for q in self.roster()["questions"]], ["q7"])

    def test_a_stalled_read_of_a_withdrawn_question_still_drops_the_card(self):
        self.ask("q7")
        self.roster()
        (self.root / "maple" / "q7.json").unlink()
        with mock.patch.object(questions.lines, "read_bounded", lambda path, limit: None):
            self.assertEqual(self.roster()["questions"], [])

    def test_a_stalled_read_of_an_answered_question_drops_the_card(self):
        self.ask("q7")
        self.roster()
        self.assertEqual(self.answer(choices=["Yes"]), 200)
        with mock.patch.object(questions.lines, "read_bounded", lambda path, limit: None):
            self.assertEqual(self.roster()["questions"], [])

    def test_a_stalled_read_of_a_question_never_seen_shows_no_card(self):
        self.ask("q7")
        with mock.patch.object(questions.lines, "read_bounded", lambda path, limit: None):
            self.assertEqual(self.roster()["questions"], [])

    def test_a_stalled_read_of_something_that_is_no_file_drops_the_card(self):
        self.ask("q7")
        self.roster()
        path = self.root / "maple" / "q7.json"
        path.unlink()
        path.mkdir()
        with mock.patch.object(questions.lines, "read_bounded", lambda path, limit: None):
            self.assertEqual(self.roster()["questions"], [])

    def test_a_poll_of_another_root_does_not_drop_this_roots_held_card(self):
        self.ask("q7")
        self.roster()
        questions.waiting(self.tmp / "elsewhere")
        with mock.patch.object(questions.lines, "read_bounded", lambda path, limit: None):
            self.assertEqual([q["id"] for q in self.roster()["questions"]], ["q7"])

    def test_a_file_that_now_holds_no_question_drops_the_card(self):
        self.ask("q7")
        self.roster()
        (self.root / "maple" / "q7.json").write_text("not json")
        self.assertEqual(self.roster()["questions"], [])

    def test_an_open_question_is_in_the_roster_oldest_first(self):
        self.ask("q8", asked_at=2.0)
        self.ask("q7", asked_at=1.0)
        got = self.roster()["questions"]
        self.assertEqual([q["id"] for q in got], ["q7", "q8"])
        self.assertEqual(got[0], {"track": "maple", "id": "q7", "asker": "Ilse", "asked_at": 1.0,
                                  "text": "Ship it today?", "multi": False,
                                  "options": [{"label": "Yes", "description": "ships at noon",
                                               "recommended": False},
                                              {"label": "No", "description": "", "recommended": True}],
                                  "commands": [], "pastes": []})

    def test_recommended_is_only_what_the_asker_set(self):
        self.ask(options=[{"label": "Yes (Recommended)"}, {"label": "No", "recommended": "yes"}])
        self.assertEqual([o["recommended"] for o in self.roster()["questions"][0]["options"]],
                         [False, False])

    def test_the_askers_row_is_waiting_while_the_card_is_open_so_the_chime_rings(self):
        before = self.flags()
        self.assertNotEqual(before["a"], "waiting")
        self.ask()
        self.assertEqual(self.flags(), {**before, "a": "waiting"})
        self.assertEqual(self.answer(choices=["Yes"]), 200)
        self.assertEqual(self.flags(), before)

    def test_the_flag_says_when_a_row_is_waiting_only_because_of_its_card(self):
        self.ask()
        flags = {f["id"]: f for f in self.roster()["flags"]}
        self.assertIs(flags["a"]["card"], True)
        self.assertEqual({i for i, f in flags.items() if f["card"]}, {"a"})

    def test_a_card_whose_asker_is_gone_is_still_shown(self):
        self.ask(sid="gone")
        self.assertEqual(len(self.roster()["questions"]), 1)
        self.assertNotIn("waiting", self.flags().values())

    def test_a_file_that_is_not_a_question_is_left_out(self):
        self.ask("q1")
        folder = self.root / "maple"
        (folder / "q2.json").write_text("{half")
        (folder / "q3.json").write_text(json.dumps(["no"]))
        self.ask("q4", options=[{"label": 5}])
        self.ask("q5", text=None)
        (folder / "q6.json").write_text(json.dumps({"id": "other"}))
        (folder / "q9.json").mkdir()
        self.assertEqual([q["id"] for q in self.roster()["questions"]], ["q1"])

    def test_no_folder_is_no_question(self):
        self.assertEqual(self.roster()["questions"], [])


class TheClick(Cards):
    def test_a_choice_is_written_beside_the_question_and_the_card_goes(self):
        self.ask()
        self.assertEqual(self.answer(choices=["Yes"], text="  but on Friday "), 200)
        got = self.answered()
        self.assertIsInstance(got.pop("answered_at"), float)
        self.assertEqual(got, {"v": 1, "id": "q7", "choices": ["Yes"], "text": "but on Friday",
                               "no_answer": False})
        self.assertEqual(self.roster()["questions"], [])

    def test_no_answer_typed_text_and_several_choices(self):
        self.ask("q1")
        self.assertEqual(self.answer("q1", no_answer=True), 200)
        self.assertIs(self.answered("q1")["no_answer"], True)
        self.ask("q2", options=[])
        self.assertEqual(self.answer("q2", text="neither"), 200)
        self.assertEqual(self.answered("q2")["choices"], [])
        self.ask("q3", multi=True)
        self.assertEqual(self.answer("q3", choices=["Yes", "No"]), 200)

    def test_an_answer_is_written_once(self):
        self.ask()
        self.assertEqual(self.answer(choices=["Yes"]), 200)
        self.assertEqual(self.answer(choices=["No"]), 409)
        self.assertEqual(self.answered()["choices"], ["Yes"])

    def test_what_the_card_did_not_offer_is_refused_and_nothing_is_written(self):
        self.ask()
        for body in ({}, {"choices": ["Maybe"]}, {"choices": ["Yes", "No"]}, {"choices": ["Yes", "Yes"]},
                     {"choices": "Yes"}, {"text": 5}, {"text": "x" * 5000},
                     {"choices": ["Yes"], "no_answer": True}, {"no_answer": "no"}):
            with self.subTest(body=body):
                self.assertEqual(self.answer(**body), 400)
        self.assertEqual(list((self.root / "maple").glob("*.answer.json")), [])

    def test_a_question_that_is_not_there_or_not_a_plain_name_writes_nothing(self):
        self.ask()
        self.assertEqual(self.answer("q9", no_answer=True), 404)
        for track, qid in (("..", "q7"), ("maple/../maple", "q7"), ("maple", "../q7"), (5, "q7")):
            with self.subTest(track=track, qid=qid):
                self.assertEqual(self.post("/api/answer_question", {"track": track, "id": qid, "no_answer": True}), 400)
        self.assertEqual(list(self.root.rglob("*.answer.json")), [])

    def test_what_was_typed_does_not_reach_the_event_log(self):
        self.ask()
        seen = []
        with mock.patch("log.event", lambda kind, **fields: seen.append(json.dumps(fields, default=str))), \
                mock.patch("log.timed", lambda *a, **k: __import__("contextlib").nullcontext()):
            self.assertEqual(self.answer(choices=["Yes"], text="private words"), 200)
        self.assertTrue(seen)
        self.assertNotIn("private words", " ".join(seen))

    def test_a_question_of_the_largest_size_boss_ask_allows_is_still_a_card(self):
        self.ask(text="\U0001F600" * 4000, options=[{"label": "x", "description": "\U0001F600" * 300}] * 12)
        (self.root / "maple" / "q7.json").write_text(json.dumps(
            json.loads((self.root / "maple" / "q7.json").read_text())))     # as boss-ask writes it: \u escapes
        self.assertEqual([q["id"] for q in self.roster()["questions"]], ["q7"])

    def test_a_time_that_is_not_a_number_the_page_can_read_is_zero(self):
        self.ask(asked_at=float("inf"))
        self.assertEqual([q["asked_at"] for q in self.roster()["questions"]], [0])

    def test_only_the_page_itself_may_answer(self):
        self.ask()
        body = json.dumps({"track": "maple", "id": "q7", "choices": ["Yes"]}).encode()
        for headers in ({}, {"X-Fleet": "1", "Origin": "https://example.com"}):
            req = urllib.request.Request(self.base + "/api/answer_question", method="POST", data=body, headers=headers)
            with self.assertRaises(urllib.error.HTTPError) as got:
                urllib.request.urlopen(req, timeout=10)
            got.exception.close()
            self.assertEqual(got.exception.code, 403, headers)
        self.assertEqual(list(self.root.rglob("*.answer.json")), [])


class AgainstAWithdrawal(Cards):
    def test_a_click_waits_for_the_lock_and_finds_the_question_withdrawn(self):
        self.ask()
        refused = []

        def click():
            try:
                questions.answer("maple", "q7", choices=["Yes"])
            except questions.Refused as err:
                refused.append(err.code)

        with open(self.root / "maple" / ".lock", "a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            thread = threading.Thread(target=click)
            thread.start()
            thread.join(0.5)
            self.assertTrue(thread.is_alive())
            os.replace(self.root / "maple" / "q7.json", self.root / "maple" / "q7.withdrawn")
        thread.join(10)
        self.assertEqual(refused, [404])
        self.assertFalse((self.root / "maple" / "q7.answer.json").exists())


class AgainstWhatBossAskNeverWrites(Cards):
    def test_a_fifo_named_lock_answers_or_refuses_at_once(self):
        self.ask()
        os.mkfifo(self.root / "maple" / ".lock")
        done = []

        def click():
            try:
                questions.answer("maple", "q7", choices=["Yes"])
                done.append(200)
            except questions.Refused as err:
                done.append(err.code)

        thread = threading.Thread(target=click, daemon=True)
        thread.start()
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(done, [500])
        self.assertFalse((self.root / "maple" / "q7.answer.json").exists())

    def test_a_fifo_named_lock_with_a_reader_is_refused_at_once(self):
        self.ask()
        fifo = self.root / "maple" / ".lock"
        os.mkfifo(fifo)
        reader = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
        self.addCleanup(os.close, reader)
        done = []
        thread = threading.Thread(target=lambda: done.append(self._code()), daemon=True)
        thread.start()
        thread.join(5)
        self.assertEqual(done, [500])

    def _code(self):
        try:
            questions.answer("maple", "q7", choices=["Yes"])
            return 200
        except questions.Refused as err:
            return err.code

    def test_a_question_file_that_stalls_does_not_hold_the_poll(self):
        self.ask()
        with mock.patch("lines._plain_bytes", lambda path, limit: time.sleep(30)), \
                mock.patch("lines.READ_BUDGET", 0.2):
            started = time.monotonic()
            self.assertEqual(questions.waiting(self.root), [])
            self.assertLess(time.monotonic() - started, 5)

    def test_an_asked_at_too_large_for_a_float_is_no_card_and_the_roster_stands(self):
        self.ask("q8", asked_at=1.0)
        (self.root / "maple" / "q9.json").write_text(
            '{"id": "q9", "text": "x", "options": [{"label": "A"}], "asked_at": 1' + "0" * 309 + "}")
        self.assertEqual([q["id"] for q in self.roster()["questions"]], ["q8"])


if __name__ == "__main__":
    unittest.main()
