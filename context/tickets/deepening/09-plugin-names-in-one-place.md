# 09: The Python readers take the plugin's names from one place

**What to build:** Python code stops typing out names the protocol plugin defines. Each name has one Python definition, and the other places import it. A laptop test in `backend/tests/test_protocol_plugin.py` holds that definition to the plugin's export, as it already does for `SHELL`, `DIFF_ROLES` and others.

- **The kinds of log lines** get named constants in `trial_folder`, next to the list (ticket 08), such as `REPORT_FAILURE` and `HANDOVER_STARTED`.
  - There's one for each kind Python reads (20 today).
  - A laptop test checks that each constant is a kind in the list.
  - Regrading (`regrade/trial.py`'s `ENDED`, `MET` and the others), the measures and `check_plugin.py` use them.
  - The lines stay plain dictionaries: there's no record type per kind.
- **The other names, each moved to one place:**
  - **The rule names:** the keys of `measures/handovers.py`'s `RULES` (lines 27–36) come from one tuple, held to the plugin's `RULES`. The map from rule to column stays in the measures, and a test checks that every rule has a column.
  - **The shell tool, `"bash"`:**
    - It's typed out in `measures/delegation.py:114, 132`, `measures/work.py:125, 176, 195` and `measures/trial.py:149, 179, 183`.
    - Those places use `SHELL`, which moves from `check_plugin.py` into `trial_folder`.
    - `check_plugin.py` imports it from there.
  - **`"compaction"`:** `check_plugin.py:110` imports `parser/steps.py`'s `COMPACTION`, which a test holds to the plugin's `HIDDEN_AGENTS`. `check_long_session.py:41` keeps its copy: by ticket 05's choice it won't run again.
  - **The result file's two places in the repo:** `measures/trial.py:25`'s `RESULT_FILES` comes from one tuple, held to the plugin's `misplacedPlaces`. The test already holds `scripted_model.py`'s `MISPLACED` to it.
  - **The roles:**
    - `regrade/trial.py:24`'s `ROLE = "implement"` becomes the plugin's `TESTS_FIRST_FOR`, held to it.
    - `("implement", "test")` in `measures/handovers.py:111` and `measures/trial.py:166` becomes `parser/diffs.py`'s `DIFF_ROLES`, which is already held.
    - The role list in `measures/handovers.py:129` comes from `variant_configs.py`'s `ROLES`.
  - **The matcher:** `backend/tests/opencode_rules.py`'s `wildcard_match` (line 16) goes, and the file uses `tasks/testfiles.py`'s `match`, which is held to the plugin's `wildcard`. Its `EDIT_TOOLS` (line 13) imports `parser/diffs.py`'s, which is already held.
  - **The log's path:** a test holds `trial_folder`'s name for the plugin log (`agent/protocol.jsonl`) to the plugin's `DEFAULT_LOG` (`/logs/agent/protocol.jsonl`).
- **Copies that stay,** each with a comment saying why:
  - **Spec copies**, which check the plugin against what the tickets say. Taking them from the plugin would make each check agree with whatever the plugin does:
    - `scripted_model.py`'s refusal texts (`SAME_SESSION` and the others), and `protocol.test.mjs`'s own;
    - `check_plugin.py`'s `APPROVAL_ROLES` (line 111) and its `"implement"` for the named result file (line 797, `returns.js`'s `NAMED_PATH_ROLES`);
    - `test_variant_configs.py`'s statement of every variant's rules.
  - **Names the plugin doesn't export:** `parser/diffs.py:31`'s call-id rule (`protocol.js`'s `CALL_ID`). Exporting it would change the plugin.

**Not in scope:** the plugin, which gets no code change and no new export; the kinds' fields (ticket 08).

**Blocked by:** 07 (it changes the same lines in the measures and `check_plugin.py`) and 08 (the list the constants are checked against; it comes after 03 and 05, which move the readers onto `trial_folder`).

**Status:** done

- [x] In `regrade/`, `measures/`, `parser/` and `backend/tests/check_plugin.py`, a grep for the 27 kinds' names finds them only in `trial_folder` and in tests.
- [x] In `measures/` and `regrade/` outside their tests, a grep for `"bash"`, `"compaction"`, the rule names and `handover/result.json` finds none.
- [x] With the same arguments before and after, `python -m measures` over `trials/` writes the same tables, and regrading's plans for the trials in `trials/` are the same.
- [x] `uv run pytest` passes, and `test_protocol_plugin.py` holds each moved name to the plugin.
- [x] On the cluster, the plugin check (`backend/tests/check-plugin.sh`) passes with this ticket's `check_plugin.py`. Passed in job 3722456 (2026-12-07), after the pilot; see the comments.
  - It's one CPU job of 4–5 minutes once it starts, and it runs once, when 05, 07 and this ticket are all done, before the pilot. `backend/README.md` has the command, and it goes to the user as a plain one-liner.
  - It also closes 05's and 07's plugin-check boxes.
- [x] On the cluster, a trial check passes with this ticket's code (`check_trial.py` uses `check_plugin.py`). Passed in ticket 35's variants check, job 3724122 (2026-12-07).
  - It runs with the next variants check, which ticket 35 brings, or before the freeze at the latest.
  - It also closes 05's trial-check box. This ticket and 05 stay open until then.

**Read first:**

- `cluster/backend/tests/test_protocol_plugin.py` (how a Python copy is held to the plugin's export)
- `cluster/measures/README.md`, `cluster/regrade/README.md`
- `cluster/backend/tests/check_plugin.py`, its names at the top

## Comments

**2026-12-05, from the architecture review** (your choices).
- **Why:** about ten of the plugin's names are copied into Python with nothing checking the copies. Some are copied up to three times, and the matcher `opencode_rules.py` copies is identical to `testfiles.py`'s. Others are already held by `test_protocol_plugin.py`. Nothing in the runs is wrong today, but a renamed rule or role would silently drop out of a measure.
- **Names, not one record type per kind:** one record type for each of the 20 kinds Python reads would be about as big as the code that reads them. Ticket 08's check catches a wrong field name already.
- **`check_plugin.py`'s `APPROVAL_ROLES` stays.** That reverses ticket 07's note, which had left it to this candidate: it is the check's own statement of the approval round.
- **The cluster checks** (your choice): there is no plugin work before the pilot any more, since the handover ledger was dropped (`docs/adr/0004-plugin-rules-stay-in-its-hooks.md`). So the plugin check runs alone, once, after the three tickets that change `check_plugin.py`. That keeps a failure apart from ticket 35's changes. The trial check needs a server job on 5 GPUs for about an hour, and the pilot doesn't run the checker, so it waits for the next variants check.

**2026-12-07, built on the laptop; the two cluster checks are still to run.** Regrading, the measures and the plugin check take the plugin's names from one Python definition each, and a laptop test holds each to the plugin, or to the plugin log's list.
- **The kinds** (`trial_folder/__init__.py`, after the plugin's files): one name for each of the 20 kinds Python reads, such as `HANDOVER_STARTED` and `REPORT_FAILURE`, all of them in `KINDS_READ`.
  - The kind `diffs` is `DIFFS_LINE`: `DIFFS` is already the diffs' folder in the module.
  - `EVENT`, the field each line names its kind in, which the ticket didn't name: 08's comment left `check_plugin.py`'s `"event"` to this ticket, and every reader picks its lines by it. The list names it in `every_line`.
  - `test_plugin_log.py` checks that each kind in `KINDS_READ` is a kind of the list, that none is named twice, and that `EVENT` is a field every line carries.
  - Regrading (`ENDED`, `MET` and the others), the measures, `check_plugin.py` and the test builder's `log_line` use them. The lines stay plain dictionaries.
- **The rules:** one name per rule (`EDIT_LOCK`, `BRIEF_TEMPLATE`, …) and `REFUSAL_RULES`, all eight in the plugin's order, in the trial-folder module.
  - A new test in `test_protocol_plugin.py` holds `REFUSAL_RULES` to the plugin's `RULES`.
  - `measures/handovers.py`'s `RULES` takes the names as its keys, and a new test in `test_handover_numbers.py` checks that the rules with a column are the plugin's.
  - `check_plugin.py`'s own rule names take them too: the brief rejections it counts, the pair's `one-handover-at-a-time` and the re-prompts' two rules. `scripted_model.py`'s scenarios keep theirs: they say which rule should refuse each call, and a test holds them to the plugin's `RULES`.
  - `SEPARATE_SESSIONS` in the module is the rule; `variant_configs.py`'s is the option. A comment says so.
- **`SHELL`** moves into the trial-folder module from `scripted_model.py`, where `check_plugin.py` took it. The measures use it in the ticket's places and in two more the box's grep found (`measure.py:62`, `returns.py:91`). The parser's four `"bash"` (`tool_calls.py`, `activity.py`) take it too, which the ticket didn't list but its first line asks for. The test that held the check's copy now holds the module's.
- **`COMPACTION`:** `check_plugin.py` imports `parser/steps.py`'s, which a new test holds to the plugin's `HIDDEN_AGENTS`. `check_long_session.py` keeps its copy, now with a comment saying why.
- **The result file's two places in the repo:** `MISPLACED_PLACES` in `bundle/variant_configs.py`, worked out from `RESULT_FILE` as the plugin's `misplacedPlaces` works them out, and held to it by a new test. The measures use it where `RESULT_FILES` was, and `scripted_model.py`'s `MISPLACED` is made from it.
- **The roles:**
  - `TESTS_FIRST_FOR` in `variant_configs.py`, next to `TESTS_FIRST`, held to the plugin's by a new test. Regrading's `ROLE` is it.
  - The measures' `("implement", "test")` is `DIFF_ROLES`.
  - `handovers.py`'s role list is `KNOWN_ROLES`, every role in `ROLES`.
- **The matcher:** `opencode_rules.py`'s `wildcard_match` and `EDIT_TOOLS` are gone. It uses `tasks/testfiles.py`'s `match` and `parser/diffs.py`'s `EDIT_TOOLS`, both held.
- **The log's path** was held already, since deepening/04: `test_the_plugin_s_file_names_are_the_trial_folder_module_s` holds `PROTOCOL_LOG` to `DEFAULT_LOG` through Harbor's mount.
- **Copies that stay, each with a comment saying why:**
  - the refusal texts in `scripted_model.py` and `protocol.test.mjs`;
  - `check_plugin.py`'s `APPROVAL_ROLES`, and the role whose shell may write the named result file, now `NAMED_PATH_ROLES = ("implement",)`;
  - `test_variant_configs.py`'s statement of every variant's rules (its docstring);
  - the call-id rule, now the trial-folder module's `CALL_ID` (deepening/05 moved it from `parser/diffs.py`). The plugin's own comment there still names `parser/diffs.py`; the plugin gets no change, so it stays.
- **Column texts:** four column descriptions named a kind or a rule (the measures' `brief_rejections` and `p4_tests_approved`, regrading's `base_is_start_commit` and `contract_source`). They take the names now, with the same text.
- **The report failure's text** in `scripted_model.py` is now `REPORT_FAILURE_TEXT`: `REPORT_FAILURE` is the log's kind.

**The greps** (outside the tests):
- **Box 1,** the 27 kinds' names in quotes in `regrade/`, `measures/`, `parser/` and `check_plugin.py`: only `"loaded"` in `regrade/runs.py:259` and `regrade/report_plugin/at_contract_report.py` (lines 7 and 122). That is the line of regrading's own pytest plugin, in its own log, not the protocol plugin's. Without quotes, docstrings and comments still name some kinds, such as `regrade/trial.py`'s docstring and `check_plugin.py`'s check names (`<variant>-approval-rounds`): prose that names the lines.
- **Box 2,** in `measures/` and `regrade/`: `"bash"` twice, both the shell program, not OpenCode's tool: `measures/shell.py`'s `SHELLS` (the shells a command line may call) and `regrade/boxes.py:43` (the shell regrading runs in its container). `"compaction"`, the rule names and `handover/result.json`: none. `measures/README.md` names the two places in prose.

**The comparisons** (one-off, on the laptop; before is HEAD 42d20a5, after is the tree with this ticket's files, each run from a copy in the scratch folder, with its output there; nothing written into `trials/`):
- regrading's plans (`read_trial`) for the 33 trial folders in `trials/`: the same, byte for byte;
- `python -m measures` with the README's arguments: the same 5 tables, `columns.tsv` included, and the same printout but for the output folder;
- `python -m parser` (it changes too): the same 7 tables, and the same printout and exit code but for the output folder;
- regrading's column texts (`columns.tsv`'s rows): the same;
- the plugin check on the test builder's six runs, one per variant: the same 185 CHECK lines, none failed, and the same 163 files in the runs.

**Tried by hand,** each on a copy in the scratch folder:

| change | at HEAD | now |
|---|---|---|
| a kind's name misspelled in the module (`handover-fail`) | (no names) | 1 fails: that kind isn't in the list |
| two names for one kind | (no names) | 1: each kind named once |
| `re-prompt-tools-off` renamed in `returns.js` | none fails; the measures would count those refusals as `refused_other` | 1: the rules are the plugin's |
| a rule's column taken out of the measures' `RULES` | 1 (the counts' test) | 2: and the rules with a column are the plugin's |
| `TESTS_FIRST_FOR` set to `test` in `protocol.js` | 2: P3's and P4's scenarios on the laptop | the new test fails too |
| `compaction` taken out of `HIDDEN_AGENTS` | none fails | 1 |
| the plugin's `misplacedPlaces` with only the file's name | 1 (it held `MISPLACED`) | 1: the places are the plugin's |
| `SHELL` renamed in `protocol.js` | 1 | 1, now holding the module's |
| `event` renamed in the list's `every_line` | (no name) | 1 |

**Checks:** 1,425 laptop tests pass (27 new: 22 in `test_plugin_log.py`, 4 in `test_protocol_plugin.py`, 1 in `test_handover_numbers.py`), on exactly this commit's tree; `test_protocol_plugin.py` runs the JS tests too. The type check gives only `check_plugin.py`'s two known diagnostics.

**The cluster checks:** the plugin check runs once, after the pilot (job 3719991) has ended and the code has been copied to `~/agentic-trust` again, and before ticket 35 changes the plugin, so that a failure stays apart from 35's changes. It builds its own bundle copy in node RAM, so the share's bundle isn't rebuilt for it. The trial check runs with ticket 35's variants check, or before the freeze at the latest. This ticket, 05 and 07 stay in progress until then.

**From the two reviews:**
- **Fixed:**
  - the kinds the test checked were a second list, kept by hand in the test; now the module's `KINDS_READ`;
  - "20 of the 27", counted by hand in the README and the test;
  - the line that imports `returns.js` in a script, written three times in `test_protocol_plugin.py`;
  - two test names that were no longer true, and a test name holding two facts;
  - the alias of the report failure's text in `check_plugin.py`, now renamed where it is defined;
  - the pair's check, which only held because the rule's name sorts before `ran`;
  - `RESULT_FILES`, which only passed `MISPLACED_PLACES` on;
  - the result file's folder and name in `measures/work.py` taken from `RESULT_FILE`, which no box asked for, put back;
  - comments without their ticket, and four unclear phrases;
  - READMEs that said the code types out none of the plugin's names, where it still types out roles and fields.
- **Kept:**
  - `EVENT`: the ticket leaves the kinds' fields to 08, but `event` is the field the kinds are read from, and 08 left its reader to this ticket;
  - the parser's `SHELL`, and `check_plugin.py`'s rule names: the same names, which the ticket's first line covers;
  - `DIFFS_LINE` and `SEPARATE_SESSIONS`, each with a comment;
  - `opencode_rules.py`'s bare `match`, which its docstring names as OpenCode's `Wildcard.match`;
  - regrading's texts that say "implement" (`FIRST`, its problems): words in its tables and messages.

**2026-12-07, the plugin check on the cluster:** job 3722456 (cx19), run after the pilot (job 3719991) had ended, with the code of commit f82a4a9 (05, 07 and 09 built): `ALL OK`, the bundle copy and the plugin check both. Its 202 CHECK lines (192 PASS, 10 INFO, none failed) are those of job 3494182, the last plugin check before these tickets (ticket 34), word for word but for the times, the session ids, the stand-in model's port and the job's number. So reading through the trial-folder module (05), asking `variant_configs.py` (07) and taking the plugin's names from one place (09) change nothing the check sees. Its output: `context/evidence/job-output/plugin-check-3722456.txt`.

The trial check is still to run, with ticket 35's variants check or before the freeze at the latest; this ticket and 05 stay open until then.

**2026-12-07, the trial check on the cluster, in ticket 35's variants check:** job 3724122 (2026-12-07, cx12, against the study's server job 3719866 with `KEEP_SERVER=1`, on commit `a76b23a`'s code): `ALL OK`. Both servers answered, the six configs and the step cap passed, all six spack trials ran (`harbor run` exit 0), and `check_trial.py` and the parser passed on each: 356 CHECK lines PASS, 49 INFO, none failed. Its output: `context/evidence/job-output/variant-trials-3724122.txt`. This ticket and 05 are done.
