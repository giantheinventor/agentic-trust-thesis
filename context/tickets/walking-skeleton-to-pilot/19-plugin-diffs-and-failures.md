# 19: Plugin: handover diffs and failed handovers

**What to build:** The plugin saves the repo's change so far to `/logs` before and after every `implement` and `test` handover, failed handovers included, and before and after the frontier agent's own edits (2026-11-30, see Comments). Failed `task` calls ("Subagent failed") are caught through the plugin's event hook and logged. P4's approval rounds are logged.

**Blocked by:** 17 (Plugin: delegation rules)

**Status:** done (2026-11-30)

- [x] In a P0 trial, `/logs` holds a before and an after diff for each `implement` handover.
- [x] It also holds them for each of the frontier agent's `edit`, `write` and `apply_patch` calls that went through, and for a shell call that changed the repo, but not for one that didn't. In a B trial too.
- [x] A constructed failing handover is logged with its error, and its diffs exist.
- [x] The parser can read the diffs, which ticket 26 needs for the subagent's share of the final code change.

**Read first:**

- `decisions.md`: "Protocol enforcement" (diffs), "Returns" ("Subagent failed" errors), "Measures" (delegation)

## Comments

**2026-11-30, from ticket 25: the diffs' layout, and the frontier agent's edits too.** The user's decision; `decisions.md`, "Protocol enforcement", has it.

- **Where:** one folder per tool call, named by the call's id (`callID` in the hooks and in `opencode.db`): `/logs/agent/diffs/<call id>/before.diff` and `after.diff`. A handover is one call of `task`, so its id is that call's. The parser reads exactly this (`cluster/parser/README.md`, "Saved diffs"; `cluster/parser/diffs.py`) and flags a missing one, so the third box is met once the files are there.
- **Which calls:** every `implement` and `test` handover that starts a session; the frontier agent's `edit`, `write` and `apply_patch` calls that go through; its shell calls that changed the repo (compare before and after, save nothing if they're the same).
- **In all six variants,** B included, so the plugin also loads in B.
- **What each file holds:** the repo's whole change so far against the starting commit (`HEAD` when the plugin loads, before the agent can commit), new files included. An empty file means nothing had changed yet. Plain `git diff` leaves new files out; a temporary index shows them: `GIT_INDEX_FILE=<temp file>`, `git read-tree <start>`, `git add -A`, `git diff --cached <start>`.
- **`tool.execute.after` fires only on success** (`technical-notes.md`, "Plugin hooks"), so a failed handover's after diff needs the event hook, like its error.
- **Cost:** two diffs per call that may change files. Measure it on `spack__spack-52244`, a large repo (its trials have 68 to 125 shell calls of the frontier agent's).

**2026-11-30, from ticket 28: the diffs must also carry the contract tests** (your decision). Contract validity becomes a measure: do P3's and P4's contract tests fail on the original code, and do they all pass with the official fix? They are run on CPU after the trials, from `before.diff` of the first `implement` handover that starts a session, so that file is the only copy of them: grading reverts test files.

- **Git-ignored test files:** the `git add -A` above leaves them out, so a contract test in an ignored path would be lost. Add the ignored files that match the test-file pattern too (`tasks/test-files.tsv`; not `__pycache__` or `.pytest_cache`), in every diff.
- **Nothing else to log:** the first `implement` handover is already in `protocol.jsonl` (`handover-started` with `role` and `callID`), and its `before.diff` exists even if that handover fails.
- **Check:** in a P3 trial, a test file the frontier agent wrote, and one in an ignored folder, are both in `before.diff` of the first `implement` handover.

**2026-11-30, built; waiting for the cluster run.** Checked on the laptop: `uv run pytest` (442 tests), the plugin's tests under Node (`node --test bundle/tests/protocol.test.mjs`, 38) and the type check. The ticket is done once the six variants' check (`backend/tests/check-variants.sh`) passes the new lines in its B and P0 trials (`cluster/backend/README.md`, "On the cluster, the diffs in real trials").

- **Your choices (2026-11-30):**
  - **Test seams:** the plugin's hooks under Node, on small git repos in a temp folder; the variant configs; the check's reading of hand-made trial folders. No cluster run of the scripted check is required; it is extended all the same (below).
  - **The diffs' base: the repo as the plugin found it,** in place of the starting commit alone: the commit plus anything already there that a diff would show, such as git-ignored test files the task image holds. So a diff applies onto the task image as the trial began; against the commit alone, such a file would show as new in every diff and break `git apply` there. The log says when the base isn't the commit's own tree (`diffs-ready`, `base_is_start_commit`). `decisions.md`, "Protocol enforcement", has it.
  - **Hidden AI-agent files: a known gap, written down.** A file the agent writes at the path of a tracked AI-agent file the backend hid (`AGENTS.md`, …) shows in no diff: the backend's skip-worktree marks make git skip it. Grading puts the original back over it anyway.
  - **Third-party installs are left out of the ignored test files,** with the caches: any path through `site-packages`, `dist-packages`, `.tox`, `.nox`, `.venv`, `venv`, `.eggs` or `node_modules`. Deleting such a folder isn't an option: the agent may be using it.
- **This ticket's calls:**
  - **B loads the plugin** with `edit_lock: false` and no description; every config passes the 9 test-file patterns as `test_files`. `b.json` changes, so ticket 14's pending 64k test needs the bundle rebuilt first (its script stops when the share's `b.json` differs from the repo's); its B trial then carries the diffs, with no lock and no change to what the agent sees.
  - **What keeps its diffs:** every `implement` and `test` handover the plugin lets through, failed ones included, and every edit OpenCode completed; a shell call, or an edit that failed, only if the repo changed. That is what the parser expects (`parser/tool_calls.py`, `needs_diffs`).
  - **A failed call's `after.diff`** is taken as OpenCode records the error (`event`), or else at its caller's next model call.
  - **Approval rounds:** each `test` handover that returned before the first `implement` handover gets its verdict from the next `test` (sent back) or `implement` (approved) handover the plugin lets through. A round still awaiting its verdict at the trial's end has no line.
  - **How:** git with an index and an object store of the plugin's own, in a hidden folder in `/tmp`; the index starts as a copy of the repo's, which keeps the backend's marks on the hidden AI-agent files. The agent's own index, commits and `.git` stay as they are. The plugin's load waits until the starting state is taken, so no tool runs before. A diff that can't be saved is logged and never stops a call.
  - **Calls of one answer run at once,** so a diff may hold another call's change; the `diffs` line names the watched calls that ran at the same time (`overlapping`), for ticket 26.
  - `check-variants.sh` now also stops if the share's plugin differs from the repo's.
- **What's built:**
  - `bundle/plugin/protocol.js`: the diffs (`createDiffs`), the watched calls, the approval rounds, options `edit_lock` and `test_files`; `bundle/README.md`, "The protocol plugin", has the details, the new log lines and the cost to watch.
  - `bundle/variant_configs.py` and the six configs.
  - `backend/tests/check_plugin.py`: `<variant>-diffs` (read with the parser's own `saved_diffs` and `needs_diffs`; one starting state; the time saving took), `-failed-handovers`, `-approval-rounds`, `-contract-tests-saved` (ticket 28's check), B's loaded line, and the subagent sessions of failed handovers. `check_trial.py` runs them on every real trial, B included, plus `diffs-read-by-the-parser` (no call or step lacking saved diffs in the parser's tables).
  - The scripted check's scenarios: in P0–P2 an `implement` subagent writes a file and fails (the stand-in answers with an HTTP 400 OpenCode doesn't retry); in P3 a shell call that makes git ignore a folder and a contract test written in it; P4's `test` subagent writes the contract test; B's shell calls with and without a change.
