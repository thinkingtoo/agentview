# agentview

A local page that shows the person at the keyboard what every coding-agent session on this machine is doing, so they can find the one that needs them.

## Language

**Session**:
One running conversation with a coding agent (Claude Code or Codex) on this machine, interactive or a worker.
_Avoid_: agent, tab, pane

**Project**:
A piece of work as the person thinks of it (a client's website, an internal tool), which may span several folders, worktrees or repositories.
_Avoid_: folder, directory, repo (when the unit of work is meant)

**Boss**:
A session that dispatches work to other sessions and leads them.

**Worker**:
A session that a boss leads.

**Track**:
The line of work a boss leads, with its workers. When a session belongs to a track, the track is its project, whichever repositories the work touches.

**Project identity**:
The key a project is known by, namespaced by what it is (`track:x`, `repo:host/owner/name`, `client:…`, `folder:x`), so a track, a repository, a client folder and a folder that share a name are never one project.
_Avoid_: project name (the name is what the person calls it, and changes)

**Pin**:
A project the person keeps at the front of the overview. Pinned projects lead in the order they were pinned.
_Avoid_: favourite

**Move**:
Putting a session, or a whole track or repository, into a project by hand. Moving a track or a repository holds for the sessions it will have; moving one session lasts as long as that session.

**Fold into**:
Putting everything of one project into another by hand, so that the first is gone. Its pin and its context line go with it; the other project keeps its own name.
_Avoid_: merge (a merge is a pull request's, see Merge)

**Merge**:
A pull request going into its base branch, GitHub's word.

**Merge desk**:
The sheaf page where every finished piece of work that waits only for the person's hand is listed with its button: a Merge, a Deploy or an Install.
The header shows a **Merges** button with the number of items not yet ticked, beside the Pastes button: not one of the three counts, it lights nothing, 0 hides it, a click opens the page. Once a day at most, when the oldest such item has waited more than 24 hours, the page rings as for a session that needs the person and says so under the header; the day is spent only when the ring has sounded.
_Avoid_: merge queue, PR list

**Desk item**:
One entry of the merge desk: what it does, the recommendation of the session that handed it over, the commit it is pinned to, and, for a Deploy, what ships.
_Avoid_: row (a row is a goal's line)

**Desk record**:
The text of the lines AgentView wrote under each desk item, kept beside the desk file (`.merge-desk.own.json`). A line is AgentView's only when the record lists it, so a line the person wrote is never replaced or read as the pin, whatever shape it has. An item with no record is read by the exact shapes, except by the daily tidy: it never takes such an item off the page on the strength of its result lines.
_Avoid_: manifest, marker

**Orphan** (desk):
A comment thread whose passage is gone from its line, kept on a line of its own with `orphan=1`, as sheaf writes one, so the person's words are not lost.

**Found item**:
A desk item the daily scan put there: an open pull request, green, mergeable and over a day old, that no session handed over. It says "found by the scan, no recommendation yet" and carries only what AgentView read itself. On a repo whose base branch deploys it is a Deploy item with its "What ships" lines, as a hand-over is; a PR AgentView could not read that for is not found. Its press is refused unless its repo is in `desk_found_repos` (a repo that may ship outside GitHub): the session that made the PR hands it over.

**Tidy**:
What the daily scan does to the desk after it looks for pull requests: a merged, installed or withdrawn item leaves the page a day after the log says so. An item with a comment thread that is not resolved, and an Install item still behind its pin or off main, stays.

**Deploy**:
A merge on a repository where the merge ships something, shown with what ships before it is pressed. A merge that ships nothing is a **Merge item**.

**What ships**:
The sub-list of a Deploy item: the workflow lines of the base branch that deploy, publish or upload, the commits that go out, and, for a repository run from outside GitHub, the person's own line (`desk ready --ships`). It is read at hand-over and again just before the merge; a difference refuses the press.

**Install**:
Bringing a tool installed on this machine up to the newest green commit of its repository's main (every check finished well) and restarting what runs it; also replacing an install whose commit is no longer on main.

**Context line**:
A short line under a project's name that reminds the person what the project is about.
_Avoid_: description, summary

**Project card**:
The top of a project's column: its name, what it is about (the context line, at most three lines until it is clicked), for a track its status, how many of its boxes are ticked, a link to its goal page and its rows, and its movement.
_Avoid_: header, title bar

**Row**:
One Done when line of a track's goal on its project card, with the state it is in: worked on, waiting, planned or done, and the tickets it names. A row is done only when its box is ticked. In the code the module is `objectives.py` and the page's classes are `ov-obj*`.
_Avoid_: objective (the goal as a whole is the objective), task, item

**Paneless worker**:
A worker with no pane of its own: a background subagent of the boss (an agent inside the boss's session, not a session) or a `claude --bg` session claude-boss listed in `pm/<track>.bg-workers`. It is placed on the ticket its own label names (`Ticket 08`, `<feature>/08`), because a ticket's Claimed by and Status are kept by hand and fall behind. Shown under **Now** on the project card. In the code the module is `live.py` and the page's classes are `lt-*`.
_Avoid_: bg worker (a subagent is not a `--bg` session)

**Ticket board**:
A track's tickets on its project card, folded behind "Tickets · N", in lanes: working (a worker at work on it, pane or paneless), in review, ready, blocked (by a ticket still open, in any feature, or by its own Status) and done. The tickets are those of the folder the goal's `## Tickets` section names, else `.scratch/<track>/issues`, on disk or on the remote's default branch.
_Avoid_: kanban, backlog

**Working-on line**:
A short line under a session's name that says what job the session is on, not what it is doing this minute.
_Avoid_: subject, status line

**Session line**:
What a session writes about itself at the end of each turn: where the work stands, and what is left for the person.

**Paste**:
A titled text a session leaves for the person on its card, to use somewhere else (a mail, a policy, a command). It waits there until the person ticks it done, or the session withdraws it because it saw the thing happen. Copying it never removes it. It outlives its session: when the session finishes it stays on the finished card, and when the session has left the machine it stays on a "Sessions without a card" card (also for a routine, or a provider that did not answer this round). The header also shows how many Pastes wait; that button is not one of the three counts and lights nothing. A **secret Paste** (a password, token or key) is kept in the person's login keyring, never in a file, and the page shows it as dots.
_Avoid_: draft, clipboard item, handout

**Overview**:
The main page: every running project, separated, with its sessions.
_Avoid_: dashboard, roster

**Stuck**:
A session that cannot move on without something changing, of a kind the overview can name.

**Needs you**:
A kind of stuck: the session cannot go on until the person answers, approves, or does something themselves, such as running a command, sending a mail or buying something. A dialog Claude Code raises itself counts when it says what it waits on; a menu the person opened does not.
_Avoid_: waiting, ready, your turn

**Limit**:
A kind of stuck: the usage limit was reached and the session's last word is that error, or a "Session paused" dialog is open on usage credits. It goes on by itself when the limit resets, or when the person tells it to.
_Avoid_: rate limit error, throttled

**Error**:
A kind of stuck: any other API or authentication error is the session's last word (overloaded, auth, server). It ends the way any Failure does.
_Avoid_: crash

**Failure**:
The API error that is a session's last word: a Limit if it is the usage limit, an Error for any other. It ends when the model is asked or says anything again; a slash command run locally, or a `!` shell line, does not end it.

**Hung**:
A kind of stuck: the session is busy and nothing shows it moving, for ten minutes (`hung_after_minutes`) counted from its last sign of life of any kind. Waiting on a subagent, a background job or a command using CPU is moving, not Hung, for the six hours such a wait counts and the ten minutes after; so is a session whose processes could not be read.
_Avoid_: frozen, stalled, the old `stuck` flag

**Header counts**:
The three numbers at the top of the overview: sessions that need you, other stuck (an Error, a Hung or a Limit), and moving. The roster counts them and each session is in at most one, stuck winning over moving. A click on a count lights up its sessions and shrinks the columns with none to their card; a second click clears it.
_Avoid_: alarms, busy

**Banner**:
A band across the top of the page for a condition of the whole machine, such as a full disk, or of a provider's whole account, such as its usage limit until it lifts, rather than of one session. It comes from the roster's `banners` and nowhere else: a session or an error that talks about a full disk is not one.

**Guessed command**:
A command found in the free text of a session's line for the person, quoted or after a `$`, that the person can copy with one click, or run in the session with the **Run button**. It is a guess and is sometimes wrong, and a copy never answers the session. The commands listed from the words of a **Question** or of a session's own question dialog are found the same way but have a copy button only.

**Run button**:
The button beside copy that runs a tile's command in its session, from the laptop or the phone: on a permission prompt it answers "1. Yes", on a guessed command it types `! <command>` into the session. Two taps, and every key only after the session's screen was read and shows what is expected.

**Jump**:
One click that puts the terminal showing a session in front of the person. A session at a terminal has its own pane; a background session has none, so the click opens a new tab attached to it.

**Attached**:
A background session that a `claude attach` already shows in some window. The jump then goes to that window, never to a second copy, because two windows would write one conversation.

**Finished**:
A session that has been idle for hours (`finished_after_minutes`, 120) with nothing left for the person and its handover read in the overview. It stays one click away, because finished sessions are often picked up again.
_Avoid_: dead, forgotten, closed

**Pill**:
A finished session as one line at the foot of its project's column: name and idle time, its working-on line on hover, a click jumps. Counted in nothing. Any sign of life makes it a tile again.
_Avoid_: badge, chip

**Flags**:
The roster's list of every session on the machine, routines and finished sessions included, one row each: `{key, id, name, flag, blocked}`. `flag` is the raw one the transcript gave (`waiting`, `ready`, `tool`, `stuck` or none), except that a row of a provider that cannot say `waiting` (Codex) and carries an open request in `asking` is sent as `waiting`, as is the row of a session with an open **Question**, so the chime rings for it and `blocked` whether the session wrote down what blocks it. The chime and the server's marks read this list; the tiles may say less than it does. It replaced the roster's `blocks`.
_Avoid_: blocks

**Question**:
What a session put to the person with `boss-ask` (the claude-boss plugin), one file each, open while it has no answer. Shown as its own card in a strip above the columns, with options, free text and "no answer", plus what there is to copy: the asker's open Pastes and the commands written in the question; not a project card. The click writes the answer file; an answer is a choice, never consent. A read of its file that gives up keeps the card the last poll drew while the file is still there and unanswered.
_Avoid_: prompt, dialog

**Pin (a session)**:
Holding a finished session open as a full tile until it is unpinned or the session closes. Kept in agentview's own state, not in config. Not the pin on a project card, which puts the project first.

**Handover read**:
The person has seen what the session said when it stopped, as of that stop, in the overview: a jump that reached the terminal, or a click on a tile with none, which reads the stop that tile showed and no later one. Separate from the chime's seen mark, which the old block view also wrote and which a failed jump once wrote too; those old marks do not finish a session.

**Movement**:
Visible evidence that a session is still making progress, including while it waits on CI or tests.
_Avoid_: activity, liveness

**Round**:
One poll of the overview: ask every provider, build the roster, settle what is forgotten, sweep the Pastes. A provider that fails or stalls is reported and the round goes on without it; what belongs to that provider is not forgotten that round, and session lines are forgotten only on a round every provider answered. Each round carries a `seq` taken under the poll lock and the `epoch` of the server instance that numbered it (the count restarts at 1 with each instance, whatever the clock did); within one epoch the page draws no snapshot older than the one it already drew, and a new epoch is always drawn. Module `poll.py`, entry `poll.round`.
_Avoid_: poll cycle, refresh, tick (the chime's)
