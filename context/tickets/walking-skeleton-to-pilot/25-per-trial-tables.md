# 25: Per-trial tables from the logs

**What to build:** The parser turns each trial's logs into one table per trial and one per handover: the session tree, handovers by role, tokens per agent broken down, timestamps and waiting times (also net of server queueing, from the relay), briefs and returns, the saved diffs, tool calls with their file paths and timestamps, and compactions. Every later measure builds on these tables.

**Blocked by:** 11, 12 (First P0 trial: a handover shows up in the parser; Full relay)

**Status:** done (2026-11-30)

- [x] Tables exist for every trial so far, with every column documented.
- [x] Two trials are checked by hand against their logs.
- [x] Missing data is flagged rather than filled in silently.

**Read first:**

- `decisions.md`: "Measures"
- `technical-notes.md`: "Tokens and logs"

## Comments

**2026-11-30, built; box 1 waits for ticket 16's six trials,** which are still only on the cluster. The tables exist for the five trials on the laptop (three B, two P0). Checked on the laptop: `uv run pytest` (389 tests, 36 of them new) and the type check.

- **Your choices (2026-11-30):**
  - **Saved diffs:** this ticket fixes where the plugin puts them, for the handovers and for the frontier agent's own edits. Ticket 19 writes them, in all six variants (`decisions.md`, "Protocol enforcement").
  - **A resumed session's tokens** are split exactly by time, never counted twice.
  - **Tool calls** are in the tables with their whole input and output.
  - **Laptop tests at two seams:** one trial's rows (`read_tables`) and the command.
- **The tables** (`cluster/parser/README.md`, "The tables"): `trials.tsv`, `sessions.tsv`, `handovers.tsv`, and new `steps.tsv` (one row per model call, with its relay request), `tool_calls.tsv` and `compactions.tsv`. **`columns.tsv`** says what every column means. The meanings live in the code that fills the columns, and a test holds the file to the tables' headers.
- **Box 2, the hand check:** the P0 trial with 10 handovers (job 3455405) and a B trial (job 3440823), read from the raw logs with `sqlite3` and `jq` only, without any parser code (`context/evidence/trial-tables/hand-check.sh`).
  - Every total is the same: steps and tokens per session, tool calls with their times, sessions' times, queue times per session, each handover's times, brief length, steps and tokens, changed files, the agent's start and end. I ran it on the other three trials too, with the same result.
  - Read line by line next to the logs: the P0 trial's handover 4 (its 9 steps, 9 relay requests, 8 tool calls, brief, return and changed file), and the B trial's steps 1, 61 and 140 with their requests, both its failed calls, and its first two shell calls with a non-zero exit code. All the same.
- **Box 3, missing data:** a value the logs don't have stays empty and is flagged, never 0. Besides the tests, I damaged copies of the real P0 trial: no relay record, no database, the record cut off halfway, the trial ended in the middle of a handover, no agent times and no reward. That found two faults, both fixed with a test: the command crashed without a relay record, and after the cut the handovers had a "net" wait as if nothing had queued.
- **What the five trials show (for information):**
  - Queueing doesn't matter yet: at most 33 ms per request, 1.2 ms over all 10 handovers. These trials had the servers to themselves, though.
  - The waits are 7 to 44 s each, 206 s of 1,047 s in all.
  - 26 of the frontier agents' steps changed files through the shell alone, 17 of them in the first P0 trial.
  - No compaction in any trial.
  - Everything flagged is about saved diffs, plus "p0 trial without a handover" for job 3454152.
- **For ticket 19 and 26:** the diffs' layout, and what the tables give and don't, are in their comments. New in `technical-notes.md`, "Tokens and logs": the diffs OpenCode stores by itself, what a compaction and a cut-off step look like, and that plain `git diff` shows no new file.
- **The review** (standards and spec, two separate reviewers; the spec reviewer tried about 18 constructed trials):
  - Fixed, each with a test: shell changes without saved diffs weren't flagged; a rejected call counted as a handover that ran, and emptied the net wait; an ungraded trial, a failed snapshot and a subagent without a finished call weren't flagged; a missing subagent session still gave 0 tool calls; line ends in a saved diff were changed; `apply_patch` had no path; a trial that left no logs was left out of the tables.
  - Fixed without one: each trial's logs are now read once; repeated code for the counts, the root sessions and the pairing with the relay; a few names and doc lines.
  - Kept: the long dataclasses (one field per column), and `test_tokens.py`, ticket 10's tests at their own seam.
  - Not in the glossary yet, though they are columns now: step, compaction, saved diff, net wait.
- Next: copy the six trials to the laptop (`cluster/parser/README.md`, "The command"), then the parser and the hand check over them. P4's trial has the resumed session.

**2026-11-30, done: the tables exist for all 11 trials so far,** ticket 16's six (job 3486021) copied to the laptop. Every trial agrees with the relay and passes the manipulation check. The run and the tables are in `context/evidence/trial-tables/`, without `tool_calls.tsv`, which holds every input and output and is rebuilt from `trials/` with the command.

- **Together:** 22 handovers, 1,916 model calls, 2,042 tool calls, no compaction.
- **The hand check** gives the same totals on all six new trials too.
- **P4's resumed session** is split as it should be: its three `test` handovers have 59, 20 and 11 model calls and 2,910,714, 2,434,720 and 1,676,230 tokens, together the session's 7,021,664. That isn't only the time rule agreeing with itself: every assistant message names the user message it answers (`parentID`), and counting by brief gives the same numbers for all 12 handovers of the six trials.
- **One new flag, rightly:** P2's frontier agent ran a test command into the shell's 2-minute limit (call 130), so it has no exit code.
- **For information, for tickets 24 and 26:**
  - With six trials at once, queueing is still small: at most 0.8 s for one request, 2.5 to 6.2 s per trial for the frontier agent's requests, and under 3 ms for the subagents' in any trial.
  - The waits are 13 to 522 s each. P0's one handover took 522 s, longer than the 5 minutes of the cache-lifetime measure.
  - After their first `implement` handover, the frontier agents still changed files through the shell alone, in 1 to 9 steps per P trial; before it, in none. In these trials the edit rule refuses their own edit tools.
