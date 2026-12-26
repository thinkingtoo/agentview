# agentview

A local page showing what every Claude Code session on this machine is working
on, grouped by project — and, since the provider layer, every Codex session
too. Linux only: it reads `/proc`, and a jump talks to WezTerm, tmux or
Konsole.

![agentview](docs/agentview.jpg)

It generates nothing. Claude Code already writes everything the page shows:

| What | Where it comes from |
|---|---|
| Who is running, and how busy | `~/.claude/sessions/*.json` — the peer files, read through `providers/registry.py` (vendored from cc-agent-names, which defines a live session; `scripts/vendor-registry` refreshes it) |
| What the session is about | the `ai-title` record in its transcript — Claude's own title, rewritten as it learns |
| What it was last asked | the `last-prompt` record |
| Where it left things, and what it wants | the session itself, asked as it stops (see below) |
| Which branch | `gitBranch` on the transcript's user records |

Names come from [cc-agent-names](https://github.com/sweatshop-ai/cc-agent-names),
but nothing here requires it — an unnamed session shows whatever Claude Code
called it.

## The overview

The main page is the **overview**: one column per project, each with a project
card (its name) and one tile per session — name, flag, the line it works from,
and a click that raises its terminal. The server decides which sessions share a
column and in what order (`columns` in `/api/roster`); the page prints what it
is sent and decides nothing. Columns keep at least 230 px and the row scrolls
sideways when there are more projects than fit. Systemd routines are not on the
overview.

The overview is the only view. The old block view (`/?view=blocks`, with its
fold, hold, drag and unpin) is gone, and so is `blocks` in the roster: an old
address with that query opens the overview. What the chime, the server's marks
and the log read is `flags`, one row per session on the machine, routines and
finished sessions included: `{key, id, name, flag, blocked}`, with the raw flag
the transcript gave it (`waiting`, `ready`, `tool`, `stuck` or none) and whether
the session wrote down what blocks it. A tile may say less than its flag does
(a long tool call is a sign, `stuck` is Hung); the chime does not, so it rings
exactly as it did. The one row whose flag is not the transcript's is a Codex
row that asks: its provider cannot say `waiting`, so `flags` sends it as
`waiting` and the chime rings (see the Codex section).

**Which project a session is in** is decided in this order, first match wins:
your own setting (`assign` in `config.json`); the boss's track (a boss by its
marker in `~/.claude/pm/.boss-sessions`, a worker by its `boss-<track>` tmux
session, then the boss that messaged it, then the one tracker that lists it --
a track is one project across repositories, and exists only while its boss
runs); the repository, keyed by its remote, with worktrees folded onto their
parent and every `clients/<client>/` folder a project of its own; the folder
rule (`shelves`); otherwise *No project*, last, with a one-click suggestion
taken from the files the session touched. The folder a session was launched in
decides, so a session that `cd`s elsewhere keeps its column. A boss shows once,
first in its column. Columns go pinned first, in your order, then tracks,
repositories and folders, each by name, so a column never moves because a
session woke up. A column's `project` is its identity, namespaced by
kind (`track:x`, `repo:host/owner/name`, `client:…`, `folder:x`), so a track
and a repository that share a name stay two projects; `pinned`, `names` and
`assign` take an identity, or a plain name as they did before.

## What a project is about

The name has the card's first row to itself; the state word, a track's status,
the pin and Fold into share the second, with "open ↗" at its end: the boss's
terminal, or the first session's when the project has no boss (the same jump as
a click on that tile, and its answer shows on that tile). Under them the card says what the project
is about, the whole text (up to 1,500 characters), clipped at three lines: a
click or tap on a clipped text shows it whole instead of opening the editor
(hover is no help on a phone), and "less" at its end clips it again. The first
of these that exists:

1. **Your own line**, written in place on the card (click the line) and kept in
   `config.json` as `project_lines`, keyed by the project's identity, so a track
   and a repository with one name never share a line. An empty line takes it back.
