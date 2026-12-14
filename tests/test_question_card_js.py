"""A question's card and what a click on it sends, run under node with the page's own `esc`,
`questionCard` and `answerBody` lifted out of index.html. No browser, no server."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

HTML = (Path(__file__).resolve().parent.parent / "index.html").read_text(encoding="utf-8")


def esc_line():
    return re.search(r"^const esc = .*\n", HTML, re.M).group(0)


def lifted():
    esc = re.search(r"^const esc = .*\n", HTML, re.M).group(0)
    ask_key = re.search(r"^const askKey = .*\n", HTML, re.M).group(0)
    return esc + ask_key + "".join(re.search(rf"^function {n}\(.*?^}}\n", HTML, re.S | re.M).group(0)
                         for n in ("linkText", "questionCard", "answerBody", "liveQuestions", "staleRound"))


def node(expression):
    out = subprocess.run(["node", "-e", f"{lifted()}\nconsole.log(JSON.stringify({expression}));"],
                         capture_output=True, text=True, check=True, timeout=30).stdout
    return json.loads(out)


Q = {"track": "maple", "id": "q7", "asker": "Ilse", "asked_at": 1.0, "text": "Ship <it>?", "multi": False,
     "options": [{"label": "Yes", "description": "ships at noon", "recommended": False},
                 {"label": 'No "way"', "description": "", "recommended": False}]}


def card(**over):
    return node(f"questionCard({json.dumps({**Q, **over})})")


def body(picked, text, act, **over):
    return node(f"answerBody({json.dumps({**Q, **over})}, {json.dumps(picked)}, {json.dumps(text)}, "
                f"{json.dumps(act)})")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TheCard(unittest.TestCase):
    def test_it_holds_the_question_its_options_a_text_box_and_no_answer(self):
        got = card()
        for part in ("Ilse", "maple", "Ship &lt;it&gt;?", "ships at noon", 'No &quot;way&quot;',
                     "<textarea", "no answer"):
            self.assertIn(part, got)
        self.assertNotIn("<it>", got)

    def test_recommended_is_marked_only_where_the_asker_set_it(self):
        self.assertNotIn("recommended", card().lower())
        options = [Q["options"][0], {**Q["options"][1], "recommended": True}]
        self.assertEqual(card(options=options).lower().count("recommended"), 1)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class LinksInTheWords(unittest.TestCase):
    def test_a_url_in_the_question_opens_in_a_new_tab(self):
        got = card(text="See https://github.com/tiroir/x/pull/12. Merge?")
        self.assertIn('<a class="wlink" href="https://github.com/tiroir/x/pull/12" target="_blank" rel="noopener noreferrer">'
                      'https://github.com/tiroir/x/pull/12</a>. Merge?', got)

    def test_a_url_in_an_option_description_is_a_link_too(self):
        options = [{"label": "Yes", "description": "per http://example.com/a?b=1&c=2", "recommended": False}]
        self.assertIn('href="http://example.com/a?b=1&amp;c=2"', card(options=options))

    def test_the_text_around_a_link_is_still_escaped(self):
        got = node('linkText("<b> https://x.example/p\\"onmouseover=1 (see https://y.example/q_(1))")')
        self.assertTrue(got.startswith("&lt;b&gt; "))
        self.assertNotIn('"onmouseover', got)
        self.assertIn('href="https://y.example/q_(1)"', got)
        self.assertTrue(got.endswith("</a>)"))

    def test_only_http_and_https_become_links(self):
        self.assertEqual(node('linkText("javascript:alert(1) file:///etc/passwd")'),
                         "javascript:alert(1) file:///etc/passwd")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class APollThatLandsAfterTheClick(unittest.TestCase):
    def test_does_not_bring_back_an_answered_card_until_the_roster_stops_listing_it(self):
        qs = json.dumps([Q])
        got = node(f"(() => {{ const done = new Set(['maple/q7/1']); "
                   f"const a = liveQuestions({qs}, done).length; "
                   f"const kept = done.has('maple/q7/1'); "
                   f"const b = liveQuestions([], done).length; "
                   f"return [a, kept, done.size, b, liveQuestions({qs}, done).length]; }})()")
        self.assertEqual(got, [0, True, 0, 0, 1])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class WhatAClickSends(unittest.TestCase):
    BASE = {"track": "maple", "id": "q7"}

    def test_one_option_sends_at_once_with_what_was_typed(self):
        self.assertEqual(body([], "soon", {"option": 0}),
                         {**self.BASE, "choices": ["Yes"], "text": "soon"})

    def test_send_takes_the_ticked_options_and_the_text(self):
        self.assertEqual(body([1, 0], "", "send", multi=True),
                         {**self.BASE, "choices": ["Yes", 'No "way"'], "text": ""})
        self.assertEqual(body([], " neither ", "send"), {**self.BASE, "choices": [], "text": " neither "})

    def test_send_with_nothing_sends_nothing(self):
        self.assertIsNone(body([], "  ", "send"))

    def test_no_answer_carries_the_text_and_no_choice(self):
        self.assertEqual(body([0], "later", "none", multi=True),
                         {**self.BASE, "no_answer": True, "text": "later"})


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class WhatTheCardOffersToCopy(unittest.TestCase):
    def extras(self, **over):
        lifts = "".join(re.search(rf"^function {n}\(.*?^}}\n", HTML, re.S | re.M).group(0)
                        for n in ("pastesBox", "askExtras", "commandRows"))
        script = (esc_line() + "const askKey = q => q.id;\n" + "const PASTE_OPEN = new Map(), PASTE_DOTS = '', PASTE_COPIED = {id: ''};\n"
                  "const ASK_COPIED = {id: '', until: 0, ok: true};\n" + lifts
                  + f"console.log(JSON.stringify(askExtras({json.dumps({**Q, **over})})));")
        return json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True,
                                         check=True, timeout=30).stdout)

    def test_each_command_and_paste_has_its_own_copy_button(self):
        got = self.extras(commands=["git push <x>"],
                          pastes=[{"id": "abc", "title": "restart maple", "first": "sudo", "secret": False}])
        for part in ("git push &lt;x&gt;", 'class="qcopy" data-i="0"', "restart maple", 'class="pcopy"'):
            self.assertIn(part, got)

    def test_nothing_to_copy_draws_nothing(self):
        self.assertEqual(self.extras(), "")


# A stand-in for the strip: enough of a parent to see which cards drawQuestions moves (a moved
# node loses the caret in a browser).
STRIP = """
const moved = [], box = { children: [], insertBefore(el, ref) {
  moved.push(el.dataset.ask);
  const at = this.children.indexOf(el); if (at >= 0) this.children.splice(at, 1);
  this.children.splice(ref ? this.children.indexOf(ref) : this.children.length, 0, el);
} };
const card = key => ({ dataset: { ask: key }, remove() { box.children.splice(box.children.indexOf(this), 1); } });
const document = { getElementById: () => box, createElement: () => ({ ...card(), dataset: {} }) };
const askKey = q => q.id, questionCard = () => "", fillExtras = () => {};
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TheStrip(unittest.TestCase):
    def test_a_card_that_stays_is_not_moved_when_an_earlier_one_leaves(self):
        draw = re.search(r"^function drawQuestions\(.*?^}\n", HTML, re.S | re.M).group(0)
        script = (f"{STRIP}{draw}\nbox.children.push(card('q7'), card('q8'));\n"
                  "const QUESTIONS = [{id: 'q8'}]; drawQuestions();\n"
                  "console.log(JSON.stringify([moved, box.children.map(el => el.dataset.ask)]));")
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
        self.assertEqual(json.loads(out.stdout), [[], ["q8"]])

    def test_the_answered_card_is_dropped_by_its_key_not_its_object(self):
        click = re.search(r"QUESTIONS = QUESTIONS\.filter\((.*?)\);", HTML).group(1)
        self.assertIn("askKey", click)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TheOrderOfRounds(unittest.TestCase):
    def test_an_older_snapshot_than_the_one_drawn_is_stale(self):
        self.assertTrue(node("staleRound(5, 6)"))

    def test_a_new_epoch_is_never_stale_even_with_a_lower_seq(self):
        # The clock went backward and the server restarted: its count is below the one the tab drew.
        self.assertFalse(node("staleRound(3, 9000, 'b', 'a')"))

    def test_a_delayed_reply_of_a_past_epoch_is_stale_whatever_its_seq(self):
        # B5, then a late A101, then B4: A is already behind us.
        self.assertTrue(node("staleRound(101, 5, 'a', 'b', ['a'])"))
        self.assertFalse(node("staleRound(3, 9000, 'c', 'b', ['a'])"))

    def test_the_same_epoch_still_orders_by_seq(self):
        self.assertTrue(node("staleRound(5, 6, 'a', 'a')"))
        self.assertFalse(node("staleRound(6, 6, 'a', 'a')"))

    def test_the_same_or_a_newer_one_is_not(self):
        self.assertFalse(node("staleRound(6, 6)"))
        self.assertFalse(node("staleRound(7, 6)"))

    def test_a_reply_with_no_seq_is_never_stale(self):
        self.assertFalse(node("staleRound(undefined, 6)"))
        self.assertFalse(node("staleRound(null, 6)"))


if __name__ == "__main__":
    unittest.main()
