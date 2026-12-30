# Parser

Turns the trials' logs into tables, which every later measure builds on (ticket 26, `measures/README.md`). It reads a trial folder through the trial-folder module (`trial_folder/README.md`, deepening/02), each file once, and opens none itself: every function takes the module's `TrialFolder` and asks it for `opencode.db`, the relay's record, the prompt store, the saved diffs and the facts of `result.json` (task, variant, reward, the agent's times, the error). It gives one row per trial, session, handover, model call, tool call and compaction (`tables.py`). The token accounting (ticket 10, `tokens.py`) holds each trial's tokens from OpenCode's database against the relay's record. Two rules hold everywhere (ticket 25):

- **What a log doesn't say stays empty and is flagged.** A count is never 0 because its log is missing. A sum over several calls of which only some have counts covers those, and the others are flagged.
- **Everything a subagent did belongs to a handover by time**, also when handovers share a session (below, "Handovers").

## Token accounting

`opencode.db` is the measures' source of truth (`decisions.md`, "Measures"). The relay's record is the cross-check. For each trial folder, `tokens.py` reads:

- **`opencode.db`** (in `agent/opencode/xdg-data/opencode/`): the session tree (`parent_id`), each session's agent and model, and the tokens of every model call from its `step-finish` part. The root session is the frontier agent's. Every other session is a subagent's. A compaction call is a step in the session it compacts, so it counts for that session's agent.
- **The relay's record** (`model-link/requests.jsonl`): each chat request's session (OpenCode's session header), the model that answered it, and vLLM's token counts.
- **`result.json`**: the task and the reward.

**The four counts.** Like OpenCode, the parser counts input without the cached part, cached input, output without reasoning, and reasoning (`technical-notes.md`, "Tokens and logs"). Together they are vLLM's prompt plus completion tokens, the context processed. The relay's counts are split the same way: input = prompt − cached, output = completion − reasoning.

**How the two sides are held against each other.** Within each session, every step is paired with a relay request that has the same four counts. A session agrees with the relay when nothing is left unpaired on either side. A trial agrees when:

- both the database and the relay's record are there, and SQLite can read the database (one it can't, such as a file of 0 bytes, is flagged with why);
- the database has at least one session;
- every session agrees;
- no relay request with tokens belongs to a session missing from `opencode.db`.

Anything that disagrees is named in the trial's `flags`, by part id (`prt…`) or request number (`n …`), with its counts. These are flagged too, without making the trial disagree:

- a step OpenCode got no counts for (it stores zeros);
- a relay request that ended before vLLM's last chunk with the counts, such as one cut off by the trial's end;
- a half-written line in the record;
- a row of `opencode.db` whose data is cut off, which is left out (by its id);
- a request answered by another model than its session's;
- more than one root session (all are counted for the frontier agent).

## Handovers

A handover is one `task` tool call of the frontier agent (`GLOSSARY.md`). OpenCode 1.19.5 keeps it as a tool part in the frontier agent's session (`tool/task.ts`): its input holds the brief (`prompt`) and the role asked for (`subagent_type`), its metadata names the session the call started (the child session), and its output is what the frontier agent got back, the subagent's last text inside OpenCode's `<task …><task_result>…</task_result></task>` envelope. In P0 and P1 that text is the return (`decisions.md`, "Returns"). `handovers.py` gives one row per call.

**What belongs to a handover** (`windows.py`): everything its child session did between the call's start and its end, by the time each model call began. So when the frontier agent continues an earlier subagent's session (`task_id`, which the plugin allows, `decisions.md`), each handover has the tokens of its own time, and the rows add up to the session's. A subagent's call outside every handover is in no row, and flagged.

**Waiting** (`handovers.tsv`, and over all handovers in `trials.tsv`):
- `wait_ms` is the call's time, from its start to its end. The frontier agent's request ends within 5 ms of the call's start, and its next one begins 0.1 s after the call's end (checked on the 10 handovers of job 3455405).
- `wait_net_ms` is the same without the time the subagent's requests waited in the model server's queue, as vLLM reports it per request in the relay's record. A subagent makes one request at a time, so the queue times add up to time waited. It stays empty if a single queue time isn't known: a request without vLLM's timings, or a step that isn't in the record.
- In `trials.tsv`, time in which two handovers ran at once counts once, and the net wait is then empty: while one subagent queued, the other may have worked.

