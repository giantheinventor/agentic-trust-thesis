# 08: The plugin log's lines are listed once, and the tests on both sides are checked against the list

**What to build:** A new file, `cluster/trial_folder/plugin-log.json`, lists every kind of line the protocol plugin writes to its log (`agent/protocol.jsonl`) and the fields each kind carries. The plugin's laptop tests and the Python tests that write log lines of their own are checked against it. The plugin doesn't change.

- **The list:**
  - **Each kind has:** one sentence on what the line means, the fields it always carries, and the fields it carries only sometimes. Every line also has `time` and `event`.
  - **The sentences come from `bundle/README.md`'s paragraph "Its log".** That paragraph keeps the kinds' names and points to the file for what each means and carries.
  - **The kinds today:** 27, 16 written in `protocol.js` and 11 in `returns.js`. In the laptop tests only two carry a field sometimes:
    - `diffs` carries `role` only on a handover's call;
    - `refused` carries the rule's own fields, such as `missing` for a brief or `changed_test_files` for contract tests first.
  - **Not in `bundle/plugin/`:** the bundle build copies that folder whole into every trial, so a file there would change the bundle.
- **The JS side** (`bundle/tests/protocol.test.mjs`):
  - **Every line checked:** each line the plugin writes to a `Trial`'s log must have a listed kind, all of that kind's always-fields, and no field the kind doesn't list.
  - **The list checked:** once all tests have run, every listed kind and every listed field must have been written by some test. So the list can't keep a kind or field the plugin no longer writes.
  - **One new test:** it makes the plugin write `result-file-not-removed` (an old result file it couldn't clear before a handover, `returns.js:252`). That's the only kind no test writes today: counted on 2026-12-05, the tests wrote 1,659 lines of 26 kinds.
- **The Python side:**
  - **One function makes a log line for tests,** next to `MadeFolder` in `trial_folder`. It refuses a kind the list doesn't have and a field the kind doesn't list. It doesn't ask for the always-fields: a test writes only what its reader needs.
  - **Every Python test that writes log lines makes them through it:**
    - `MadeFolder`'s plugin-log writer (ticket 01), which after 03 and 05 also builds regrading's and the plugin check's folders;
    - the measures' `Made.log` (`measures/tests/made.py:172`);
    - `measures/tests/test_measures_command.py` (line 60).
  - **The drift is corrected:** `measures/tests/test_handover_numbers.py:87` writes `result-file-moved` with `place`, but the plugin writes `path`.

**Not in scope:**
- **The plugin:** no code change, so no bundle build and no cluster run.
- **Named constants** for the kinds, and the other names Python copies from the plugin: ticket 09.

**Blocked by:** 03 and 05 (after them every Python builder of trial folders is `MadeFolder`), and 06 (it changes the same JS test file).

**Status:** done (2026-12-07)

- [x] `trial_folder/plugin-log.json` lists the 27 kinds, each with what it means and its fields; `bundle/README.md`'s "Its log" points to it.
- [x] Tried once by hand, then put back, each must make the JS tests fail: a field renamed in `protocol.js`, a kind taken out of the list, and a field added to the list that no test writes. Which tests failed goes in this ticket's comments.
- [x] The old `place` line from `test_handover_numbers.py`, written as it was, is refused by the Python function.
- [x] No Python test makes a plugin log line except through the function: a grep for `"event"` in the tests finds only the function and its own tests.
- [x] `node --test bundle/tests/protocol.test.mjs` and `uv run pytest` pass.
- [x] No cluster run: the plugin's code doesn't change.

**Read first:**

- `cluster/bundle/README.md`, "The protocol plugin" (the paragraph "Its log")
- `cluster/bundle/tests/protocol.test.mjs`, its first 100 lines (the `Trial` helper)
- Ticket 01 (`MadeFolder`) and `cluster/measures/tests/made.py`

## Comments

**2026-12-05, from the architecture review** (your choices).
- **Why:** each of the 27 kinds' names is a plain string typed out separately in the plugin, in each Python reader and in the tests that write lines of their own. One kind is spelled in up to 10 places, and nothing ties them together. One has already drifted (`place` for `path`). That was harmless, because the measure only counts the lines.
- **Why JSON, and why in `trial_folder`:** both sides can read JSON. And the module that reads trial folders is also the one that says what the log in them holds.
- **Why both directions:** a list that only refuses unknown lines would keep kinds the plugin stopped writing.
- **The handover ledger was dropped** (`docs/adr/0004-plugin-rules-stay-in-its-hooks.md`). It would have reworked the plugin and these tests, so this ticket now changes the tests only.

**2026-12-07, done.**
- **The list:** `trial_folder/plugin-log.json` has the 27 kinds, 16 written in `protocol.js` and 11 in `returns.js`.
  - Each kind has a sentence on what the line means (`means`), the fields it always carries and those it carries only sometimes. `every_line` names `time` and `event`, and `about` says what the file is.
  - The sentences come from `bundle/README.md`'s "Its log", which now names the kinds and points to the file.
  - It was taken from the plugin's code and checked against every line the JS tests write: 1,689 lines of 26 kinds at HEAD (the ticket counted 1,659 on 2026-12-05; ticket 06 changed the tests since), 1,712 lines of all 27 now.
- **The JS side** (`bundle/tests/protocol.test.mjs`):
  - **Every line checked:** after each test, once the plugin has taken the repo's starting state or failed to, every line in the logs of the test's trials is held to the list. A line off the list fails that test, with the line and what's wrong with it.
  - **The list checked:** the last test checks that every kind and field the list names was written by some test. The tests run one after the other, in the file's order.
  - **Three new tests,** one more than the ticket asked for (below): an old result file that can't be removed before a handover (`result-file-not-removed`, the ticket's), a diff that can't be saved, and a failed handover and one ended without a return that name the subagent's session.
