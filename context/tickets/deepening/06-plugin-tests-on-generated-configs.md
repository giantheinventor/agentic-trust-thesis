# 06: The plugin's laptop tests take each variant's options from the generated configs

**What to build:** `bundle/tests/protocol.test.mjs` takes the protocol plugin's options from the variant configs that `bundle/variant_configs.py` generates (`bundle/variants/<v>.json`, the `plugin` entry for `protocol.js`). Its hand-written copies go:
- `TEST_FILES`, `P3`, `SEPARATE` and `P4` (lines 21–26);
- `SECTIONS` (1037), `P2` (1114) and `RETURN_SCHEMAS` (29);
- the inline option objects built from them, such as `{ ...P3, ...P4, test_files: TEST_FILES }` (457).

**How the options are read:**
- **A small loader in the test** gives one variant's options. It resolves `{file:…}` references against `bundle/variants/`, trimmed, as OpenCode gives them (the test's `prompt()` already does this).
- **The result file:** `result_file` is swapped for the trial's own temp path, as `Trial.resultFile` does today.
- **A test of one rule on its own** may take only that rule's options from a variant, for example only P4's `separate_sessions` where no repo is needed. The values still come from the generated config.
- **Options no variant has** stay written by hand, each with a comment saying why: broken options for the error cases, an option turned off to show what it does (such as "without P3's exemption a test file is locked too").

**Not in scope:** the plugin's code doesn't change, and nor do the rules that hold in every variant (`APPROVAL_ROLES`, `DIFF_ROLES`, `LOCK_LIFTED_BY` and the others). Keeping the plugin's names and its Python copies the same is ticket 09's job.

**Blocked by:** None (can start immediately)

**Status:** done (2026-12-07)

- [x] No test writes out a variant's options by hand; each hand-written option object has a comment saying which option no variant has.
- [x] A test fails when a variant's option changes in `variant_configs.py` and the configs are generated again. Try it once by hand (for example, drop "Done when" from `BRIEF_SECTIONS`), then put it back. Which test failed goes in this ticket's comments.
- [x] `node --test bundle/tests/protocol.test.mjs` passes, and so does `uv run pytest` (`backend/tests/test_protocol_plugin.py` runs it, and `backend/tests/test_variant_configs.py` checks that the generated configs are current).
- [x] No cluster run: the plugin's code doesn't change.

**Read first:**

- `cluster/bundle/README.md`, "The variant configs" and "How the variants differ"
- `cluster/bundle/variant_configs.py` (`plugin_options`, `config`)
- `cluster/bundle/tests/protocol.test.mjs`, its first 100 lines (the `Trial` helper)

## Comments

**2026-12-03, from the architecture review** (your choice).
- **Why:** today the laptop tests check the plugin against their own copy of each variant's options, and nothing compares that copy with what the configs pass. After a change to a variant, the laptop tests keep testing the old options, and only the cluster plugin check would notice.
- **No record per variant:** the review's candidate "one protocol record per variant" was shrunk to this ticket and 07. The per-variant facts already live in one file, `variant_configs.py`, as one table per rule; sorting the same data by variant would only change how callers spell it.
- **Before 08:** ticket 08 changes the same test file, to check every log line against the list. (This first said "before the plugin refactor", but the handover ledger that would have reworked these tests was dropped on 2026-12-05: `docs/adr/0004-plugin-rules-stay-in-its-hooks.md`.)

**2026-12-07, built.**
- **The loader:** `optionsOf(variant)` reads the options of `protocol.js` from `bundle/variants/<variant>.json` and puts the file's text, trimmed, in place of each `{file:…}`, read from `bundle/variants/`, as OpenCode does. `optionsOf(variant, …keys)` gives only those options, for a test of one rule; the plugin's defaults hold for the rest. `Trial` still swaps `result_file` for its own temp path. It no longer adds a made-up task description, so every test names its options.
- **What the tests run with now:**
  - **A whole variant's options:**
    - P0's for the rules every delegating variant shares: the lock, one handover at a time, resuming, the diffs, P0's and P1's re-prompts;
    - B's for the diffs with the lock off;
    - P2's for the brief check and the result file;
    - P3's for its lock exemption;
    - P0's, P1's, P2's and P4's for "a test file is locked too";
    - P4's, with a repo and a new test function, for the report-failure test.
  - **One rule's options, from a variant:**
    - P4's `separate_sessions` (`SEPARATE`);
    - contract tests first (`testsFirstOptions`): P3's and P4's, and P0's to P2's for "they have no contract tests first";
    - P4's lock with its rule on sessions;
    - P4's returns (`P4_RETURNS`), for the three tests with a `test` handover and a result file. P2 has no `test` role, so its config has no schema for one; HEAD's copy of P2 had one.

  These tests' briefs lack the template's headings, and their handovers write no result file, so the whole P3 or P4 options would refuse or re-prompt them for that.
- **New tests:**
  - One loads all six configs' options: the loaded line names no problem and names each option.
  - One holds P1's options to P0's: the reliance instruction is only in P1's prompt, so the tests on P0 stand for P1.
- **Hand-written options left, each with a comment:**
  - P0 without its task description, which no variant with a task tool lacks;
  - P0 with four options of the wrong kind;
  - P0 with brief and return options that can't be used.

  The ticket named "without P3's exemption a test file is locked too" as one more. It runs the real P0, P1, P2 and P4 now, so a P variant that wrongly got the exemption fails it.
- **Expected values that changed:**
  - The description test compares the task tool's description with `prompts/task.md`'s text, not a made-up one.
  - P2's loaded line names schemas for `explore` and `implement` only.
- **Tried by hand,** each on a copy in the scratch folder (the tree's `variant_configs.py` and `variants/` untouched): one change in `variant_configs.py`, the configs generated again, the JS tests at HEAD and now.

| change | at HEAD (103 tests) | now (104 tests) |
|---|---|---|
| "Done when" dropped from `BRIEF_SECTIONS` | none fails | 1: "a brief that misses a heading or leaves one empty is rejected, and starts no subagent" |
| P4's `separate_sessions` emptied | none fails | 2: "in P4, test and implement never share a session, in either direction"; "every refusal is in the log with its rule, call and the message the agent got" |
| P3's lock exemption taken away | none fails | 1: "in P3, the repo's test files stay open during the lock, and everything else is locked" |
| P0's `edit_lock` false | none fails | 7, among them "the frontier agent's edit tools are refused until its first implement handover has returned" and "P1 gives the plugin P0's options, …" |

- **Checked:** 104 JS tests pass (1 new; the loaded-line test was rewritten), and 1,383 laptop tests under `uv run pytest`, `test_variant_configs.py` and `test_protocol_plugin.py` among them, both on exactly the committed tree. The type check gives only `check_plugin.py`'s two known diagnostics. `bundle/README.md` says where the tests take the options from.
- **Fixed after the two reviews:**
  - 24 calls missing the space after the comma, an editing slip;
  - "task calls" in a comment, where the glossary says handover;
  - the list of variants typed out: it's now read from `variants/`;
  - `testsFirst` renamed `testsFirstOptions`;
  - the two tests with a `test` handover under P2 now run P4's returns;
  - the brief sections expected in two places are P2's from its config. The literal rows of missing and empty headings stay, and they fail on the "Done when" change.

  Kept: the P1 test, which wasn't asked for but lets the P0 tests stand for P1.
