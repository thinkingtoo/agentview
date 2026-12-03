"""How a track card draws its live workers ("Now") and its ticket board, checked
against the real `nowOf()` and `ticketBoardOf()` in index.html (the JS is
extracted and run in node, as in test_hammers_on_top.py; ticket live-tickets/01).
"""
import json
import pathlib
import re
import shutil
import subprocess
import unittest

PAGE = pathlib.Path(__file__).resolve().parent.parent / "index.html"

HARNESS = """
const location = {hostname: %s};
const stored = %s;
const localStorage = {getItem: k => stored[k] ?? null, setItem: () => {}};
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const known = (t, k) => Object.prototype.hasOwnProperty.call(t, k) ? t[k] : "";
%s
%s
const cards = %s;
console.log(JSON.stringify(cards.map(c => ({now: nowOf(c), board: ticketBoardOf(c)}))));
"""


def _js():
    src = PAGE.read_text()
    helpers = src[src.index("const ON_THE_LAPTOP ="):src.index("function notesLinkOf")]
    block = src[src.index("live tickets (ticket live-tickets/01)"):src.index("end live tickets")]
    block = block[block.index("\n"):block.rindex("\n")]
    return helpers, block


FILE = "https://github.com/acme/shop/blob/main/.scratch/shop/issues/08-retry.md"
PAGE_URL = "http://127.0.0.1:4000/r/08-retry.md"
DOOR = "https://laptop.example.ts.net/r/08-retry.md"


def ticket(n, title="Retry table", lane="ready", **over):
    links = over.pop("links", {"prs": [], "file": FILE})
    return {"ref": f"shop/{n:02d}", "n": n, "title": title, "status": "ready", "links": links,
            "lane": lane, "workers": over.pop("workers", []), **over}


def worker(name="Ticket 08: retry", sign="busy", kind="subagent", t=True, **over):
    return {"id": "a1", "name": name, "kind": kind, "of": "Reem", "sign": sign, "since_min": 3,
            "label": name, "ticket": {"ref": "shop/08", "n": 8, "title": "Retry table", "status": "ready",
                                      "links": {"prs": [{"n": 215, "url": "https://github.com/acme/shop/pull/215"}],
                                                "file": FILE, "page": PAGE_URL, "door": DOOR}} if t else None,
            **over}


@unittest.skipUnless(shutil.which("node"), "needs node to run the page's JS")
class Drawn(unittest.TestCase):
    def draw(self, *cards, host="127.0.0.1", open_boards=()):
        helpers, block = _js()
        stored = {"agentview.open-boards": json.dumps(list(open_boards))}
        run = subprocess.run(["node", "-e", HARNESS % (json.dumps(host), json.dumps(stored), helpers, block,
                                                        json.dumps(list(cards)))],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def card(self, live=(), board=()):
        return {"project": "track:shop", "track": {"live": list(live), "board": list(board)}}


class Now(Drawn):
    def test_a_card_with_no_live_worker_has_no_now_block(self):
        self.assertEqual(self.draw(self.card())[0]["now"], "")

    def test_a_busy_worker_swings_and_shows_its_ticket_number_title_kind_and_links(self):
        html = self.draw(self.card([worker()]))[0]["now"]
        self.assertIn("Now · 1", html)
        self.assertIn('class="sign swing"', html)
        self.assertIn('<span class="lt-ref"', html)
        self.assertIn(">08</span>", html)
        self.assertIn("Retry table", html)
        self.assertIn("subagent", html)
        self.assertIn(f'href="{FILE}"', html)
        self.assertIn(f'href="{PAGE_URL}"', html)
        self.assertIn('href="https://github.com/acme/shop/pull/215"', html)
        self.assertNotIn(DOOR, html)

    def test_off_the_laptop_the_page_link_goes_through_the_door(self):
        html = self.draw(self.card([worker()]), host="laptop.example.ts.net")[0]["now"]
        self.assertIn(f'href="{DOOR}"', html)
        self.assertNotIn(PAGE_URL, html)

    def test_a_reviewing_worker_circles_and_a_quiet_one_stands_still(self):
        html = self.draw(self.card([worker(sign="reviewing"), worker(sign="quiet", kind="bg", name="Ida", age_min=25)]))[0]["now"]
        self.assertIn('class="sign scan"', html)
        self.assertIn('<span class="sign">🔨</span>', html)
        self.assertIn("quiet 3 min · started 25 min ago", html)
        self.assertIn("Ida", html)

    def test_a_worker_whose_label_names_no_ticket_says_so_and_keeps_its_label(self):
        html = self.draw(self.card([worker(name="look into the flaky test", t=False)]))[0]["now"]
        self.assertIn("no ticket", html)
        self.assertIn("look into the flaky test", html)

    def test_links_that_are_not_github_or_the_hub_are_dropped_and_text_is_escaped(self):
        bad = worker(name="<b>x</b>")
        bad["ticket"]["title"] = "<img src=x>"
        bad["ticket"]["links"] = {"prs": [{"n": 1, "url": "javascript:alert(1)"}],
                                  "file": "https://evil.example/f", "page": "http://127.0.0.1:1@evil.example/"}
        html = self.draw(self.card([bad]))[0]["now"]
        self.assertNotIn("<img", html)
        self.assertNotIn("<b>", html)
        self.assertNotIn("href=", html)


class Board(Drawn):
    BOARD = [ticket(1, "A", "done"), ticket(2, "B", "review"), ticket(3, "C", "blocked"),
             ticket(4, "D", "ready"), ticket(8, "Retry table", "working",
                                         workers=[{"name": "w", "sign": "busy", "kind": "subagent"}])]

    def test_off_the_laptop_a_done_number_opens_through_the_door(self):
        done = ticket(1, "A", "done", links={"prs": [], "page": PAGE_URL, "door": DOOR})
        html = self.draw(self.card(board=[done]), host="laptop.example.ts.net", open_boards=["track:shop"])[0]["board"]
        self.assertIn(f'href="{DOOR}"', html)

    def test_a_card_with_no_tickets_has_no_board(self):
        self.assertEqual(self.draw(self.card())[0]["board"], "")

    def test_folded_the_board_is_one_line_counting_each_lane(self):
        html = self.draw(self.card(board=self.BOARD))[0]["board"]
        self.assertIn("Tickets · 5", html)
        self.assertIn("1 working, 1 in review, 1 ready, 1 blocked, 1 done", html)
        self.assertNotIn("lt-lane", html)

    def test_opened_the_board_has_its_lanes_in_order_with_done_and_blocked_as_numbers(self):
        html = self.draw(self.card(board=self.BOARD), open_boards=["track:shop"])[0]["board"]
        lanes = re.findall(r'class="lt-lane (\w+)"', html)
        self.assertEqual(lanes, ["working", "review", "ready", "blocked", "done"])
        done = html[html.index('class="lt-lane done"'):]
        self.assertIn(f'href="{FILE}"', done)
        self.assertIn(">01</a>", done)
        working = html[html.index('class="lt-lane working"'):html.index('class="lt-lane review"')]
        self.assertIn('class="sign swing"', working)
        self.assertIn("Retry table", working)

    def test_an_empty_lane_is_not_drawn(self):
        html = self.draw(self.card(board=[ticket(4, "D", "ready")]), open_boards=["track:shop"])[0]["board"]
        self.assertEqual(re.findall(r'class="lt-lane (\w+)"', html), ["ready"])


if __name__ == "__main__":
    unittest.main()