- **Tried by hand,** each on a copy in the scratch folder (the tree's plugin and list untouched):

| change | at HEAD (104 tests) | now (108 tests) |
|---|---|---|
| `start_commit` renamed `starting_commit` in `protocol.js`'s `diffs-ready` line | none fails | 51: the 50 tests whose plugin takes a repo's starting state, among them "an implement handover's diffs hold the repo's change when it starts and when it returns", and the last test (`diffs-ready: start_commit` never written) |
| `lock-exempt` taken out of the list | (no list) | 1: "in P3, the repo's test files stay open during the lock, and everything else is locked" |
| `role` added to `lock-lifted`'s sometimes-fields | (no list) | 1: the last test, "every kind of line the log's list names, and every field of it, was written by some test" |

  The renamed field goes only to the log, and no JS test read it before. A field the plugin also uses itself, such as `started_ms`, would have changed what `returns.js` does too.
- **The Python side:**
  - **`log_line(event, **fields)`** in `trial_folder/tests/made.py`, next to `MadeFolder`. It refuses a kind the list doesn't have and a field the kind doesn't carry, and asks for no always-field. The list is read once, as `LOG_LIST`; `LOG_LIST_FILE` is its path.
  - **`MadeFolder.log`** makes its lines with it, and `write()` passes each line through it again, since `test_check_plugin.py` changes lines after logging them.
  - **`MadeFolder.logged(event, **fields)`** gives the log's lines of a kind so far, those with the fields given. `test_check_plugin.py` picks its lines with it, no longer by their `"event"` key.
  - **The measures:** `Made.log` makes its lines with the function. `test_measures_command.py` logs its six lines through `MadeFolder`, where it wrote them into the folder by hand.
  - **Drift the function found:**
    - `test_handover_numbers.py`'s `result-file-moved` line had `place`. Now it has `path`, relative to the repo, as the plugin writes it. The old line, written as it was, is refused (`test_plugin_log.py`).
    - `regrade/tests/calls.py` gave its `diffs` lines the handover's `task_id`, which the plugin doesn't write there.
    - `test_trial_folder.py` logged `loaded` with `options`, a field the plugin never wrote.
- **Checks:** 108 JS tests pass (4 new) and 1,398 laptop tests under `uv run pytest` (8 new; `test_protocol_plugin.py` runs the JS tests too), both on exactly the committed tree. The type check gives only `check_plugin.py`'s two known diagnostics. No cluster run: the plugin's code doesn't change.

**Raised for you:**
- **Three more fields carried sometimes than the ticket counted.** In the tests at HEAD only `diffs` (`role`) and `refused` (the rule's own fields) carried one, but the plugin's code writes three more that no test made it write:
  - `diff-failed`'s `which` (`before` or `after`), when a diff couldn't be saved. When the call's id can't name a folder, the line has none.
  - `child_session` on `handover-failed` and `handover-ended-without-return`, once the plugin has heard of the subagent's session. In a real trial it nearly always has: OpenCode names the session as the task tool starts the subagent.

  They are listed, since the list says what the plugin writes, and two of the three new tests make the plugin write them. Left out, the list would be wrong about real trials, and `log_line` would refuse a real failed handover's line.
- **Listed as always carried, though one path leaves them out.** No test can reach that path, and OpenCode doesn't take it:
  - `handover-returned`'s `task_id`, `started_ms` and `session_roles`. A handover's return with no handover running falls back to the call alone (`protocol.js:677`). But OpenCode runs `tool.execute.after` only for a call that `tool.execute.before` let through, and before its caller's next model call, which ends it.
  - `loaded`'s `directory` and `worktree`, which JSON leaves out if OpenCode passed none.
- **The grep** for `"event"` in the Python tests finds the function (`made.py`) and its tests (`test_plugin_log.py`). It also finds two lines that make no log line by hand:
  - `test_check_plugin.py:221`, `via="task_id" if named else "event"`: the value `event` of `subagent-session`'s `via` field, in a line made through the function;
  - `backend/tests/check_plugin.py:146`: the cluster plugin check's reader. It lives in `tests/` but is no test; ticket 09 takes the plugin's names there.

  `test_trial_folder.py`'s test of the line reader writes raw lines into each JSON-lines file, U+2028 included. It no longer gives one an `"event"` key, which it never needed.

**From the two reviews:**
- **Fixed:**
  - "task call" in `handover-started`'s sentence (now a `task` tool call);
  - a 121-column line in the JS tests, and a hand-wrapped `parametrize` without `# fmt: skip`;
  - `LOG_LIST`, which named the file's path in Python and its contents in JS (now `LOG_LIST_FILE` and `LOG_LIST`);
  - `without_line`'s body copied into a test (it takes fields now), and `calls.py`'s `task_id` written three times;
  - the 27 kinds counted by hand in two READMEs;
  - the check's code placed between two constants;
  - two Python tests that held several facts or weren't named as sentences;
  - three unclear phrases, and `result-file-not-removed`'s sentence, which left out the folder the plugin makes there.
- **Kept:**
  - the two extra JS tests, `MadeFolder.logged` and the second pass in `write()`. The ticket didn't name them, but its list and its grep need them;
  - `test_check_plugin.py`'s helpers keep `event` for the kind they pick: `with_line`'s changes may name a field `kind`, which `diffs` lines carry;
  - the JS tests' two `chmod` setups and two "file where the folder should be" setups, each written as the tests around it write it.
