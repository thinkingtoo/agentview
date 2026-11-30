"""Replay a missed provider poll through the page's actual load and overview."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ColumnRefresh(unittest.TestCase):
    def test_one_missed_poll_preserves_projects_until_the_provider_answers(self):
        html = (Path(__file__).resolve().parents[1] / "index.html").read_text()
        functions = [re.search(rf"^(?:async )?function {name}\(.*?^}}\n", html,
                               re.M | re.S)[0] for name in ("load", "overview")]
        harness = """
const main = {innerHTML: "", scrollLeft: 0};
const document = {getElementById: () => main};
const noop = () => {}, busyWithUser = () => false, drawRestore = noop, drawClosed = noop,
      drawSave = noop, drawSound = noop, deskRing = noop, markClipped = noop, pager = noop,
      staleAndFree = () => false, announce = noop;
const report = (where, message) => { throw Error(message); };
let COLUMNS = [], PROVIDERS = {}, SHOWN, CHIME, COUNTS, PASTES, MERGES, KEPT, BANNERS;
const column = c => c, nothing = () => "-", keptColumn = () => "", paint = () => overview(COLUMNS);
let reply;
const fetch = async () => ({ok: true, json: async () => reply});
async function refresh(ok, columns) {
    reply = {columns, providers: {claude: {ok}, codex: {ok: true}}};
    await load();
    return [main.innerHTML, PROVIDERS.claude.ok];
}
(async () => {
    const full = ["A", "B", "C"], partial = ["C"];
    const frames = [];
    for (const [ok, cols] of [[true, full], [false, partial], [true, full],
                              [false, partial], [false, partial], [true, []]]) {
        frames.push(await refresh(ok, cols));
    }
    console.log(JSON.stringify(frames));
})();
"""
        result = subprocess.run(["node", "-e", "\n".join(functions) + harness],
                                text=True, capture_output=True, check=True, timeout=10)
        self.assertEqual(json.loads(result.stdout), [
            ["ABC", True], ["ABC", False], ["ABC", True],
            ["ABC", False], ["C", False], ["-", True]])