- **The boxes:** 3 is shown on the laptop (a constructed failing handover, Node test: logged with its error, both diffs, the subagent's file in the after diff), and in OpenCode itself if you run the scripted check (`check-plugin.sh`). 4: the checks read the diffs with the parser's own functions, and `diffs-read-by-the-parser` shows it on a real trial. 1, 2 and the cost on `spack__spack-52244` need the cluster run.
- **The review** (standards and spec, two separate reviewers):
  - Fixed: lines over 120 characters; "trial" for "run"; a JS file's stray formatter marker; names (`approvalRound`, `let_through`, the approval roles apart from the diff roles); one `repo_path` for both checks; the stand-in's brief read once; the parser's own fields in place of its flag text; overlapping calls named; a second starting state failing the check; the install folders and the hidden files (your answers); the keep and verdict rules marked as this ticket's calls.
  - Kept: `edit_lock` also deciding whether a missing description is a problem (B has no task tool); the hand-made trials' own copy of the loaded line, as an independent expectation.

**2026-11-30, done: the six variants' check passes (jobs 3486857–3486859).** The logs are in `context/evidence/job-output/` (`build-bundle-3486857.txt`, `variant-servers-3486858.txt`, `variant-trials-3486859.txt`). `ALL OK`: one trial per variant on `spack__spack-52244`, all six with reward 1.0, every plugin loaded once with its variant's options, B's with the lock off.

- **Box 1:** P0's `implement` handover has both diffs, and so has every `implement` and `test` handover in P1–P4 (`<variant>-diffs`).
- **Box 2:** in B, 181 calls were watched and 47 kept both diffs: 25 edits, 3 writes and 19 shell calls that changed the repo; every other shell call changed nothing and kept none. In the P variants, the frontier agent's edits after the return and its shell calls likewise. The parser finds no step that changed files by the shell alone without diffs. What those 19 shell calls changed is in the trial folder's diffs, not in the job's output.
- **Box 3:** shown on the laptop (a constructed failing handover, hooks called as OpenCode calls them). No handover failed in these trials.
- **Box 4:** `diffs-read-by-the-parser` passes in all six: the parser finds every saved diff it needs.
- **Ticket 28's contract tests:** in P3 the frontier agent's contract test (`lib/spack/spack/test/environment/test_group_explicitness.py`) is in the `implement` handover's `before.diff`; in P4 the `test` subagent's 4 test files are. No trial wrote a git-ignored test file; that case is shown on the laptop.
- **P4's approval rounds:** 3, the tests sent back twice and approved the third time, all in one resumed `test` session; the log's rounds are those `opencode.db` shows.
- **The cost on spack:** saving a call's two diffs took at most 195 ms, and the starting state 162–209 ms. Per trial 7.5–24.1 s in all, the most in B: 24.1 s over 181 calls in 26.6 min of agent time, about 1.5%.
- **The run:** the server job took 59 min (20:09–21:08), as estimated (55–65): the servers answered after 3.7 min, the config and step-cap checks took 9 min, and the longest trial (P3) 44.5 min.
