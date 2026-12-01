"""A question's card and what a click on it sends, run under node with the page's own `esc`,
`questionCard` and `answerBody` lifted out of index.html. No browser, no server."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

HTML = (Path(__file__).resolve().parent.parent / "index.html").read_text(encoding="utf-8")


def lifted():
    esc = re.search(r"^const esc = .*\n", HTML, re.M).group(0)
    return esc + "".join(re.search(rf"^function {n}\(.*?^}}\n", HTML, re.S | re.M).group(0)
                         for n in ("questionCard", "answerBody"))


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


if __name__ == "__main__":
    unittest.main()
