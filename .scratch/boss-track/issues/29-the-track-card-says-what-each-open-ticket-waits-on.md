# 29: The track card says what each open ticket waits on

**Status:** needs-triage

**Why (2026-12-22, Thierry):** On the card of track `tt-dashboard-one-place` he read "0 of 9",
"no goal page", three tickets under Ready, one under Blocked and 21 under Done, and concluded the
card was wrong because he thought the work was finished. The boss then gave him a table in the chat
(ticket, state, what is still open and who holds it) and he asked why that information is not on
the card. Reported by the track's boss (Bashir).

**What the card showed, and what was true**

| On the card | True state | Gap |
|---|---|---|
| "0 of 9" Done when | 5 of the 9 criteria were met | The boss had never ticked a box. The count reads the `- [x]` marks of the goal file and nothing else |
| Ready: 26, 27, 28 | Their `Status:` is `ready-for-human: ... wait for the 1 January run and the client export` | The card shows the label and drops the reason after the colon |
| Blocked: 24 | `blocked: ... waits for a client's bulk export (mail sent to the client)` | Same: no reason, no holder |
| nothing | 10 and 13 are `in-progress`, 18 is `ready-for-human` with a check due the next morning | These three were outside the part of the card he read; nothing said what they wait on |
| "no goal page" | The goal file exists | The reason is only in the tooltip (`g.why`), which a glance does not show |

**What to build (open for triage)**

- Each ticket that is not done shows one line: what it waits on and who holds it (the owner, a
  client, a date, another ticket). The text after the colon of the ticket's `Status:` line already
  holds it on this track; decide whether that is the source or whether a `Waiting on:` line is
  asked of the boss (claude-boss side).
- A Done when count that cannot be trusted says so: when every ticket a criterion names is at
  `done` and its box is unticked, the card marks the criterion as "tickets done, box not ticked"
  instead of counting it as open. The criteria on this track name their tickets
  ("tt-dashboard-one-place/01 to 03 at Status done").
- "no goal page" shows its reason on the card, not only in the tooltip.

**To find out first**

- Why this track had no goal page on 2026-12-22 at about 23:55 (read the `why` the server returned;
  `goal_page.of`). The goal file was 6.8 KB against the 4 KB cap of `boss-goal check`; whether that
  plays a part is not known.

- [ ] An open ticket on the card shows what it waits on and who holds it
- [ ] A criterion whose tickets are all done but whose box is unticked is told apart from an open one
- [ ] The reason for a missing goal page is readable without hovering