**Calls that started no subagent** (`started` is False): the plugin rejected the brief or a second handover, a rule refused the call, the role is unknown, or the stream broke off. They are rows too, but `trials.tsv` counts them apart (`unstarted_handovers`), not by role, and they are no wait. A `task` call by a subagent (every role's rules refuse it) is no handover at all, and flagged.

**Flagged** in `delegation_flags`, without failing the manipulation check:
- a call whose child session isn't in `opencode.db`, a child session no call started, or a role other than the child session's agent;
- two calls sharing one child session (resumed with `task_id`): each row has the tokens of its own time;
- a return outside OpenCode's envelope, kept whole;
- a P-variant trial without a handover.

A failed call keeps its child session and its error; one cut off by the trial's end is `running` and has no end time. A call that started no session (an unknown role, say) has no child.

**Files changed** (`changed_files`, per step and per handover): OpenCode's record of the files each step changed, by any tool, the shell included, per session and in the order written (a `patch` part, `session/processor.ts`). It misses files outside the repo and files git ignores. A frontier step that ran a handover also holds the subagent's changes, and counts after its return. The ticket 11 check uses it for the files the frontier agent changed before its first `implement` return, and for the files each `implement` handover changed.

**The manipulation check** (`decisions.md`, "Measures"): the root session's agent is `frontier`; B has no child session; every child session of a P variant runs on Qwen (`qwen/Qwen/Qwen3.6-35B-A3B-FP8`), in one of the variant's roles (P0–P3: `explore`, `implement`; P4 also `test`), taken from the variant configs' template (`bundle/variant_configs.py`, ticket 16). The variant is the name of the config in the trial job's `OPENCODE_CONFIG`, from `result.json`. Without one, or without a session in `opencode.db`, the check stays open (empty) and is flagged. That the relay's requests of a child session were answered by Qwen too is `tokens.py`'s flag "relay request to another model than the session's".

## The command

`python -m parser FOLDER OUT_DIR` (`__main__.py`) finds every trial folder below `FOLDER` by the trial-folder module's rule (`trial_folder/README.md`, "Finding trial folders"): a `result.json` that names its trial, also one that ended before it left any logs (its row is then all but empty, and flagged). The study's `interrupted/` attempts are left out. It prints each trial's tokens per agent from both sides, its waits, what its logs lack, its manipulation check and its handovers with the start of each brief and return, and each `result.json` it can't read (it may be a trial's), writes the tables to `OUT_DIR`, and exits 1 if any trial disagrees with the relay or doesn't pass the manipulation check, or a `result.json` can't be read. It runs on the cluster too (the ticket 11 check, `backend/README.md`). Until ticket 11 it was `python -m parser.tokens`, with two tables.

On the laptop, the trial folders are copied to `trials/` at the repo root, which git ignores. Only the parser's files come along: `result.json`, `model-link/` and the database. Trials with saved diffs (from ticket 19 on) need `agent/diffs` in the list too, or every diff is flagged as missing. In the **laptop** Terminal, for the B check trials:

```
mkdir -p /path/to/agentic-trust/trials && ssh cluster 'cd /sc/projects/sci-group/swe-bench/agentic-trust/checks && tar -czf - b-trial/*/jobs/b-trial/*/result.json b-trial/*/jobs/b-trial/*/model-link b-trial/*/jobs/b-trial/*/agent/opencode/xdg-data/opencode/opencode.db*' | tar -xzf - -C /path/to/agentic-trust/trials
```

The same for the P0 check trials:

```
mkdir -p /path/to/agentic-trust/trials && ssh cluster 'cd /sc/projects/sci-group/swe-bench/agentic-trust/checks && tar -czf - p0-trial/*/jobs/p0-trial/*/result.json p0-trial/*/jobs/p0-trial/*/model-link p0-trial/*/jobs/p0-trial/*/agent/opencode/xdg-data/opencode/opencode.db*' | tar -xzf - -C /path/to/agentic-trust/trials
```

And for ticket 16's six variant trials:

```
mkdir -p /path/to/agentic-trust/trials && ssh cluster 'cd /sc/projects/sci-group/swe-bench/agentic-trust/checks && tar -czf - variants/3486021/jobs/*/*/result.json variants/3486021/jobs/*/*/model-link variants/3486021/jobs/*/*/agent/opencode/xdg-data/opencode/opencode.db*' | tar -xzf - -C /path/to/agentic-trust/trials
```

Then, also on the laptop, the parser over them, with the tables next to the trials:

```
cd /path/to/agentic-trust/cluster && uv run python -m parser ../trials ../trials/tables
```

### The tables

The command also writes **`columns.tsv`**, which says what every column of every table means. The meanings are kept with the code that fills the columns (the dataclasses named here, `columns.py`), and a test holds `columns.tsv` to the tables' headers. In short:

| Table | One row per | What it holds | In the code |
|---|---|---|---|
| `trials.tsv` | trial | task, reward, the four counts and their total for the frontier agent and for all subagents, agreement with the relay; variant, child sessions, manipulation check; the agent's start and end, handovers by role, failed and unfinished ones, waits, queue times, steps, tool calls and compactions per agent; three columns of flags | `TrialRow`, `Delegation`, `Activity` |
| `sessions.tsv` | session | the session tree (`parent`), agent, role, model, first and last time, the four counts from both sides | `SessionRow` |
| `handovers.tsv` | handover | role, child session, status, its tokens, times and waits, brief and return, tool calls, compactions, files changed, saved diffs, error; which step and tool call made it | `HandoverRow` |
| `steps.tsv` | model call | session, agent, handover, times, the four counts, how it ended, files changed; its relay request with queue and generation time | `StepRow` |
| `tool_calls.tsv` | tool call | step, agent, handover, tool, status, times, file path, command, exit code, whole input and output, an edit's own diff, saved diffs, error | `ToolCallRow` |
| `compactions.tsv` | compaction | session, agent, handover, why, the model call that wrote the summary with its times and tokens, error | `CompactionRow` |

- **Reading them:** texts hold line breaks and tabs. Such a cell is quoted, as Python's `csv` writes and reads it; `read_table` (`__main__.py`) reads a table whole, also cells longer than `csv`'s own limit. Half of a character, which a cut-off output can hold, has no UTF-8 form and is written as its escape (`\ud83d`).
- **Times** are in ms since 1970, as OpenCode stores them. The relay's are converted; both clocks are the node's.
- **An empty cell** is a value the logs don't have, or one that doesn't apply; the column's meaning says which.

### What is flagged

`flags` has what the token accounting finds (above), `delegation_flags` what the handovers and the manipulation check find, and `log_flags` (`activity.py`) what else the logs lack:

- model calls that didn't end, that OpenCode got no counts for, or that it took no snapshot for (so their changed files are unknown);
- subagent steps outside every handover;
- tool calls that didn't end; `read`, `edit`, `write` or `apply_patch` calls without a path; completed shell calls without an exit code;
- `task` calls by a subagent;
- handovers without a start or an end, without a finished model call, or that began while another ran;
- saved diffs that should be there and aren't (below);
- compactions without a summary;
- model calls missing from the relay's record, and relay requests without vLLM's queue time;
- no start or end of the agent in `result.json`, or no reward (with the trial's error).

### Saved diffs

The plugin saves the repo's change before and after a call (ticket 19; `decisions.md`, "Protocol enforcement"). The parser reads them by the call's id in OpenCode (`callID`), which is the handover's id too, since a handover is one tool call:

```
/logs/agent/diffs/<call id>/before.diff      in the trial folder: agent/diffs/<call id>/before.diff
/logs/agent/diffs/<call id>/after.diff
```

- **Each file** holds the repo's whole change so far, against the repo as the plugin found it when OpenCode started: the starting commit, and anything already there besides it that the diffs would show. New files are in, and so are git-ignored test files (but for caches and third-party installs), since the first `implement` handover's `before.diff` is the only copy of the contract tests once grading has reverted the test files (ticket 28). An empty file says that nothing had changed yet; no file, that nothing was saved. `protocol.jsonl`'s `diffs-ready` line names the starting commit and whether anything was there besides it (`bundle/README.md`, "The protocol plugin").
- **Which calls need both:** every `implement` and `test` handover that started a session, failed ones included, and every `edit`, `write` and `apply_patch` of the frontier agent's that went through. A shell call of the frontier agent's has them only if it changed something, and so does an edit that failed. So one is missing if a step changed files, made no edit that went through and no handover, and none of its shell calls has saved diffs.
- **Calls of one answer run at once,** so a diff may hold another call's change too, a subagent's included: `protocol.jsonl`'s `diffs` line names the watched calls that ran at the same time (`overlapping`).
- **In the tables:** `diff_before`, `diff_after` and `diffs_saved` in `handovers.tsv` and `tool_calls.tsv`.

Trials from ticket 19 on have them; earlier trials have none, so each is flagged. For those, `changed_files` says which files changed, and `tool_calls.tsv`'s `diff` holds the change of each `edit`.

## Tests

On hand-made trial folders (`MadeFolder`, `trial_folder/tests/made.py`): a small `opencode.db` with OpenCode 1.19.5's tables, a relay record, `result.json` and saved diffs. `tests/test_tokens.py` for the token accounting, `tests/test_handovers.py` for the handovers and the manipulation check, `tests/test_tables.py` for every table's rows and what is flagged, `tests/test_command.py` for the command, the trial folders it finds and its files. Part of the laptop suite (`cluster/backend/README.md`, "Checks").