2. **A track's goal**: the `## Outcome` paragraph (or a bold
   `**Outcome:**` label) in `~/.claude/pm/<track>.goal.md`. Under the name, the
   `_Status:` word (OPEN, PAUSED, MET), and under the line "N of M" from the boxes under
   `## Done when` (or `**Done when:**`); a MET track says "done" whatever its
   boxes say. A box is a line the boss counts as one, `- [ ] ` or `- [x] `
   at its start, so the card's count is the boss's: `* [x]`, `[X]`, an
   indented box or `- [x]done` with no space is not one. An open track also
   says its ETA: the boxes ticked since agentview first saw the track, over
   the time since, carried to the boxes left (`pace.py`,
   kept in `~/.claude/agentview/pace.json`). The goal file never says when a box
   was ticked, so until one is ticked while agentview watches it says "ETA after
   the next box"; a box unticked starts the count again. The hover says what the
   estimate rests on.

   Whatever line the card shows, your own included, a track's card also has
   the goal itself. While a boss of the track runs, under the row, one line
   per Done when box, with a sign for where it stands (`objectives.py`), the
   moving ones first:

   - 🔨 **worked on**: a worker of the tracker's `Roster` table, whose session
     is in the column, has one of the line's tickets in its task (the column
     headed "task", else the last); or every ticket the line names is done and
     the box waits for the boss's tick ("awaiting tick" when the row is open).
   - ⏸ **waiting**: an open ticket of the line has a `Blocked by` that names a
     ticket that is still open (`02`, `01, 03` in its own feature, or
     `paste/12`).
   - ○ **planned**: anything else not ticked.
   - ✅ **done**: the box is ticked, or the track is MET. The box wins over its
     tickets, so the rows and "N of M" always agree.

   A line names a ticket as `<feature>/<NN>` (`paste/12`), or a range
   (`paste/23 to 26`, `paste/23-26`): `.scratch/<feature>/issues/<NN>-*.md`
   in the main checkout of every repository the track's sessions work in,
   only from inside `.scratch` (a ticket linked out of it is not read), at
   most 40 tickets a card. A line that names no ticket is only done or
   planned. Click a row for its whole text and, per ticket, its title, Status,
   what blocks it and who is on it; click again to fold it. Hover "N of M" for
   the boxes in the file's order; click it to fold all the rows away, and
   again to bring them back. The rows show until you fold them, and a fold is
   kept in that browser across reloads. "goal ↗" opens the goal file in a new tab as a sheaf page, to read and
   edit. The link uses a hub that already runs and never renders anything:
   `sheaf status`, asked every 30 seconds in a thread of its own so the poll
   never waits for sheaf, gives the port, and the page's address comes from
   the roots sheaf keeps (`roots.json`, read only) by sheaf's own rule. So
   neither the page nor the poll starts a hub, and a page keeps the title and
   theme it was given. Until the first answer the hover says "asking sheaf";
   without a hub the card says "no goal page" and the hover says why (a sheaf
   that takes over 10 seconds to answer, or whose hub is too busy to answer
   it, is said as such, the link it gave before kept for one more look; a
   `sheaf status` that fails otherwise says to run it to see why), and
   so it does for a goal in a folder sheaf has never opened a file of (open
   the goal once with `sheaf open FILE`). The hub
   listens on the laptop's 127.0.0.1 only and its sign-in cookie only goes
   with a page on that same name, so on agentview reached any other way, the
   phone over tailscale or `localhost` for two, the card says "goal on the
   laptop" and still shows the boxes, unless the hub has a door for the
   phone: `sheafdoor.py` (unit `agentview-sheafdoor.service`) behind
   `tailscale serve --bg --https=8446 http://127.0.0.1:8792`, with that origin
   in `AGENTVIEW_SHEAF_DOOR` for both agentview and the door. The card off the
   laptop then links through it. The phone signs in to the hub once: the link
   `sheaf signin-url` prints, with `http://127.0.0.1:27419` replaced by the
   door's origin. A browser never signed in to the hub
   (another Chrome profile, or after the hub's key changed) gets sheaf's "Not
   signed in" page, which says how to sign it in.
3. **A repository's own words**: the first prose paragraph of its README, else of
   `AGENTS.md`, else of `CLAUDE.md` (headings, badges, rows of links, which
   includes a language switcher with its current language in plain text,
   tables, lists, code, a paragraph of only code or only `&nbsp;`, HTML blocks,
   link definitions and `@` includes skipped; a table or a list directly under
   a line ends it). A quote under the title counts as the description, its
   marks and GitHub's `[!NOTE]` marker taken off. Read from the main checkout, so every
   worktree says the same (a card looks at the main checkout and three more at
   most, reads each distinct text once, and no more than the first 20,000
   characters of a file). A link counts as the file only while it stays inside
   the checkout: `AGENTS.md -> CLAUDE.md` is read, `README.md -> ~/.ssh/id_ed25519`
   is not, a cloned repository chooses where its links point. The line is a reminder, not a rendering of the page:
   links give their label, images say nothing, formatting tags go, and code
   stays as written.
4. **A guess**: the two latest session titles, greyed, with "add a line".

The default name is the slug made readable (`overview-build` is "Overview
build"; the brand stays lowercase) with the raw name on hover; a name you give
in `names` is shown exactly as you wrote it. The No project column has no line.

The **notes** link on a card searches your own notes for the project's name and
line, on a click and never before, and shows the top three hits. It needs a local
file, like meaning search does: `~/.config/tiroir/agentview-brain.env` (or the
path in `$AGENTVIEW_BRAIN_ENV`), mode 0600, with `BRAIN_URL` (the notes
service's MCP address) and `BRAIN_AUTH` (the whole Authorization header value).
A file others can read is refused. Without it the link says "notes search is
not set up here". The notes are never where a context line comes from.

**By hand**, on the overview: click a project's name to rename it (its raw name
stays on hover); the ☆ on its card pins it, and the ‹ › on a pinned card move
it along the pinned ones, the ★ again unpins; **Fold into…** puts all of the
project into another and carries its pin and its context line with it; the ⋯
on a tile moves that one session, which lasts as long as the session does.
Fold into and move of a whole project are `assign` keyed by the project's identity
(`"track:x": "repo:host/o/n"`), so they hold for sessions that start later; a
project you moved away is gone, and what is put into it follows. Each click is
one change to `config.json`, made under a lock, so clicks made at once all
hold (`/api/pin`, `/api/fold`, and `/api/name` and `/api/assign` as before;
`/api/merge` still answers as `/api/fold` does, for a page of the old code that is still open).
A fold is taken back from the card of the project that took it (`includes X ·
undo`); a session you had moved into the absorbed project goes back there, its
pin, name and line do not. The page tells `/api/pin` and `/api/fold` which
cards it shows (`shown`), because a pin written by plain name can hold two
cards, and only the page knows which is which. A click is about
the cards as the page drew them, and another tab may have changed them since.
A request that names a project which has been moved away since (folded into
another: its card is gone) is refused with 409 and
nothing is written, whichever it is: a pin, an unpin, an arrow, a rename, a
move or the guess chip, a fold, and whether the name is in the request's
project or in the list of what the page shows (`shown`). The page reads the
roster again and says "changed in another tab, refreshed". An arrow also says
which way it goes (`side`, before or after the neighbour it names) and is
refused unless the two are still in that order with no card the page showed
between them; the undo of a fold says which card it was shown in (`was`).
So the page never writes a ring of moves, stale tabs included. A ring written
into `config.json` by hand is not supported: it neither crashes nor loops, and
every session still has a card, but the cards swap places and a click aimed at
one card can land in another.

`/api/order` and `/api/hold` went with the block view, whose drag, unpin and
hold button were their only callers. `config.json` keeps whatever it has under
`hold`; nothing reads it. `/api/line` stays (see *Arranging it yourself*).

## Movement: what shows a session is working

A tile says whether its session is alive, in its own words: `writing · 8s ago`,
`waiting on: Run the unit tests, 12 min`, `idle 14 min`, or nothing. A session
is **moving** when any of these holds, and the evidence is read from what Claude
Code already writes, never from a model:

- it, or one of its subagents, wrote a transcript record recently (a busy
  session counts as moving for `hung_after_minutes`, default 10, after its last
  write);
- a command it is waiting on has a shell of its own under its pid using CPU
  (two looks of `/proc` a few seconds apart; the shells are the direct children
  whose command line names `shell-snapshots`, so MCP servers and their helpers
  never count);
- it started a background command (a background Bash or a Monitor) and has not
  been told it ended (a `task-notification`, or its own `TaskStop`), and the
  shell writing to that task's own output file is still alive, **while its turn
  is still on** (busy). A shell that belongs to something else does not stand
  in for it, which is why a resumed session's tasks from the process that died
  are not running. A Codex run it started (folded into its tile, below) counts
  whatever its status: Codex is an agent at work.

An idle session whose own background job runs on (a watch, a long poll, a wait
on someone else's action) is **waiting**, not moving (ticket 20): its tile says
"waiting on: <job>", it is in neither the header's moving count nor the mix's,
and for as long as the job is open, with no six-hour cut-off, it keeps a full
tile and makes its card **WAITING** (blue) when nothing on it moves.

A session at rest can also be **waiting on CI** (ticket 22): its turn is over
(idle, or waiting on a job of its own), it has rested less than three hours,
and the latest GitHub Actions run on its branch is queued or running **for the
commit its own checkout is at**, which origin's branch of the same name also
has (read from its `.git` files, never by running git): a run someone else
pushed is not its wait, and a branch never pushed is not asked about. Two
sessions in one checkout share its commit, so both show the wait. The tile
says `waiting on CI: running 12 min, about 8 min left` (a queued run: `queued 5
min, then about 20 min`, the ETA leaving the queue out; a run past its usual
time says `longer than usual`), the word is `waiting`,
the card is WAITING, and it is never a pill. The run's state comes from
`ci_state.py`, vendored from claude-boss (`scripts/vendor-ci-state`): on the
poll path it only reads its cache (`~/.cache/ci-state`, or `$CI_STATE_CACHE`)
and starts a detached refresh (`gh api`) at most once a minute per branch; any
failure reads as unknown, which shows nothing.

A working tile carries **one word** next to the name for what it does
(ticket 21): `reviewing`, `testing`, `building`, `deploying`, `pushing`,
`merging`, `committing`, `installing` when a command, a skill, a subagent or a
Codex run names that work; else what the tool is (`editing`, `reading`,
`researching`, `messaging`, `delegating`, `running`); `delegating` while a
subagent writes, `thinking` while it writes with no call in flight, and
`waiting` (blue, dashed) for the wait above. A stuck tile says its kind instead,
and a tile at rest has no word.

The peer `status` is never evidence: it is written when it changes and has no
heartbeat. For a provider that reports no writes at all, the moment the status
changed to busy counts like a write, for `hung_after_minutes` and no longer.
An idle session is idle whatever its subagents wrote before it stopped, and a
session waiting on a dialog is not "writing". CPU with no call in flight is a
shell left behind and proves nothing.
Any command or job counts for at most six hours (`WAIT_MAX_MINUTES` in
`fleet.py`); past that the tile still says what it waits on, and the session
stops counting as moving once `hung_after_minutes` more have passed (the
ten minutes are counted from the moment the six hours ended, not from the last
write). The same count runs from the last time CPU was seen moving under a
command it waits on: a command that burned CPU two minutes ago is a session
that was moving two minutes ago. That time is kept per session, not per
command, and in memory only: after a restart, CPU from before it is unknown.

Each project card draws a **strip**: one bar per minute for the last 30,
oldest first, the records written by all of the project's sessions and their
subagents (a record without a timestamp, such as a title, is not a write). The
counters ride on the incremental tail the reader already keeps; they add no
read. After a restart a transcript is read from its last 2 MB, so the minutes
before that window are **unknown**, not empty: the strip leaves them as dotted
stubs, and a minute any session in the project could not see is unknown for the
project too. Under the strip, `2 moving · 1 stuck · 0 idle` (and `· 1 waiting`
when one waits): a session is
stuck when its tile carries a kind (below), even while a job runs. A menu the
person opened (`dialog open`) is not stuck, and neither is a busy session whose
processes could not be read.

## Stuck: Needs you, Error, Hung, Limit

A tile that is stopped says so with a **kind**: a tag, a border and a dot in the
kind's colour, a reason, and what the person needs to decide before they jump.
A session has the most urgent kind that holds, in this order, and the card's
state word (under its name) is the most urgent of its sessions':
**NEEDS YOU** (amber), **ERROR** and **HUNG** (red), **LIMIT** (purple), then
MOVING (green), WAITING (blue) and ALL IDLE (grey).

| kind | when | reason | context |
|---|---|---|---|
| Needs you | an open question, an open permission prompt, another request that waits on the person (below), a dialog that says what it waits on (below), or a session line with things left | Question, Permission prompt, Sandbox request, Worker request, Goal proposal, the dialog's own words, "3 things left for you" | the question and its options; the tool and its command; the request's name and nothing more; the line's ask |
| Error | an API or auth error is the session's last word | Overloaded, Auth error, Server error, or the error's own name | the error's words and how long ago |
| Hung | busy, and nothing shows it moving for `hung_after_minutes` (default 10) | "Not moving for 14 min" | the last tool it called and how long ago |
| Limit | the usage limit is the session's last word, or a "Session paused" dialog is open on usage credits | Rate limit, Session paused | when it resets (the error carries it) and how long it has been held; for the dialog, its own words |

A `waiting` session says what it waits on (`waitingFor`, Claude Code's own
word). `input needed` is a question and `permission prompt` a permission
prompt; `sandbox request` (a sandboxed command wants the network), `worker
request` (a teammate's worker asks) and `goal proposal` (Claude proposes a
session goal) each wait on an approval, and read Needs you under their own
name. `dialog open` is a menu or panel the person opened themselves: not
stuck. A word this page has not met reads Needs you too, since Claude Code only
says `waiting` when it waits on someone. The chime rings for every one of them,
as before.

A dialog Claude Code raises itself, and that waits on a choice, also says
`dialog open`, but beside it the registry may carry a `needs` text (the
classifier billing notice, the ultraplan choice, the auto-mode default, a
refused turn's "retry on a fallback model or edit the prompt"). Such a dialog
reads Needs you, and its own words are the reason. The one that is open on
usage credits ("continue on usage credits or switch models") reads Limit,
"Session paused", or "Rate limit" with the reset time when the transcript already
holds the limit's error; things left for you (a session line) read Needs you
before either. A menu
with no `needs` text stays not stuck. Only a `waiting` session's `needs` is
read, and only beside `dialog open`: the same field is written for other
sessions by Claude Code's classifier, and means something else there. The event
log notes when a `needs` text arrives or goes, as a kind (`usage`, `fallback`,
`billing`, `ultraplan`, `auto mode`, `other`) and never as the words.

Known limits (Claude Code 2.1.295, checked 2026-10-19): an interactive session's
status writer leaves `needs` out, so none of the 24 live registry rows had one
and these dialogs still read as a menu until a Claude Code writes it; the managed
settings review has no `needs` text in Claude Code's own table, so it cannot be
told from a menu the person opened; and a refused turn has no marker in the
transcript that has been seen next to the dialog, so it is not detected from
the transcript either.

A failure (a Limit or an Error) is **the last word** until the model answers or
you type: a reply of the model's own, a prompt you typed, a compaction. What
nobody typed does not end it, because it does not call the model: a task
notification, a message from another session, a tool's result, the prompt a
skill expands. Neither do the records Claude Code writes on its own after an
error (a turn duration, a title, a queued line, a snapshot, the "No response
requested." it writes when it resumes a session and no model was called), nor a
slash command run locally or a `!` shell line. A subagent's records are not the
session's. Until then the tile stays Error or Limit and is not turned into Hung.

Hung is `moving` turned round (see Movement), so a session waiting on a
subagent, a background job or a command using CPU is never Hung, for the six
hours such evidence counts and `hung_after_minutes` after. It is also not
said when `/proc` could not answer: the first look at a command after a restart
has nothing to compare its CPU with, and a folder that will not be read, or a
command that exits mid-walk, is no evidence of absence. The same goes for a
transcript that cannot be read: with no writes to see, silence is not known.

The flags the chime reads (`stuck`, `waiting`, `ready`, `tool`) are computed as
before and travel in the roster's `flags`; the kinds are on the tiles. Hung
replaces `stuck` on the overview.

## The header: counts and banners

The header counts what the person is wanted for, from the roster's `counts`:
**3 need you** (a tile that says Needs you), **3 other stuck** (Error, Hung or
Limit) and **5 moving**. A session is in one count: stuck wins over moving, so
a session that needs you while a job runs is counted as needing you, and an
idle session is in none. Routines are not on the overview, so they are in none.
Each tile carries the count it is in (`counted`), so the page counts nothing and
decides nothing.

The browser tab's title is that same "need you" count, read from the same place:
`(3) agentview` while three need you, plain `agentview` at none. It no longer
counts the chime's `waiting`, `stuck` and `blocked`, so the title and the header
cannot say different numbers.

A click on a count lights up those sessions, fades the rest and shrinks every
column with none to its card (the column keeps its width). A second click on the
same count clears it; a click on another count moves the light. A count of
nothing is not a button, and a lit count that falls to nothing clears itself.

A condition of the whole machine is one **banner** across the top of the page,
from the roster's `banners`, never a kind on a tile: every session is held by it
alike. A full disk is free space under `disk_full_mb` (default 500, in
megabytes) on the disk that holds Claude Code's own folder (`CLAUDE_CONFIG_DIR`,
default `~/.claude`), where transcripts are written. It says "Disk full: 212 MB
left where sessions write". A disk that cannot be read is no banner. The page
prints a banner's words as text and looks for nothing of its own.

A provider may say the whole account is held (`Provider.limit()`: `name`, when
the refusal came, when it lifts): a Codex usage limit is the banner "Codex usage
limit reached, resets at 14:20" (with the day when it is not today), until that
time. A limit that names no time is believed for five hours after the refusal.
The banner follows the provider only while it answers; a tile of a session that
was itself refused is still Limit.

## Finished sessions: pills

A session that has been **idle for `finished_after_minutes`** (default 120, a
number of minutes more than nothing, else 120) leaves its column's tiles for a
**pill** at the foot of the column, in the roster's `pills`: its name, how long
it has been idle, the working-on line as the hover, and a click that jumps the
way a tile's does. A pill with nowhere to go says "no terminal" before the click,
and a click on it says why and does nothing: it posts nothing and marks nothing
seen. Pills are never hidden.

It is finished only when **all** of these hold, and any one failing keeps the
full tile however old it is:

- idle, and nothing shows a sign of life: the registry's stop and the newest write
  to its transcript are both `finished_after_minutes` old, a provider's strip of
  writes has none in the last half hour, and no background job runs under it
  (a session waiting on one is never a pill);
- **its handover read**, in the overview (below);
- nothing left for the person: no open question or prompt, no `n` above nothing,
  no Error, Hung or Limit;
- not pinned.

Pills are counted in nothing: not the card's state (a project of pills alone is
ALL IDLE), not its mix, not its strip (unless the project has nothing but pills,
which then has the strip they have), not the header's counts (the page's
"N sessions" counts tiles). Any sign of life -- a prompt, a write, a stuck kind -- makes it a tile
again, and it shrinks again after the next two hours idle.

**Reading a handover.** A tile that has stopped and has not been read shows what
the session said, in quotes, and an "unread" tag (a session that said nothing has
the tag and no quote: "no words" may be a transcript that could not be read, so it
too wants a look before it is forgotten). A jump that reached the
terminal, or a click on a tile that has none, reads it -- the click names the stop
the tile showed (`POST /api/seen {key, stop}`), and only that stop is read: a
session that stopped again since the page's last poll has a handover the page never
showed. What is remembered is not
"you saw this session" but *the stop you read*, so a session that works and stops
again has a handover nobody has read. It is the `read` field of the session's record in `marks.json` in the state folder,
and a separate fact from the chime's `seen` field. **The
chime's seen marks that predate the overview do not count as having read a
handover here**: they say a row was clicked (a jump that failed used to write one
too), and the old row did not put what the session said in front of you. They
keep driving the chime and the `ready` flag exactly as before; a session whose
only mark is one of those stays a full tile, with its handover shown, until it
is looked at once in the overview. A click with no stop (`/api/seen {key}`)
tells the chime and reads nothing. `fleet.mark_seen` writes both stops in one write for a jump that
reached the terminal.

**Pin.** The pin button on a pill keeps it open as a full tile until you unpin it
or the session closes (`POST /api/keep {key, pinned}`; only a live session can be
pinned). A pinned idle session is an ordinary idle tile. The pin is the
`pinned` field in `marks.json`, not in `config.json`, and is dropped when a poll in which its
provider answered no longer lists the session (so a missed poll does not unpin
anything).

A command a session leaves for you in its line gets a **copy** button. The
session-line hook asks for plain text (single quotes, no backticks) and says
where a command goes: inside double quotes, or after `$ ` at the end of the ask,
and how a single quote in either field is written (`'\''`, since the `did` and
the ask both sit inside the hook's own single quotes).
That is a request, not a rule, so `ask` is still free text and `ask_commands.py`
still guesses: text in quotes (straight, curly, « » or backticks), or after a
`$ `, that reads as a command. Two tiers keep prose out: tools with fixed
subcommands (`git`, `docker`, `npm`, `make`, `brew` ...) need one of theirs,
so "git status" gets a button and "git history" does not; every other known
program (`ls`, `rm`, `psql`, `find`, `cd`, `echo`, `ssh`, `python`, `claude`)
needs a sign no plain sentence has after it: a flag, a path, a dot between
letters, a bare number, a string, an `@` or `=`. `sudo` and its kind are
judged by the command after them, and so is what follows `ssh <host>`
(`ssh maple-box docker stop 8617f9d7515d`) when the host looks like one: a
hyphen, a digit, a dot or an `@` in it. "ssh and git push" is prose, and so,
for want of a way to tell, is `ssh maple git status`; a hyphenated word of a
sentence in the host's place ("ssh follow-up git push") is a known limit.
For `ssh` the sign has to be the word right after it (`ssh -t`,
`ssh root@maple`), a quote after the host that holds a command and ends it
or is followed by a shell mark (`ssh maple 'df -h'`, not "ssh on '2222'" or
"ssh maple 'git status' and then tell me"), or a flag after a word that
looks like a host: in "ssh in and run ls -la" the flag is the sentence's. So
`ssh maple -p 2222` gets no button, the safe side.
A path starts a command only when it names a
script (`./deploy.sh`) or a flag follows, because a path with spaces in it
(`~/Google Drive/My Drive`) is a name. `VAR=1 cmd` counts when a command follows it ("N=12 users" does not). After a
`$` the same evidence is needed, because `$` is also money and maths in a
sentence ("the $ diff or the % diff", "in $ per-seat"); a path is a program by
itself, and a program of the project's own (`maple-sync`) needs a script name or
a flag, path or other sign after it.

A `$` command is offered only when it is the whole of its line: nothing but
the sentence's own full stop, `?` or `!` stands after it. Where it ends is read
from a comma, a spaced em or en dash, a bracket opened after a space, a closing
» or ”, a full stop after a word, a run of dots before a capital letter, or a
`?` or `!`; none of those counts inside a quoted
argument, after a flag with a quote or another flag behind it (`-F, '{print}'`),
in `find ! -name x`, or as the `.` or `..` of a command. When words stand after
the end, nothing is offered, because the end cannot be told from a comma that
belongs to the command. A command that ends in a dot the session may have meant
as its full stop (`rm -rf ~/.cache/maple/*.`, `cd ~.`, `pip install -e ..`) is
not offered either; `-e .` and Go's `./...` are. Only the last `$` command of a
line can be offered, because the words between two prompts ("make build and $
make test") could be an argument of the first. Whatever stands after a `$`, or
between quotes, claims every quote inside it, so a command the lists do not
know (`fly ssh console -C "rm -rf /data"`) never has its argument offered as a
command of its own.

Three more shapes, from what sessions really wrote (ticket 18). Claude Code's
`!` prefix is looked past and never copied (`$ ! bash x.sh` copies `bash
x.sh`): whether the command goes into a Claude prompt is the person's call, and
they add the `!` themselves; it counts once (`! ! rm` is not offered). A `$` the session escaped
(`\$ make test`) is still a prompt. A slash command to type in a Claude pane
shares its shape with a web route (`/login`, `/status`, `/add-user`), so after a
`$` it counts when Claude Code has it built in or it names a plugin's skill
(`plugin:skill`), and in quotes only a `plugin:skill`, or a built-in with
arguments that are no words of a sentence (`"/autocompact 450k"`, `"/compact
--keep-tools"`); `"/login"`, `"/add-user"` and `"/review the PR"` stay words. A
`+` standing alone before a program's name (`git commit + git push`) is the
sentence's "and": two commands in prose, and nothing is offered.

A quote opens after a space, a bracket, a colon or a comma and closes before a
space or punctuation: one glued to a word or an `=` (`--title="x"`) is part of
an argument. When a quote mark stands somewhere that no pair claims (a quote
never closed, a line cut inside one), which marks open and which close is not
known, and no quoted command is offered on the line; an apostrophe at the end
of a word (`users'`, `po'`) only doubts the single quotes. A quote after a
program that runs what it is given (`ssh`, `watch`, `timeout`, `docker`,
`tmux` ...) in the same clause is that program's argument, meant for another
shell, and so is one right after a flag; neither is a command of its own.
Between `« »` a space each side is how French sets it.

What always holds, on any text: what a button copies is a piece of the ask,
stripped, as the store holds it (the hook folds every run of whitespace into
one space, so two spaces inside a quoted argument are copied as one), markup in
it is shown as text and never run, the guesser does not raise, and its time
stays bounded (a text longer than any line can be, 400 characters, offers
nothing). A wrong guess is a different
thing: where a command ends and which words are one cannot always be told, so
the shapes below are named and accepted. A wrong guess on a line a session
really wrote is a bug; on a shape listed here it is a known limit.

Known limits, accepted:

- A command named bare, with no quote and no `$` (`run git status and tell
  me`, `Run the wizard: bash ~/stage/wizard.sh`), gets no button: a sentence
  that holds a command cannot be told from one that does not, and the hook asks
  for the quotes or the `$ ` to say which it is. Ticket 18 tried an evidence
  rule for it and three hunts each found prose it took for a command
  (`Run failed: npm run build`, `git pull in ~/maple`); ticket 19 holds it.
- A single quote in the ask or in the `did` reaches the store whole only if the
  session writes it as the hook says (`'\''`); that is the session's doing, and
  nothing in the page can see it done wrong. Written correctly, a command with paired single
  quotes (`find . -name '*.md'`, `git commit -m 'fix the build'`, a `curl -H '...'`
  with `$(...)` inside) is stored byte for byte, nothing in it expanded or run,
  and is offered; a command with a lone apostrophe (`echo don't panic`) gets no
  button, as before (to a shell, `it's` opens a quote). Written bare, in either field, a single
  quote ends the hook's own quoting, and bash takes the quote marks out
  (`find . -name *.md`), runs what a `$(...)` inside holds or what follows a `;`
  in the session's own shell (a bare apostrophe in the `did`, "the parser's bug",
  shifts the quotes of the ask behind it), or makes `team-line` refuse the line.
- A program the lists do not know (`tiroir-work next` in quotes) gets no
  button, and neither does a known tool with a subcommand its list lacks
  (`"npm login"`, `"git lfs pull"`), or a slash command that is neither built
  in nor named like a skill (`"/boss"`), or one in quotes that is not a
  `plugin:skill` and has no arguments (`"/mattpocock-wayfinder"`). After a `$`
  a built-in with arguments is taken for a slash command even when it is a
  route (`$ /status --json`). A title that starts with a tool's name and a
  sign (`"python 3.12"`), or with a tool and one of its own subcommands
  (`"git rebase workflow"`, `"pip install problems"`), gets one.
- A `$` command with no sentence end after it runs on into the words that
  close the sentence (`Run $ git push origin dev now?` offers `git push origin
  dev now`; a colon or a semicolon after it does the same, and languages that
  put the verb last, Dutch above all, always do: `Kun je $ git push origin dev
  draaien?` offers `git push origin dev draaien`; a program that takes one word,
  `make test now`, is offered nothing). A word that is both a program and a word of a sentence after a
  `$` (`$ diff` as in "$ diff or % diff") is judged like a quoted one: it
  needs a sign, and money prose with a hyphenated word and a number after it
  (`$ per-seat price be 12 or 15`) passes.
- A quoted argument is told from a command only after the programs listed
  above, and only within the six words before it, the program among them:
  `ssh` with six or more words of options before the quote, a program that runs a string but is not
  listed (`pm2 start "npm run start"`, `npx concurrently "..."`,
  `git submodule foreach '...'`, `hyperfine`, `trap`, `screen`), and a quoted
  argument of a program that runs nothing (`echo '...' >> ~/.bashrc`,
  `ps aux | grep "node server.js"`, `git config core.sshCommand "..."`) are
  offered as commands.
- Sentence punctuation written inside the closing quote, the American way
  (`"git push origin dev."`), stays on the command. `"pip install -e ."` and
  `"git add ."` are right as they are.
- A mark that closes a `$` command without being a sentence end stays on it:
  `*`, `_`, `’` and ` |`; and a Python dunder at the end of one
  (`$ rm -rf tests/__pycache__`) is read as a markdown closer and cut to
  `tests/__pycache`.
- The hook folds a command's lines into one, so a heredoc (`<<EOF`) or a `\`
  continuation is offered as a one-line command that is not the one written.
- A session's line file, its turn file or its kept `did` (the three files the
  hook keeps for it) behind a filesystem that has stopped answering (a link
  into a network mount that went away) is waited on for half a second, once, and
  reads as no line until the mount answers. The read stays out on a thread of its
  own and cannot be given up on, so a process that ends while it is out ends when
  the mount answers or is cut loose (`fusermount3 -u -z`). The other files the
  page reads (`config.json`, `marks.json`, a repository's `.git/config`) are not
  bounded this way.

What is not offered, so that half a command is never one click away: a command
cut by the line's length, one with a quote left open, a bracket that closes
something outside it, an apostrophe (to a shell, `it's` opens a quote), a backtick (pasted, it would run what it holds), a quote
that holds an escaped quote or a quote of its own kind, a quote with a space
inside against its marks (two phrases mispaired), a quoted command that ends in
a comma, a quote right after a flag (`sh -c "rm -rf x"`: the argument of that
flag, meant for another shell), and the quotes inside any of these. `20 $` is an amount and `$5` is
money, never a prompt. Only the session's own line is guessed on, the one it
wrote as its one thing left. Words read out of its last message are shown as
before and get no button: reading them takes out `*`, `_`, backticks and `#`,
so a command in them is not the command the session wrote. The tile carries
the list as `guessedCommands`, and the page prints one row per command with its
buttons. Copying puts the text on the clipboard and sends nothing to the
server.

## The run button

Beside copy, a command on a tile has **run**, on the laptop and on the phone
alike (`runcmd.py`, `POST /api/run`). A first tap arms it ("Sure? run"), a
second runs it. What it does depends on the command:

- **A permission prompt's command**: run presses Enter in the session's pane,
  which answers "1. Yes". It does so only while the session waits and its
  screen shows that dialog, with exactly that command between the dashed rules
  and the cursor on "1. Yes". Whitespace inside the command counts, and a
  line the screen wrapped must break where the command has exactly one space:
  a word cut because it is longer than the line is refused.
- **A guessed command**: run types `! <command>` into the session, Claude
  Code's shell mode, so the command runs in the session's folder, the output
  lands in its conversation and the session carries on. A question it waits on,
  as the roster tells it, is closed with Escape first; a permission dialog, a
  menu or a draft in its prompt gets no key and the run is refused. Enter is pressed only once the input box
  shows `! <command>` exactly.

The page sends the session, which of its commands, and the command it showed
when the tap was armed. The server reads the command out of the roster again
and refuses when it is not the one shown. Only one action types into a pane at
a time (`remotectl.KEYS`, shared with `/rc`). A session that is not Claude in a
tmux pane (`typeable` on the tile), and a Claude command such as `/compact`
(one slash, at the start: `ask_commands.is_claude_command`; a path has more),
get copy only. `/rc` holds the lock only while it types, not while it waits
for its link. The event log records a run with a hash of the command, never
the command, since a permission prompt can carry a token inline.

Who can run: any page that passes the POST guard (same origin, `X-Fleet: 1`),
so the laptop and the `AGENTVIEW_EXTRA_ORIGINS` phone origin over the tailnet.
That is the same reach the merge desk's buttons already have.

## After a reboot

tmux-resurrect brings tmux back, but every pane that ran Claude comes back as
a bare shell and the WezTerm windows do not come back at all. `snapshot.py`
covers the rest.

- `agentview-snapshot.timer` runs `snapshot.py save` every 2 minutes. It records
  each interactive Claude session (id, launch flags, name, tmux pane), the
  layout of every tmux session that hosts one, and which WezTerm window and tab
  showed what. Files go to `~/.claude/agentview/snapshots/`, and a save is
  skipped when nothing moved.
- `agentview-restore.desktop` (copied to `~/.config/autostart/`) runs
  `snapshot.py restore --login` once per boot. It takes the last snapshot of
  the previous boot, waits for tmux-continuum, runs `claude --resume` in each
  pane it came from (an idle shell only, never over a running program),
  reopens the WezTerm tabs and seeds cc-agent-names so each session gets its
  old name back. Anything already running is skipped.
- The page shows **↺ reopen N** while sessions from the last boot are missing.
- **⤓ save now** saves the snapshot on the spot, for the minute before you shut
  down: a session started since the last 2-minute tick would otherwise not come
  back. It answers **✓ saved**, or **✓ up to date** when nothing moved since the
  last save. The tooltip says when that was.
- A turn cut off by the shutdown is lost; the conversation up to its last
  finished step is not. Commands and background tasks running at that moment
  are killed, and a resumed session comes back idle: tell it to carry on.
- The same timer names every WezTerm tab after what it hosts: `Name · topic`
  for one session, `project · Name, Name +n` for several. A title you set by
  hand is left alone. `snapshot.py tabs` does it on demand.

`snapshot.py show` lists the last boot's sessions and marks the missing ones.

## Closed today

**⟲ closed N** lists every conversation this boot's snapshots saw that no
longer runs: a tab shut by mistake, a worker nobody went back to. Each line
shows the name it had, Claude's title for it, its directory and when it was
last seen. Names are handed out again during the day, so the title is what
tells two Tareks apart.

- A click resumes it in a new WezTerm tab (`claude --resume <id>` with its old
  flags, in its old directory) and gives it its name back.
- **×** takes one off the list for good, for a session you closed on purpose.
  The ids go to `~/.claude/agentview/dismissed.json`.
- A conversation replaced inside its own terminal (`/clear`, `/resume`) is not
  closed: its process still runs, so it is left out.
- A session that started and ended between two 2-minute saves was never
  written down, and cannot be listed.

A click on a live row whose tmux session no terminal is attached to opens a
WezTerm tab on it (`tmux attach`), instead of selecting a pane nobody can see.

## Search

**⟲ closed N** knows this boot and nothing before it. The box next to it,
*search old conversations…*, searches every interactive conversation this
machine has had, from any day, running ones included. Type three characters
or more; each row is one conversation and shows its name, Claude's title for
it, the project, the day it was last active, and the exchange that matched,
with the matching words marked. Newest first: the conversations that say
your words are ordered by the day they were last active, and within one day
the best match goes first, words and meaning together. Those found only by meaning come after
them, however recent.
A click on a row brings that conversation to the front.
Ask in your own words too: the box also finds a conversation by what it
means, when none of your words is in it.

- **A click.** A conversation that runs is jumped to, like a live row: its tab
  comes forward and nothing is opened. A closed one is resumed in a new WezTerm
  tab, the way the closed list does it: `claude --resume <id>` in its old
  directory, under its old name. The flags come from the newest snapshot that
  had it; snapshots go back a few days only, so for an older conversation they
  come from the transcript, which knows the directory it is filed under and the
  permission mode it last ran with (`--permission-mode default` is asked for by
  name, so the resume does not fall back to the settings default). A directory
  that no longer exists is said on the row and nothing is launched. Clicks are
  answered one at a time, and a claude that was launched for the conversation
  and has no peer file yet counts as starting, so a second click while the
  first tab comes up (or two at once) opens nothing more. Each one is logged
  as `revived` (with its `source`, `snapshot` or `transcript`) or `jumped`, in
  `~/.local/state/agentview/events.jsonl`.
- **What counts.** Transcripts whose `entrypoint` is `cli`. `claude -p` runs
  (`sdk-cli`) and subagent transcripts are left out.
- **What is indexed.** One passage is one exchange: a prompt you typed and the
  text of the assistant's reply. Tool calls and results, thinking,
  `<system-reminder>` blocks, hook output, skill bodies and slash-command
  markup are stripped (`/rem notes` stays `/rem notes`). A turn someone else
  started (a peer's message, a finished background task) opens an exchange of
  its own with an empty prompt: the reply is indexed, the message is not.
  An exchange over 6,000 characters is cut into pieces.
- **Matching.** Every word must appear. The last word also matches as a
  prefix from three characters on, so a word still being typed already
  finds something. `"two words"` in quotes is a phrase. Case and accents do
  not matter. That is the keyword half; meaning search (below) adds to it and
  does not need the words to match.
- **Meaning.** The text of a passage, and the words you search for, also go to
  an embedder: a small HTTP service, run on a machine of your own, that turns
  text into a vector (EmbeddingGemma-300m, int4, 768 dimensions). A question
  lands near the passages that say what it says. The two lists of
  conversations, by words and by meaning, are merged by reciprocal rank
  fusion, so a conversation found both ways outranks one found either way,
  and a row found by meaning alone is tagged *by meaning*. A passage counts
  from a cosine similarity of 0.35: on 541 conversations, unrelated queries
  (recipes, football, gibberish) put their best passage at 0.37 or lower, and
  real ones at 0.43 or higher.
  - *What is sent.* A passage's text, to the embedder's document endpoint (at
    most 100 texts a call), and your query, to its query endpoint. The model
    reads the two differently and the wrong endpoint does not fail, it ranks
    worse, so the two paths are two methods. Never a name, a title, a path or
    a project.
  - *Where it is.* Not in this repo, which is public. A local file, mode 0600
    (one others can read is refused, it holds a key):
    `~/.config/tiroir/agentview-embedder.env`, or the path in
    `$AGENTVIEW_EMBEDDER_ENV`, with `EMBEDDER_URL=` (scheme, host, port) and
    `EMBEDDER_API_KEY=`. Read on every search, so a change needs no restart.
  - *One model.* The index is built for one model, `google/embeddinggemma-300m`,
    by the exact name its service reports, at 768 dimensions, with both prompts
    named by the service. A vector that is not a finite number is refused too. Any other service, the bge-m3 one on
    the same machine included, is refused: nothing is embedded and meaning
    search is off with that reason.
  - *Vectors* are stored in the same SQLite file, with the model's identity as
    its model endpoint reports it (model, dimensions, both prompts, maximum
    length). When that changes, every vector is dropped and embedded again:
    vectors from two models are never in one index, nor compared. The identity
    is asked afresh for every query and every batch, before and after; a batch
    made while the model changed is not stored, and a query made while it
    changed is not used.
  - *When it is off.* Not configured, unreachable, not ready, or serving
    another model than the vectors came from: the rows are the keyword ones,
    the answer carries `meaning: {"state": "off", "why": ...}`, and the page
    says so above them. The reason never names the host. A mistyped
    `EMBEDDER_URL` is the same case, not an error. A box that is off
    costs the first search about half a second (its connect timeout), and is
    left alone for the next 30 s; a live one is given 1.5 s to answer.
- **Names.** The name the conversation last had: its peer file while it
  lasts, then agentview's own log (`~/.local/state/agentview/events.jsonl`,
  which goes back as far as its rotation), then whatever Claude Code wrote
  into the transcript. Every run asks again for every conversation, so a
  session renamed while it sat idle is caught. The index keeps the name once
  found, so it outlives both.
- **The index** is one SQLite file with FTS5, `~/.claude/agentview/archive.db`,
  mode 0600 like the transcripts it comes from. Nothing leaves the machine
  except what meaning search sends, described above, and the excerpts that
  [summaries](#summaries) send to Anthropic through the CLI, as any
  conversation you have with Claude Code does.
- **Keeping it current.** `agentview-archive.timer` runs `archive.py update`
  every 5 minutes. It reads only transcripts whose size or mtime moved, and
  only from the start of their last exchange, the one that may still be
  growing. A transcript that moved without growing, or in which anything
  already read changed (a hash covers every byte up to the resume line), was
  rewritten rather than appended to, and is read again from scratch, so
  nothing it no longer says stays findable. One that
  is gone leaves the index. Then it embeds the passages that have no vector
  yet, a batch at a time and committing after each, so a run cut short keeps
  its work. With the embedder off the keyword index is brought up to date all
  the same and the run says so: `archive.py stats` shows it under
  `last_run.meaning`.
- **Speed.** The first run over 534 conversations took 19 s on a quiet
  machine and 38 s on a busy one (load 6.5), and wrote 7,629 passages
  (48 MB); half of it is parsing JSON. A run with nothing new takes about
  0.15 s, most of it reading the log for names, and a search a few
  milliseconds, grouped by conversation in SQL. The search is its own request (`/api/search?q=`) and never
  part of the roster poll.
  With meaning on, the first run also embedded all 7,665 passages of 541
  conversations: 128 s in all, 106 s of it embedding, and the file grew to
  75 MB. Later runs embed only what is new. A search that goes through the
  embedder takes 120 to 160 ms (it reads every vector and scans them with
  numpy), a keyword-only one 3 to 8 ms.

```bash
python3 archive.py update        # what the timer runs; -v lists each file read; embeds what is new
python3 archive.py search words  # what the box would show, meaning included
python3 archive.py stats         # what the index holds, and how the last runs went
```

The schema is written down at the top of `archive.py`. It carries a version,
and an index built by another version is thrown away and rebuilt: it is
derived from the transcripts and holds nothing they do not. The one exception
is the summaries, which cost a model call each and are kept through a rebuild.

### Summaries

Under a result's title sit two lines: what the conversation was about, and
where it stood when it stopped (finished, waiting on you, left half-way). That
is what tells you which of five similar conversations to reopen. A
conversation with no summary yet shows only its title; one that has moved on
since its summary was written shows it dimmed.

- **Who writes them.** `claude -p --model haiku`, through the CLI and the plan
  it is logged in to, never the API: `ANTHROPIC_API_KEY` is taken out of the
  run's environment, so a key in your shell cannot turn it into a paid call.
- **What the model is shown.** Claude's title, the first three things you
  typed, and the last two exchanges (the end of each reply, where it stopped),
  read from the index, so tool output and hook text are already gone. About a
  thousand tokens; never the middle. It goes in on stdin, not on the command
  line where any user could read it in the process list. It does leave the
  machine, as your conversations with Claude do.
- **When.** A conversation that has been quiet for 10 minutes and whose text
  has changed since its last summary. "Changed" means what the model would be
  shown, hashed: a transcript that only grew by tool output costs no call.
  A summary that fails three times for the same text is left alone until the
  text changes; three failures in a row end the run (the quota is gone, or
  nobody is logged in). A failure says which of a few known causes it was and
  nothing claude said: that may quote the conversation. A summary is stored
  only if the conversation is still as it was when the model was asked, so
  one that changed meanwhile is dropped and asked about again next run.
- **Pace.** At most 12 per run (`PER_RUN`), and `agentview-summaries.timer`
  runs every 10 minutes. The first backfill, about 510 conversations, is 43
  runs, about 7 hours. Measured on 2026-09-29 over 32 real calls: 3.3 s a call
  (2.9 to 4.1), so about 28 minutes of model time all told, and about a cent a
  call at list price. Afterwards a run finds a handful, or nothing. Most
  recently active first, so the conversations you are likeliest to search for
  are done first.
- **Not a session.** The run is `--safe-mode`: no hooks (so it cannot write a
  team line, log the prompt into the usage study, or fire a chime), no
  plugins, no CLAUDE.md, no MCP servers, and `--tools ""` so there is nothing it
  could run. Thinking is off (`MAX_THINKING_TOKENS=0`): on, Haiku spent 1,700
  to 3,800 tokens thinking about a two-line answer and a call took 10 to 50 s;
  off, the same two lines take 3.5 s. Hooks off does not keep it off the page,
  though: the run writes a peer file like any session, and the page listed one
  in *No project* while it ran. So it runs in `~/.claude/agentview/summaries`,
  and a headless session there is neither listed on the page nor written to
  the log (`providers/claude.py`, `is_helper`).
- **Their transcripts.** Each run is a `claude -p` run, so it leaves an
  `sdk-cli` transcript, in a project folder of its own. The index skips it
  (only `cli` counts) and `retention.py` deletes it after 30 days, like every
  headless transcript (both are tested on a transcript in the shape a run
  leaves). About 510 of them for the backfill; a few a day after.
- **Where they live.** A `summaries` table in the same index file, keyed by
  conversation. It goes with its transcript, and it survives a rebuild of the
  index.

```bash
python3 archive.py summarize             # what the timer runs: at most 12
python3 archive.py summarize --limit 3 -v
python3 archive.py summarize --dry-run   # how many need one; asks nothing
```

## Providers

The page does not know Claude Code. It knows *providers*: one module each
under `providers/`, and each answers one question — which of its sessions are
alive right now, and how is each one doing. The core (`fleet.py`) turns those
facts into rows: the project, the flag, the two lines, the order.

```python
class Provider:
    name: str                    # "claude", "codex" -- no colon
    capabilities: set[str]       # jump, branch, waiting, name, status

    def live(self) -> list[dict]: ...     # the sessions alive now
    def jump(self, session): ...          # optional; None = use the pid
    def limit(self) -> dict | None: ...   # optional; the whole account is held
```

A session needs five things: `id` (stable within the provider), `cwd`,
`status` (`busy` | `idle` | `waiting`) and `updatedAt` — milliseconds epoch
of the moment the status changed, not the last activity, because that is the
moment the *ready* tick is keyed to. Everything else is optional and the core
fills in what a provider leaves out; nothing a conforming provider sends can
make the page throw. `extras` is a small dict of strings the page shows as
badges without knowing what they mean — a model, a cost.

Two capabilities change what the core does. Without `waiting` the chime never
rings for that provider's `status`, because it cannot tell a question from work;
the one exception is a waiting row carrying an open request in `asking`
(Codex's escalated command), which rings. Without
`jump` no row of its can raise a terminal. The others say whether a missing
field is absent or will never exist: a Claude row without a branch is a
session outside a repo, a Codex row without a name is a provider that has no
names.

Every store is keyed `provider:id` — `assign` and `lines` in `config.json`,
`marks.json` — and a bare id left over from before is given `claude:` when
`marks.json` is first built, once, from the older `seen.json` and `finished.json`,
which are left alone. Each `live()` runs under a time budget and inside a `try`: a
provider that fails a poll gets a *down* badge next to the count and the
others carry on, and its read-marks are left alone until it is back, so a
missed round cannot bring everything you had read back as ready.

### Claude Code

Peer files, transcripts, the `team-line` hook: everything above. It is the
complete case, which is why the contract was designed on the other one.

### Codex

Codex gives the disk and withholds the state. `~/.codex/state_5.sqlite` has a
row per thread — cwd, branch, the first prompt as a title, model, tokens, and
no name on any of the 552 rows here. `~/.codex/sessions/*/rollout-*.jsonl` is
the transcript, written from the moment the session starts; `task_started`
means busy, `task_complete` and `turn_aborted` idle, `agent_message` is what
it said. And `~/.codex/thread-writer-locks/<id>.lock` appears when a session
starts — and **stays behind after a SIGKILL**, so the directory alone lies.

A Codex session is live when its lock exists *and* some process holds its
rollout open. A running `codex` keeps the file in `/proc/<pid>/fd`, and the
file name carries the thread id, so pid and session match exactly. That pid
is what a click jumps with. Where `/proc` cannot be read — hidepid, a
container, another user's process — the row shows without a jump; no pid is
invented. The `/proc` walk costs ~26 ms on this machine and happens once per
new lock, not once per poll: a holder is remembered and re-checked with one
`readlink`, and an orphaned lock is remembered too.

Not every live thread is a session. The ones Codex starts for itself, an
approval reviewer or a spawned subagent, say so in their `source`
(`{"subagent": {...}}`) and get no row. A spawned subagent's writes, and an
approval it waits for, count as its session's; one whose session is gone is not
shown. The `codex-<pid>-<id>.json` record the session-names hook writes gives a
row its name and, for a session held by Codex's app-server (which has no
terminal), the terminal client a click raises. Claude's provider skips those
records.

Codex knows busy from idle and nothing about waiting, so it declares neither
`waiting` nor `status`, and no Codex row is ever `waiting` on its own. One
thing rings all the same: a Codex row that turns Needs you, an escalated
command with no answer yet, plays the same two-stroke chime as a waiting Claude
session, once per new wait. `flags` carries that row as `waiting` for the
chime (the tile's own `flag` stays as it was), so the same wait on later polls
is silent and a new wait after it ends rings again. A Codex row that is busy or
idle stays silent. It has no hook either, so its two lines come from the last
thing it said — the fallback that fills the words and never raises the count.

What the overview reads from the rollout, with the same words as for Claude:

- **Writes per minute**: every record is stamped, and the file is flushed on
  each append, so the project's strip counts the records (the counting is shared
  with Claude, `providers/minutes.py`).
- **Limit and Error**: a turn ends with `task_complete`, and when it failed
  `error` holds `message` and `codex_error_info`. `usage_limit_exceeded` is
  Limit, every other value is Error with its own name. The time the limit lifts
  is not a field: it is the end of the message ("try again at 2:35 PM", or with
  its day), in the machine's own time zone, and is read from there (all 294 on
  this machine parse). The next turn clears it.
- **Needs you, inferred**: Codex never writes a request for approval, but the
  call it is about is there: an `exec_command` with `sandbox_permissions:
  "require_escalated"` and no output yet, in a turn of a session that can ask
  (`approval_policy` is not `never`). The call is written two ways, both read:
  a `function_call` with JSON `arguments` (until August 2026), and a
  `custom_tool_call` named `exec` whose `input` is a script calling
  `tools.exec_command({...})` (since). The script is read as far as JavaScript
  is: a text is one thing whatever it says and a comment is nothing, so a
  command that only mentions the words is not a request. It reads as a permission prompt with the
  command (and a copy button), the status is `waiting`, and Hung never gets to
  say anything about it. An escalated command the person allowed and that is
  still running reads the same until its output arrives; the rollout cannot
  tell them apart.
- **Hung is not said for Codex.** Codex writes nothing while a command runs (a
  busy stretch of 60 minutes ends in the command's output on this machine) and
  nothing here looks at the processes under it, so silence is not known to be
  silence.
- **`codex exec` runs** (1,567 of 1,813 rollouts here) are not tiles: a run
  says what it is (`codex exec`, or `codex review` when its rollout entered
  review mode) and the processes above it, nearest first (`providers/procs.py`
  `ancestors`: up the parents, ending at the first thing it cannot vouch for, a
  parent that is gone or not readable, one that started after its child because
  its number was reused, or a child whose parent changed while it was read). The
  roster looks for a session of any provider among them (`runs.py`): the run is
  then a job of that session ("waiting on: codex review, 2 min"), the session
  counts as moving, and the run's writes are added to the session's own, once.
  When the run sits under one of that session's background tasks (its shell
  writes to `tasks/<id>.output`; `procs.task_above`), the run says which
  (`task`) and is that job, not a second one. While a session is in the middle
  of a call of its own, the call names what it waits on first.
  A run with no such session (not found, not running, a routine) is a tile of
  its own tagged `exec`, placed by the folder it was launched in. Two rollouts
  held by one process (`codex exec review` writes one for the run and one for
  its review thread, whose `source` is an object, not a word) are one run.
- **The usage limit** is the account's and outlives the run that hit it, so it
  is looked for on disk, every ten seconds, not in the live sessions: the newest
  finished turn of the rollouts in the last eight day folders, when it is a
  refusal. It is one banner until the time it lifts.

## Run it

```bash
python3 server.py          # http://127.0.0.1:8765
```

Settings live in `config.json`, which is yours and not in the repo:
`config.example.json` is read until you copy it there, and the page writes
its own changes -- pins, labels, assignments -- into `config.json` alone.

Or as a service that survives reboot:

```bash
cp agentview.service ~/.config/systemd/user/
systemctl --user enable --now agentview
```

The server puts `~/.local/bin` (where `uv tool` installs sheaf, and where
`claude` installs itself) last on its own PATH when it is not there, as under a
service that started before the desktop session handed systemd its PATH.

The search box needs its index kept current (see [Search](#search)):

```bash
cp agentview-archive.service agentview-archive.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now agentview-archive.timer
```

The two lines under each result are written by a second timer, paced so the
backfill does not spend the plan's quota at once (see [Summaries](#summaries)):

```bash
cp agentview-summaries.service agentview-summaries.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now agentview-summaries.timer
```

Bound to `127.0.0.1` deliberately: the page shows your prompts verbatim, which
is client work and occasionally a credential someone pasted into an error.

To reach it from another device, put a proxy in front of it, such as
`tailscale serve --bg --https=8445 http://127.0.0.1:8765`, and name that
proxy's origin in `AGENTVIEW_EXTRA_ORIGINS` in the unit (`Environment=` in a
drop-in under `~/.config/systemd/user/agentview.service.d/`), several separated
by commas or spaces:

```
AGENTVIEW_EXTRA_ORIGINS=https://tiroir-xps-15-7590.tail23d36e.ts.net:8445
```

What this opens: **everyone who can reach that name reads every prompt on the
page and can press every button**: jump, rename, restore, Paste text out of the
keyring. Behind `tailscale serve` that is every device on the tailnet, and
anyone a device is shared with; `tailscale funnel` in place of `serve` would
make it the whole internet. The server still listens on `127.0.0.1` only.
Each entry is `scheme://host[:port]` (a name or an IPv4 address, not IPv6),
compared exactly: a request passes when
its Host names an entry's host and port, and an Origin it sends is that same
entry. A rebound name, another port, a lookalike suffix or `http` for an `https`
entry is refused as before, and a POST still needs the `X-Fleet` header. An
entry written wrong opens nothing; the server prints the entries it takes and
the ones it ignores at start. Unset, nothing beyond `127.0.0.1` and `localhost`
passes.

### Tiroir pages that raise a pane (`tiroir_origins`)

A page served by a tiroir can bring a session's terminal pane to the front: it sends `POST
/api/jump` (or `/api/reopen` for an ended session) to `127.0.0.1` from the browser. Name the
tiroir in `config.json`, one line per tiroir, shipped empty in `config.example.json`:

```
"tiroir_origins": ["https://first.tiroir.example"]
```

An entry is `scheme://host[:port]`, compared exactly; one with a path, a `?` or `#`, user info or any
whitespace is ignored. For a listed origin the server answers the
preflight (`OPTIONS`) with CORS and `Access-Control-Allow-Private-Network: true`, and lets its POST
through on those two routes, `X-Fleet` header and a Host naming this server still required. No other
route, no other origin, no other Host. Read on every request: no restart. Chrome asks the person
once per origin and profile.

**What a listed origin can do:** it trusts the origin, not a page. Any HTML served from it can
raise a pane of any live session it knows the key of, and reopen an ended session by its id. It
cannot read a reply to anything else, rename, dismiss or read a Paste. Its answer to a jump or a
reopen is `ok` and `did` only: the command run, the working directory and the reason stay on this
machine. A body that is JSON but not an object is a 400 with a JSON error, on every `/api/` route. Never list a client's tiroir
without Thierry.

### Found items and `desk_found_repos`

The daily scan puts green, mergeable PRs nobody handed over on the desk as found items, so you see that they
wait. It reads what merging one ships (`deskships`), which covers workflows on GitHub and nothing else: a repo
that deploys by a VPS pulling `main`, or by Cloudflare Pages, looks like a repo that ships nothing. So a found
item is pressable only on a repo you vouched for in `config.json`:

```json
"desk_found_repos": ["sweatshop-ai/sheaf", "thinkingtoo/agentview"]
```

Names are `owner/repo`, compared without regard to case. Without the key those two are vouched for; with the key,
exactly what it lists (an empty list vouches for none, and anything that is not a list of names too). On any other
repo the item appears, and its press is refused with "found by the scan on a repo that may ship outside GitHub:
ask the session that made the PR to hand it over". A session's `desk ready` replaces the found item and is
pressable as any hand-over is. The list is read at each press, so no restart is needed.

### The merge desk from the phone

With `AGENTVIEW_EXTRA_ORIGINS` naming the `tailscale serve` origin (above), this server also
relays the merge desk page to the laptop's sheaf hub, which answers only on `127.0.0.1`. The
FleetView link in Open WebUI's rail points at `https://<laptop name>.<tailnet>.ts.net:8445/desk`,
which sends the phone to the desk page; a press there ticks the item exactly as a press on the
laptop does, and the watcher merges the commit that was pinned.

`deskrelay.py` answers for the desk page alone:

- **What passes:** the desk page's own document; `GET /_/doc` and `GET /_/live` for the desk's
  address; `POST /_/tick`, `/_/comment` and `/_/seen` whose body names the desk's address. A path
  is compared as written, nothing is decoded first, and what goes to the hub is rebuilt from the
  desk's address, never copied from the request. Another document, every other `/_/` route
  (save, jump, tell, export, the index, sign-in), a crafted path and a body that names another
  document are refused here with a 404 before the hub is asked.
- **Who may edit comments, and why all five ops pass:** `POST /_/comment` passes the hub's five
  `op` values: `add`, `reply`, `status` (resolve), `edit` and `delete`. Only Thierry's own tailnet
  devices reach :8445 (laptop, phone, tiroir-tdm, all his), and he resolves and edits his own
  comments on the desk from the phone, so the relay does not narrow them to a reply. Anyone who
  could reach :8445 could do the same to the owner's comments on the desk; that is why the
  tailnet's device list is the access control here. A sixth `op` (or none) is refused here with a
  400, not left to the hub. `COMMENT_OPS` is a copy of the hub's `OPS` (sheaf `hub/handler.py`), and
  `tests/test_desk_relay.py` fails when the installed sheaf's list and the copy differ.
- **No Tell:** a comment with `tell` set would make the hub run the laptop's own agent session;
  the relay refuses it.
- **Who the hub sees:** the relay signs in itself (`sheaf signin-url`) and sends that cookie. The
  caller's cookie and credential headers go no further, and the hub's cookie never comes back.
  The phone holds no hub credential, so the exposure is the one above: whoever passes this
  server's Host and Origin check can press, and now that includes the desk's Merge buttons.
- **Host and Origin:** rewritten on the request to the hub only (Host `127.0.0.1:<port>`, Origin
  `http://127.0.0.1:<port>`), so the hub's own check is unchanged for everything else. In front of
  that, a POST here needs an Origin that is this server's own or an extra entry, exactly; with no
  Origin it is refused (the desk page cannot send `X-Fleet`, the Origin is its guard).
- **Local programs:** the hub used to refuse any local program that was not signed in. A program on
  the laptop that sends a loopback Origin to this server can now press the desk too.
- **Streams are capped:** each open desk page holds an AgentView thread and a connection to the hub
  for as long as it is open, so one client holds at most 6 `/_/live` streams and all clients 24; one
  more is refused with a 429 and `Retry-After: 30` until a stream ends (a stream whose phone went
  away is let go at the hub's next write, within 25 s). The client is the address `tailscale serve`
  puts in `X-Forwarded-For`, else the connection's own.
  - **Does `X-Forwarded-For` reach the relay?** Yes. `tailscale serve`'s reverse proxy
    (`addProxyForwardedHeaders` in tailscale's `ipn/ipnlocal/serve.go`, read at main on 2026-11-14,
    the laptop runs 1.104.2) *sets* `X-Forwarded-For` to the tailnet address of the device that
    connected, replacing any value the device sent, so each device has its own bucket of 6 and a
    device cannot widen it through the proxy.
  - **What a local program can do, and why that stays:** the proxy connects from `127.0.0.1`, as a
    program on the laptop does, so the relay cannot tell the two apart and cannot trust the header
    "only from the proxy". A program that sends its own `X-Forwarded-For` per stream escapes the
    cap of 6 but not the total of 24, and it can already do more through this server, as the
    "Local programs" item says (press the desk). The cap guards against one phone with a stuck
    page, not against a program on the laptop, so this is accepted.
- **Slow questions don't queue:** finding the hub (`sheaf open`, up to 60 s) and signing in (up to
  45 s) hold no lock. Requests that ask meanwhile share that one run, and a hub already known is
  answered at once.
- **When it does not answer:** the laptop's sheaf hub is not running and cannot be started
  (503), or its answer to `sheaf open` is not an address the relay can read (503), or the relay
  cannot sign in (503). Nothing is merged while the laptop is off.

### Restarting the service, and what survives it

`agentview.service` runs with systemd's default `KillMode=control-group` and
`OOMPolicy=stop`, and no drop-in changes them (the `switchover.conf` drop-in
that set `KillMode=process` during the move to scopes was removed on
2026-11-11). A restart or a stop kills every process in the service's cgroup.
The tmux server and the WezTerm windows that restore and the closed list start
are in scopes of their own. When the drop-in was removed, the cgroup held
`server.py` and nothing else, so a restart or a stop should end the server only
and leave the sessions running. That is an inference from systemd's documented
behaviour and those cgroup contents: no restart has been run since the drop-in
was removed.

Check before you restart. Every tmux server and WezTerm window should be
outside the service, and the service should hold no tmux, wezterm or claude
process:

```
T=$(pgrep -x 'tmux: server'); W=$(pgrep -x wezterm-gui)
[ -n "$T" ] && [ -n "$W" ] || echo "FAIL: no tmux server or no wezterm-gui is running, so there is nothing to confirm"
for p in $T $W; do
  S=$(basename "$(sed 's/^0:://' /proc/$p/cgroup)")
  echo "pid $p in $S"; systemctl --user show "$S" -p Description -p OOMPolicy
done
# expected: no FAIL line, and no pid in agentview.service
CG=$(systemctl --user show agentview.service -p ControlGroup --value)
[ -n "$CG" ] || echo "FAIL: agentview.service has no cgroup (not running?)"
[ -n "$CG" ] && for p in $(cat /sys/fs/cgroup$CG/cgroup.procs); do cat /proc/$p/comm; done | sort | uniq -c | grep -E 'tmux|wezterm|claude'
# expected: no output
```

If the second check prints a process, that process dies with the restart. Do
not restart until you know how it got there.

- `scope.py` starts the tmux server and the WezTerm window that restore and the
  closed list open with `systemd-run --user --scope -p OOMPolicy=continue`;
  those show `agentview: tmux server` or `agentview: wezterm window`.
  Restore reuses a tmux server and a WezTerm window that are already running
  and does not move them. A tmux server or window the service itself started
  before scopes existed would stay in its cgroup until it is shut down and
  started again; the check above catches that.
- A window opened from the desktop's launcher shows the launcher's own unit
  (on Plasma `app-org.wezfurlong.wezterm@….service`, possibly with
  `OOMPolicy=stop`). That is outside the service and passes the check.
- **A merge in flight.** `deskwatch.py` runs on a thread of `server.py`; a ticked
  Merge item on the desk page is merged by a `gh` call of a few seconds (and, while
  GitHub answers UNKNOWN, up to a minute of asking). A restart that lands in that
  window kills the call. The log (`merge-desk.log`) then ends in `pressing` with no
  result, and the next start settles it from GitHub before it presses anything:
  merged there is recorded as merged, still open is recorded as refused and the box
  is unticked. It never presses an unsettled item again. `gh` is the one found in
  `/usr/local/bin:/usr/bin:/bin` when the server starts (the startup line `desk` names
  it), never an entry of the service's PATH, which leads with `~/.local/bin`.
  The log stays bounded: past 2 MiB (`desk.MAX_LOG`) the first reader rotates it. The
  whole old log is kept as `merge-desk.log.<time>` beside it (nothing prunes these: delete
  the old ones by hand when the disk asks), and the new log starts with, per key, the last
  record, the last status record, the last press record and, while the key is on the page
  or its press is open, its last `ready` whole (the press compares what ships with it). A
  poll then reads the carried records (a few hundred bytes for each PR the desk has ever
  seen, 15-25 KB for each item still open) plus what was written since; a log that is
  still big after a rotation is rotated again only when it has doubled
  (`.merge-desk.floor`; a floor file that is not a size below the log's is ignored). The
  first read of a log that was already larger reads it once to rotate it. A rotation that
  cannot be made (no hard links, a full disk) leaves the log as it was, and no archive; a
  failure after the replace (the directory sync, the floor file) is swallowed.  If the
  floor file cannot be written at all and the carried log is still big, every poll rotates
  and keeps an archive.
- **Reload the page once** in every tab that was open before the restart that
  brings the overview as the only view. Such a tab keeps the page it was
  served, and that page reads `blocks`, which the roster no longer has: every
  poll throws, the stamp says "server unreachable" while the server answers,
  the cards freeze and the chime is silent. A tab reloaded before the restart
  draws an older server's roster without trouble but has no chime until the
  restart, because that roster has no `flags`. A tab opened after the restart
  needs nothing.
- Without a user manager (no `systemd-run`, no bus) it starts them as before and
  writes `scope.unavailable` to the event log. `AGENTVIEW_SCOPE=off` turns it off.
  The check for a user manager and the launch are two calls; if the manager goes
  away in the few milliseconds between them, that one launch fails like any
  launch that fails.
- Test changes to the server on a second server: another port, its own
  `XDG_STATE_HOME`, and never `agentview.service`. `scripts/scope-check`
  proves the scope itself: in a transient unit of its own, with no server and no
  port, a fake `wezterm` and a `tmux` forced onto a private socket, it starts
  what restore and the closed list start, restarts the unit, and reports what
  survived. A control run with `AGENTVIEW_SCOPE=off` has to lose them all.

## Speed

Transcripts are big — 58 MB across ten sessions here, one of them 27 MB — and
the busy ones change every few seconds. Reading them whole on every poll cost
**~9 seconds a round**, which is what made clicking feel broken: the click was
fine, the server was busy re-reading megabytes.

So a transcript is read **once, from its tail**, and after that only the bytes
appended since. A partial final line is left for next time; a file that shrank
or whose opening bytes changed is read again from scratch. Cold **14.4s →
0.84s**, warm **0.28s → 0.03s**.

A record ends at `\n` and nowhere else, as JSON Lines says. Python's
`str.splitlines()` also cuts at U+2028, U+2029 and U+0085, which a session
writes raw inside a JSON string, and the two halves of the cut record parse as
nothing: its title, its tool call, its words and its write in the strip were
thrown away. Every reader of a transcript or a rollout now cuts at `\n` only:
the readers of bytes on `b"\n"`, the readers of text with
`providers.base.jsonl_lines`.

A jump asks WezTerm and tmux first and only enumerates Konsole over D-Bus if
neither claimed the session, and validates the pid from the peer files alone
rather than building the whole page. The click is also acknowledged before the
request goes out — raising a terminal takes the focus off the page, and a
browser throttles a page it is not showing, so feedback that waits for the
response is feedback you never see.

## What a session says about itself

The two lines under a name answer two questions: **what is this**, and **where
is it now**. Claude Code writes neither. Its `ai-title` is written once and
rarely revisited — of thirteen title lines on this page one morning, five said
nothing about the work (three empty, one `clear-conversation`, one the name of
a slash command) and a sixth described a Dutch 404 while the session was
deploying something else. The second line was worse: a finished session printed
the *last line* of its last message, which is a sign-off as often as an ask, and
a working session printed **your own last prompt back at you**.

So the session is asked. Two hooks, and neither of them interrupts anything.

**`UserPromptSubmit` starts the turn** (`hooks/turn_line.py`). It forgets what
the previous line was blocked on — the prompt you just typed is the answer to
it — and injects one short paragraph asking for the next line. The session then
writes its line as an ordinary action inside the turn it was already having.
What it forgets is `ask` and `n`. The `did` stays (`lines.kept_did`, a file of
its own beside the line) until the session writes another, because the job does
not change at a prompt; it is what a tile says it is working on.

| Field | What it is |
|---|---|
| `did` | Where the work stands. One sentence, in the language of the conversation. It **replaces** the `ai-title` line, which becomes its fallback. It is kept across prompts, until a newer one is written. |
| `ask` | The one thing it is blocked on, in its own words. |
| `n` | How many things are left for you when its turn ends: a decision, a command to run, a mail to send, a sign-in. Counted even when it has other work, since nothing moves on them once it stops. An offer is not one. |

**The line a tile says it is working on** (`working.py`) is the first of these
that says something new: your own line (the one you click to write), the `did`,
Claude Code's title; and with none of those, greyed, the last prompt, then the
branch, then the folder. A line that only repeats the project's name, the
card's context line or the session's own name is skipped for the next source,
and a tile with nothing left has no line. It is one line, clipped by the page,
with all of it on hover. The roster says which source it was (`lineSource`:
`own`, `did`, `title`, `prompt`, `place`).

**Words when there is one, a count when there are more.** A single blocked
question is short enough to answer from the page. Four of them are a trip to the
terminal, and quoting the first of four misrepresents the size of the job — so
the card says `4 answers needed`. It reads as a pair:

```
Design settled through Q16, nothing written yet.
4 answers needed
```

**`n: 0` is the important half.** A card that wants nothing renders one line and
stays short, so the taller cards are the ones asking. That is the alarm, done
with height rather than colour.

**`Stop` only checks** (`hooks/stop_line.py`). If the session wrote its line,
nothing happens. If it did not, the last thing it said is read for a question
and stored as an **unverified** fallback; if there is not even that, the miss is
recorded, so `python3 log.py -k line` says how often the instruction is actually
followed. Nothing here blocks.

**It used to block, and that is the whole reason for this shape.** A blocking
Stop hook works: Claude Code re-invokes the model, which writes the line. It
costs an extra turn at every stop — and Claude Code renders any Stop-hook block
to the user under the heading **`Stop hook error:`**, in every session on the
machine, with no setting that changes it. The instruction now rides along with
the turn instead, so the line costs no extra turn and nothing looks broken.

**A line belongs to a turn, not to a moment.** Every line carries the id of the
turn it was written in, and the page shows it only while that turn is current.
The first version compared the line's age against the peer file's last status
change, which proves only that it was written *somewhere* inside a working
stretch: a session that went idle, busy and idle again between two polls kept
the line from the stretch before, and `waiting` never cleared at all. An
identity settles what an age could only estimate.

**A read ask fills the words and does not raise the count.** Extraction can see
a question. It cannot tell one that stops the session from one that offers to do
more, and a tab that says `(6)` has to mean six. Every line records who wrote
it; only a session speaking for itself joins `waiting` and `stuck` in the header's
**need you** count and the tab title, which is the same number, and carries
`blocked` in its `flags` row.

**While it works, the line is the call in flight** — *Editing fleet.py*,
*Reading 3 files*, or, for a Bash call, the description the caller already
wrote. Between calls it falls back to the session's own running commentary. An
MCP tool is addressed `mcp__<server>__<tool>`, which is a wire address; the page
says *Gmail users drafts create*.

The lines live in `~/.local/state/agentview/lines/`, beside `marks.json` and
out of `config.json` — that file is yours to hand-edit, this one is written by a
hook. Sessions that are gone are forgotten on the next poll.

## Open a ticket in Claude

A GitHub ticket can carry a link to `http://127.0.0.1:8765/ticket/<owner>/<repo>/<n>`.
Following it shows the ticket, its map and what blocks it, with one button:

- **No conversation yet:** a new Claude starts in a new WezTerm tab, in the
  directory configured for the repo. On a wayfinder map it opens
  `/mattpocock-skills:wayfinder <map> <ticket>`; on the map itself, wayfinder on
  the map; any other ticket is simply handed over. The conversation is started
  with a fixed session id, named `<repo>-<n>`, and remembered in
  `~/.local/state/agentview/tickets.json`.
- **A conversation exists:** the button goes to it if it runs, or resumes it
  in a new tab if it was closed, exactly like a search result.

Only repos under `ticket_repos` in `config.json` are served, each mapped to its
directory. The prompt is built from the ticket number and its map, never from
the URL or the ticket's text. A GET only shows the page; the launch is a POST
under the same local guard as every other action, so a link on another site
cannot start anything.

## Click a card, get the terminal

Clicking a session raises the terminal it is running in. The page never guesses
how — the server resolves the route per session, because they are not alike:

| Host | How it is asked | Matched by |
|---|---|---|
| WezTerm | `wezterm cli activate-pane` | the session's pty against `tty_name` in `wezterm cli list` |
| tmux | `select-window` + `select-pane`, **then** whatever hosts the attached client | the `tmux` field in the peer file, then the client's tty |
| Konsole | `Window.setCurrentSession` over D-Bus | `Session.processId()` against the session's ancestry |

Then `wmctrl` raises the window. A session inside tmux inside WezTerm needs two
of these in the right order — selecting the tmux pane achieves nothing while the
WezTerm tab stays hidden.

A background session (`claude --bg`) belongs to the daemon, not to a terminal,
so exiting its view detaches you without stopping it; the uptime is what gives
that away. It has no window of its own, but one click still reaches it, and the
tile says which way before you click:

| The tile says | When | The click |
|---|---|---|
| `open ↗` | the session is at a terminal, or a `claude attach` already shows it in one | raises that window |
| `attach ↗` | a background session nobody is attached to | opens a new WezTerm tab running `claude attach <job id>` |
| `no terminal` (greyed, the reason on hover) | nothing could be raised: a headless session, an attach in a window no route reaches, or an attach on a name two background sessions share | nothing; the click only marks it read |

On a phone (a touch screen with no hover), a session under Remote Control
opens where it is on the web instead: the click goes to
`https://claude.ai/code/<bridgeSessionId>`, from the session's peer file, and
the Claude app takes the link over when it is installed. Such a session says
`open ↗` on a phone even when the laptop has no terminal for it. One without
Remote Control is reached the laptop's way, as in the table.

The page never opens a second copy of a running session. `claude attach` is
found by its command line, whether it was given the job id, the session id or
part of the name, and a click after the first one, or a second click while the
new tab has not yet become a process, waits instead of opening another (five
seconds when WezTerm was running, thirty when its window had to start first).
A `claude attach` inside a tmux pane is followed through tmux to the window
that shows the pane. What
reaches the command line is the job id from the peer file, and only if it is
eight hex digits; nothing in the request does. It is the same guard as every
other action (a local page, the `X-Fleet` header).

Two things the page cannot see. A name that fits two background sessions
(`claude attach harbor` while "Harbor review" and "Harbor build" both run)
could mean either, so both tiles say `no terminal` instead of guessing; give
`claude attach` the job id and the page knows. And a session renamed with
`/rename` after it was attached by name cannot be told from one that is not
attached: its tile offers `attach ↗` while the old name is the only thing the
viewer's command line holds.

A jump marks the session read only once its terminal was reached. When it
fails, the reason shows on the tile until the next poll and what the session
said stays unread.

**Requires X11.** Window raising uses `wmctrl`; under Wayland a client cannot
raise another client's window, and the in-emulator half would still work while
the window stayed where it was. Also needs whichever of `wezterm`, `tmux` and
`qdbus` you actually use — each route is skipped if its tool is missing.

## Arranging it yourself

The columns hold still. Your pins lead, in your order; then the tracks, the
repositories and the folders; `No project` is always last. Inside a kind they go
by name, so a column never jumps sideways because a session woke up.

The controls are in *The overview*, under **By hand**: the ☆ and ★ pin and
unpin a project, the ‹ › move a pinned card, **Fold into…** puts one project into
another, the ⋯ on a tile moves that one session. Two more facts belong here:

- **Click a project name** to rename it. The name you type is a label — the
  real key underneath does not change, so a rename never orphans its pin.
- **Your own line for a session** is `/api/line`: it replaces Claude's
  generated title *and retitles that terminal tab*, so the page and the tab
  never disagree. The overview has no control for it yet, so nothing in the
  page calls it; the server side is intact and tested.

All of it lands in `config.json`, so it survives restarts and you can edit it
by hand. (`hold`, from the days of the block view, may still be in yours;
nothing reads it.)

**An override on a session dies with the session.** It is keyed by `sessionId`,
which is gone once you close that Claude. A project rename is keyed by the
project and lives forever.

## A boss and its team

A session registered as a boss by the claude-boss plugin coordinates other
sessions and does no implementation work itself. On the overview it **leads its
column** whatever the activity and carries a `boss` tag. The team it dispatches
to is worked out too (below) but not drawn: a tile belongs to the column of its
own project, the boss first and the rest by what wants you, then what is
working, then everything else by when it stopped, newest first (a session that
finished hours ago sinks under one that went quiet a minute ago). The team only
settles the order of two sessions that tie.

Neither fact is a guess:

- **Boss**: the marker claude-boss writes when a boss registers,
  `pm/.boss-sessions/<session id>` under the Claude config dir — a regular
  file of yours, never a symlink or a directory. Every claude-boss hook acts on
  that file alone, so the tag means what the hooks mean. A session that
  typed `/boss` but never registered is not marked; neither is one that only
  reads the skill's files.
- **Team**, from the transcript: the `to` of every `SendMessage` that session
  has made, liveliest correspondent first, minus anyone no longer running and minus other bosses —
  two bosses exchanging a message is not a chain of command.

The message graph alone would not do: workers message **each other** as much as
they message the boss, so the hub of the graph is not the boss. Only the
marker says who is running the team.

## Routines keep to themselves

A systemd timer firing `claude -p` is a session like any other, and there are
six of them here — `nightly-report` every 20 minutes, `gpu-watch`
every 10, and the daily ones. They run from `~`, which is no project, so they
would land in **No project**: the pile that means *assign me*, which is the
one thing a routine never needs.

So they are on no column at all. They stay in `flags`, the list the chime and
the server's marks read, so a routine that stops to ask still rings; it has no
tile, because it asks nothing a person answers from this page. Each is named
for the routine that started it.

Two signals are needed to call one, and both must agree. The peer file says
`entrypoint: sdk-cli` where a terminal says `cli` — that only proves it is
headless. The *name* comes from the script above it in the process tree,
`~/.claude/routines/nightly-report.sh` → `nightly-report`. `claude -p` typed by
hand is headless too, and calling that a routine would be a guess.

**Nothing has to clean them up.** A run lasts three or four minutes — twenty
when a transcription is in flight — and the page lists a session only while
its pid answers, so it goes on its own the moment the run ends.

## Which transcripts are kept

Left alone, Claude Code deletes every transcript 30 days after it was last
written, interactive or not, and a conversation that is gone cannot be
reopened. So the deletion is split in two:

- **Every interactive conversation is kept.** `cleanupPeriodDays` in
  `~/.claude/settings.json` is set to `36500`. There is no value that means
  *never*: `0` fails validation, and the settings reference says to pick a
  large number. A hundred years will do.
- **Headless runs go after 30 days.** `agentview-retention.timer` runs
  `retention.py --delete` every night at 03:30, or at the next boot if the
  laptop was off. It deletes a top-level transcript under
  `~/.claude/projects/` that has not been written for 30 days and whose
  records all say `entrypoint: sdk-cli`, together with its session folder
  (subagent transcripts and spilled tool results). Those are routine runs and
  `claude -p` calls, about three quarters of the transcripts on disk.

Anything else is kept: a transcript with a single `cli` record, one that names
no entrypoint, one with a line that does not parse (it could have been the line
that said `cli`, or one over 64 MB, which is not read; the largest here is
1.5 MB), and one that is not named by a session id. So is a
transcript, session folder or project folder that is a link. `~/.claude/projects`
itself may be one, to another disk say: it is opened once and held, and nothing
below it is followed. Each project is opened once and worked on through that handle,
so a path swapped for a link halfway through leads nowhere.

A headless session resumed by hand just as the job reaches it keeps what the
resume writes. The transcript is renamed first and checked again under its new
name; anything written to it before the rename shows there, and it is put back.
After the rename nothing can write to it: Claude Code appends by path and holds
no file open, so a resume starts a new transcript under the old name, which the
job never touches. The renamed file is read through once more, because a size and
a modification time can be put back by whoever rewrote it and what it says cannot. A session that cannot be deleted is put back as it was and
reported, the rest of the run carries on, and the run exits 1.

Each transcript is handled on its own. Whatever goes wrong with one, an error
of any kind, memory running out, a warning that cannot be written, is reported
and that one is left as it was; it does not stop the others.

A session folder is looked over before anything in it is deleted, because
deleting a folder cannot be undone halfway: every directory in it has to be
readable, writable and searchable, and none may be another filesystem mounted
inside it. A folder that fails the look is kept whole, with its transcript.

Four limits stay, all of them rare:

- That look is not repeated while the folder is deleted: someone who mounts a
  filesystem there in the milliseconds between the two can have it emptied, and
  a process of yours that keeps a transcript open for writing can change it
  after the last check. Both take a process of yours doing it on purpose.
- The look reads permission bits and ACLs, not inode flags. A file marked
  immutable or append-only (`chattr +i`, which only root can set) inside a
  session folder passes it, and the delete stops there with the files before it
  already gone. What is lost is part of a headless session that was due to go
  anyway; the transcript is put back and the next night tries again. None of the
  6,572 entries under `~/.claude/projects` carried such a flag on 2026-09-29.
- An empty directory without write permission is refused although it could be
  removed. The session is kept until someone changes the mode.
- A disk that fails while a session is being deleted, and again while it is
  being put back, leaves it under a `.retention-` name; the warning names it.

What each run deleted is in `journalctl --user -u agentview-retention`.

To set it up, add `"cleanupPeriodDays": 36500` to `~/.claude/settings.json`
first; without it Claude Code keeps deleting interactive transcripts after
30 days. Then, from a checkout at `~/Projects/agentview`, which is where the
units look, as the other units here do:

```bash
python3 retention.py --dry-run     # what the next run would delete; deletes nothing
mkdir -p ~/.config/systemd/user
cp agentview-retention.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now agentview-retention.timer
```

The same setting governs the rest of what Claude Code sweeps after 30 days
(`file-history/`, `plans/`, `paste-cache/`, `session-env/`, `tasks/`, and so
on), so those now stay too. Together they held about 35 MB on 2026-09-29,
against 3.0 GB of transcripts.

## Finding one

Type in the box (or press **`/`**) to filter. It matches a project's name, a
session's name, its title, its last prompt, the branch and the path — from
**three characters** on, because fewer than that matches nearly everything and
only makes the page flicker while you type.

Sessions needing you are counted across *everyone*, not just what survived the
filter: a filter must never hide something that is stuck.

Each session also shows **how long it has been up**. A background worker two
days old reads very differently from a tab opened a minute ago — and it is the
usual explanation for a session that will not go away.

## What the mark in front of a name means

Claude Code writes four statuses — `busy`, `waiting`, `idle`, `shell` — and
`idle` is the whole problem: it means *finished, your turn* and *abandoned on
Tuesday* with the same grey dot. So the page works out one flag per session:

| Mark | What it means | Where it comes from |
|---|---|---|
| **blue ✓ ready** | It finished, and you have not looked since | `idle`, and not seen since it stopped |
| **amber waiting** | Something on screen is asking | status `waiting` — at once if it names what it wants |
| **red stuck Nm** | It thinks it is working and it is not | `busy`, transcript silent, **and nothing running** |
| **grey tool Nm** | A tool call has been going a very long time | an unanswered `tool_use` that is still the newest thing said |
| **green, breathing** | Working | `busy` |

**Ready is keyed to the moment it stopped**, not to the session
(the `seen` field of the session's record in
`~/.local/state/agentview/marks.json`, which also holds the handovers read in the
overview and the pins). A session that works again and stops
again carries a new `statusUpdatedAt`, so it comes back as ready by itself —
nothing has to be cleared and nothing can go stale. Clicking a card marks it
seen, whether or not the jump lands. A ready row prints **the last thing the
session said to you** rather than the last thing you said to it: on a finished
session, the newer of the two is the handover — unless the session wrote its
own line, which is better than either.

**`waiting` does not always mean waiting for *you*.** Claude Code writes a
`waitingFor` string — `input needed`, `sandbox request`, the dialog's own
label — whenever something is really on screen, and the page prints it. A
`/btw` helper sits in `waiting` for a few seconds and names nothing, so an
unnamed wait still serves `"waiting_after_seconds": 20` before it is flagged.

**`shell` is not what it sounds like.** It is `idle` with a background job the
session started still running — Claude Code's own taxonomy calls a background
`local_bash` task a *shell*. The turn is over, so it can be ready; the running
job earns a small `bg` badge and nothing more.

**Motion means working, and only working.** The busy dot breathes slowly and a
soft highlight travels through the name. Waiting and stuck nudge, barely — the
colour is the alarm; anything stronger is a thing you learn to stop seeing. A
still page means nothing is running.

**The page has two sounds, and they are the same bell.**

- **A session that starts waiting rings**: two strokes, high then low, with a
  long decay — the cabin chime when the seatbelt sign comes on, not a
  doorbell.
- **A session that finishes ticks**: one stroke, gone in a third of a second.
  Something arrived, and it is not asking you for anything.

Either sounds **once**, for whoever has just started waiting or finishing:
never for the ones already on screen when you open the page, and never again
while that same session sits there. Five landing in one poll is one sound, not
five, and when a question and a finished turn arrive together you hear the
question. `chime` in the header turns both off (it says *muted* then), and the
setting lives in `config.json` with the pins.

A browser makes no sound at all until you have interacted with the page, so
the first click anywhere arms it. If a chime is due before that has happened,
the button turns red and says **allow sound** — clicking it is both the
gesture the browser wanted and the switch.

**A running tool call is not a stuck session.** The transcript is silent for the
whole of a tool call, so silence alone proves nothing — a session six minutes
into `timeout 580 ...` looks exactly like a hung one from outside. What tells
them apart is a `tool_use` with no `tool_result` answering it yet. Only when
that has been outstanding absurdly long is it worth mentioning, and then it is
news, not an alarm: no tint, no beat, just a grey badge.

The transcript's mtime is the heartbeat here, and it has to be: `updatedAt` in
the peer file **does not move while a session works** — a session busy for ten
minutes looks identical to one hung for ten minutes if you only read that.

**A background session may show its own title as its name.** Claude Code names
a `bg` session a moment after starting it, and until then its name is the
conversation title — which is why a `/btw` helper can appear twice over. The
page prints the title once when the two are identical, and the real name
arrives on the next refresh.

**Idle is never stuck.** A session idle for two days is finished or abandoned;
flashing it forever would only teach you to ignore the flashing.

`"stuck_after_minutes": 5` sets how long silence with nothing running is
allowed; `"long_tool_minutes": 20` sets when a running tool call is worth
mentioning.

## Size

`config.json` carries the page's own scale:

```json
{ "zoom": 1.5 }
```

Set it there rather than zooming in the browser, and keep the browser itself at
100% — the two multiply, and 150% twice over is 225%, which drops the grid to a
single column. The value is substituted server-side, so the page never renders
at the wrong size first and then jumps.

## Shelves — how a project gets its name

The hard part is that a working directory is not a project name.

`~/Projects/clients/harbor` is the **harbor** project, but its git root is
`clients` — which would collapse every client into one project. Its basename
works, until `~/Projects/clients/acme/site` shows up as `site` and collides
with the unrelated site project.

So `config.json` declares which directories are **shelves**: places that hold
projects without being one.

```json
{ "shelves": ["~", "~/Projects", "~/Projects/clients"] }
```

A project is the first directory below the deepest shelf containing the cwd.
Anything deeper becomes a breadcrumb, which is exactly the client/project
distinction: **acme › site**. A session sitting *on* a shelf has no project
and lands in the `No project` column at the far right — ad-hoc work, and it is
not hidden. Routines are on no column at all.

Add a shelf whenever a directory starts holding projects instead of being one.

## When something looks wrong

Nothing on this page is generated, so when it says something strange the
answer is usually in what it read, or in what a click actually ran. Both are
written down:

```bash
python3 log.py            # the last 60 events
python3 log.py -f         # follow
python3 log.py -k error -k slow
python3 log.py -w Vera    # everything mentioning one session
```

`~/.local/state/agentview/events.jsonl`, one JSON object per line, rotated
at 5 MB. It records four things, and each one is there because it is what you
go looking for:

| Kind | Why it is kept |
|---|---|
| `session.seen` / `session.gone` / `status` / `waitingFor` / `needs` | Sampled from the peer files every two seconds by a thread of its own, so the history exists whether or not a browser was open. A routine that ran for four minutes at 03:00 left no trace at all before this. `needs` is the kind of the `needs` text a dialog carries beside `dialog open` (`usage`, `fallback`, `billing`, `ultraplan`, `auto mode`, `other`), when it arrives or goes: a label, never the words, so that openings can be counted per kind. |
| `action` / `retitle` / `jumped` | Every POST, with what it asked for and what actually ran on the terminal. A tab that ends up called something surprising can be traced to the click that did it — which is how two tabs came to be called `RIGA`. |
| `error` / `page.error` | Exceptions, including JavaScript ones, which used to be invisible: the poll stops, the page goes quietly stale, and nothing anywhere says why. Repeats are collapsed — the first one is the news, the next four hundred are noise. |
| `slow` | An operation over its budget, and **no line at all** when it was fast. The 9-second poll that made clicking feel broken would have written a line a round. |

Silence is the normal state of the file.

## Questions

A session can put a question to the person with `boss-ask`, from the
[claude-boss](https://github.com/sweatshop-ai/claude-boss) plugin. Each open
question is a card in a strip above the columns: its options, a box for an
answer in words, and "no answer". The row of the session that asked is
`waiting` while the card is open, so the chime rings. A second question from a
session whose first card is still open does not ring again, and neither does a
card from a row already `waiting` or blocked. The tile itself does not change.

The files are in `<claude config>/pm/questions/<track>/`:

| File | Written by | Holds |
|------|------------|-------|
| `<id>.json` | `boss-ask` | `{"v": 1, "id", "track", "sid", "asker", "asked_at", "text", "multi", "options": [{"label", "description"?, "recommended"?}]}` |
| `<id>.answer.json` | a click on the card | `{"v": 1, "id", "answered_at", "choices": [label], "text", "no_answer"}` |
| `<id>.read` | `boss-ask --wait` | empty: the answer has been read |
| `<id>.withdrawn` | `boss-ask --withdraw` | the question file, renamed: the card goes |

The card also holds what there is to copy: the open
[Pastes](#pastes) of the session that asked, and the commands written in the
question or an option (in quotes or backticks, after `$ `, or on a line that
opens with `! `, which is not copied), each with its own copy button. A
session's own question dialog lists its commands the same way on the tile.

A question is open while it has no answer file. The answer is put in place
whole and once: the first click wins. It is written under an exclusive `flock`
on `<track>/.lock`, which `boss-ask` holds while it withdraws. An option is marked recommended only when
the asker set it. Any session of the machine can write in this folder, so an
answer is a choice, never consent to anything.

## Tests

```bash
python3 -m unittest discover -s tests
```

`tests/ui_smoke.py` is separate: it drives the page with Playwright (the
overview's columns and the by-hand controls, the chime, the filter, search and
the closed list) and is not part of `unittest discover`. Run it by hand against a throwaway server, never
the one on 8765:

```bash
python3 tests/ui_smoke.py http://127.0.0.1:PORT/ /path/to/that/server/config.json SERVER_PID
```

All three arguments are required. Most passes are routed: the page, the roster
and every POST are answered from fixtures by `page.route`, so no jump, reopen,
revive or rename can reach a terminal. One unrouted pass loads the test server's
own roster read-only (no clicks, any non-GET request aborted, no screenshot) and
asserts that columns render. One more starts a server of its own, on invented
sessions with a config in a temp dir, and drives the by-hand controls (pin,
arrows, rename, fold into, move) against it, reading the config back and restarting
the server; the config you give is only read.

It runs in Chromium, then copies a Paste in WebKit and Firefox as well, so all
three browsers must be installed for Playwright (`playwright install`).

The movement tests (`tests/test_movement_*.py`) run on invented transcripts, a
fake `/proc` and fake providers, never on a real session: writes per minute and
the cold-start window, subagents counted once under their parent, background
tasks opened and closed, which shells and CPU count (and which never do), a
process vanishing mid-walk, the sign on each tile and the strip and mix on each
card.

The unit tests cover the things worth covering: route selection for each
terminal (including tmux-inside-WezTerm and a headless session with nowhere to
go), project resolution (including the `acme › site` and on-a-shelf
cases), reading the summary records out of a transcript, telling a routine
from a hand-run `claude -p`, a boss from a session that has merely read the
skill, the provider contract (a minimal session fills every field the page
reads, a provider that raises or stalls is a badge and not a blank page, a
Codex lock with nobody behind it is an orphan), the retention job (an
interactive transcript is never deleted, whatever its age, and neither is one
that also carries a `cli` record, names no entrypoint, has a line that does not
parse, is a link, or is written to while it is judged), and the
log — that a heartbeat alone says nothing, that a repeated
error is written once, and that a fast operation writes no line at all.
The archive's tests run on a made-up transcript holding one of every record
kind: what is kept and what is stripped, that only `cli` transcripts count, a
growing conversation read from its last exchange, a rewritten one read again,
names, ranking, and a query that cannot be a syntax error, through the real
`/api/search` route. The meaning tests run against a stand-in embedder that
speaks the real one's HTTP contract on a throwaway port: which endpoint each
path calls (and that only passage text is sent), a model change rebuilding
every vector, one batch never holding more than 100 texts, and the embedder
being unreachable, silent, not ready, or another model, each of which leaves
the keyword hits and says meaning is off. The reopen tests go through the real
`/api/reopen` route with WezTerm replaced by a recorder: a running conversation
jumps and is never resumed, a closed one opens from a snapshot or from its
transcript alone, a missing directory launches nothing, and two clicks at once,
or a click on a conversation whose claude is still starting, open nothing more.
The summaries' tests hand the run a stand-in for the model
and look at what comes out: which conversations are asked for and when, that a
run is paced, that what the model is shown is bounded and free of machine text,
that a summary survives a rebuild and goes with its transcript, the exact
command that is run (CLI, Haiku, hooks off, thinking off, conversation on
stdin, no API key), and that a summary run is not a card on the page.

**Every test points at the code the page actually calls.** There used to be a
second, full-file scanner that nothing called, and the summary tests ran
against *that* — so they stayed green while the live one carried a badge bug
for the whole of its life. If a test can only be written against a function
the page does not use, the function is the problem.

## Pastes

A session leaves a text for you on its card with `hooks/paste create <session> --title T [--secret] FILE`
(see `paste.py`). A password, token or key (marked `--secret`, or recognised by `credentials.py`) is kept in
your login keyring, never in a file; the card shows dots, and copy puts the real text on the clipboard. This is
the one place agentview needs a third-party module: `dbus-python` (the system package `python3-dbus`), imported
only when a secret is made, read or deleted. Without it, or with the keyring locked, a secret Paste is refused
and nothing is written; plain Pastes are unaffected. `hooks/paste sweep` cleans up after a crash. A secret's keyring item is tied to the store's folder: if the
state directory is moved, its secret Pastes lose their items (the page says it cannot read them), so tick
them done and have the sessions leave them again.
