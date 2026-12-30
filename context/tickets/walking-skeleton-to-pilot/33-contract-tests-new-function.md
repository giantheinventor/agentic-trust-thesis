# 33: Plugin: the contract tests need a new test function

**What to build:** Narrow ticket 30's rule. In P3 and P4, the plugin refuses an `implement` handover until a test file has at least one new test function against the repo as the plugin found it: an added line `def test…(` (or `async def test…(`), in a new test file or an existing one. Ticket 30 lets any change to a test file through, so a one-character edit meets it. Everything else stays as ticket 30 built it: the test-file pattern, git-ignored test files counted, deleted files, caches and installs not; P4 also needs a returned `test` handover; once met, nothing more is refused; where git can't list the files, the handover is refused with git's error.

The rule and its reason are in `decisions.md`, "Protocol enforcement", "Contract tests first" (your choice, 2026-12-01, ticket 02).

**Blocked by:** None (can start immediately)

**Status:** done (2026-12-02)

- [x] P3: an `implement` handover is refused while the only test-file change is a comment, a changed assertion or an extended import line, and runs once a new `def test…(` line exists, in a new file or an existing one, also when written through the shell.
- [x] P4: the same, and refused as long as no `test` handover has returned.
- [x] The refusal reads: "Refused by the protocol: no new test function has been written in a test file yet, so no implement subagent can start. This call started no subagent." In P4, with the `test` condition still open as well: "…no new test function has been written in a test file yet, and no test subagent has returned yet, so no implement subagent can start…". Where only the `test` condition is open, it names only that one.
- [x] `contract-tests-met` logs the new test functions found, with their files.
- [x] The plugin check (`backend/tests/check-plugin.sh`) has the cases above; the commands are plain one-liners the user starts, with a run-time estimate.

**Read first:**

- `decisions.md`: "Protocol enforcement" ("Contract tests first", "Diffs")
- Ticket 30, and `contractTestsFirst` in `cluster/bundle/plugin/protocol.js`

## Comments

**2026-12-01, from ticket 02.** Why a new function and not a new file: the official hidden test patches of the 101 kept tasks put their tests into an existing test file in 87 cases, and 96 add a new test function. The other 5 only add cases inside existing tests (`tobymao__sqlglot-7457` adds `validate_identity` lines, `conan-io__conan-19735_interface` one case to a list); an agent writing tests like that is refused and has to wrap them in a new function. Changing lines already there stays allowed: 22 patches do, `astronomy-commons__hats-648` for one, which extends an existing import line to the new name. Grading reverts every test file, so such changes can't alter an outcome.

- A renamed test function shows as an added `def test…(` line and meets the rule. That's fine: the rule checks that a contract was written, not that it's good, which is judged after the runs (ticket 31).
- The prompts already say it: `p3.md` "An implement subagent can't start until a new test function has been written", `p4.md` "…until a test subagent has returned and a new test function has been written".

**2026-12-02, built, cluster run pending.** The rule is `contractTestsFirst` in `cluster/bundle/plugin/protocol.js`, with `newTestFunctions` and `contractTests`; options and configs are as ticket 30 left them. `bundle/README.md`, "Contract tests first", says how it counts.
- **The plugin's log:** the refusals and `contract-tests-met` have `new_test_functions` (file → names) next to ticket 30's `changed_test_files`. A refusal where git failed has both as `null`.
- **For you to confirm: one exception to "an added line `def test…(`".** The line doesn't count when it only replaces one with the same name and signature, in the same place. Without it, box 1 fails where the changed line is the `def` line itself: a comment behind it, or a changed assertion in a one-line test (`def test_old(): assert x`). Git also shows an untouched last line of a file as added when a comment is appended after it and it had no line end. A test moved to another place in its file counts, as a renamed one does; so does a new signature on the `def` line.
- **The number this rule rests on was wrong:** 93 of the 101 official patches add such a line, not 96, and 8 don't, not 5. Ticket 02's count read an added blank line before an existing test as a new test (its pattern's `\s*` ran over the line end). The three tasks it missed are `sqlglot-7479`, `sqlglot-7187` and `nicegui-5914`; with the five known ones, an agent that only extends existing tests there is refused and has to write a new function. The plugin's own function gives the same 93 and 8 on all 101 patches. `decisions.md` is corrected, with a note that your choice was made with the other numbers. Of the 93, `twine-1309` only changes an existing test's signature.
- **Cost:** one git call per test file in which a `def test…` line came or went. A first version asked git about every changed test file and took 21 s with 1,000 changed fixtures; git now picks the files first, 0.3 s.
- **Laptop checks:** `bundle/tests/protocol.test.mjs` (each box, word for word; what counts and what doesn't; a file marked `-diff`, a textconv and git settings; odd file names), checked by mutation: each part of the rule taken out or changed fails a test, except the order of the two reasons when git fails and the `test` return is missing too, which the ticket leaves open. The full suite passes (1023). `test_protocol_plugin.py` plays the cluster check's P3 and P4 scenarios through the plugin, shell commands included; against ticket 30's plugin both fail.
- **Cluster check:** the P3 and P4 scenarios have the cases of boxes 1 to 3, and the check compares each refusal's text and the functions in the met line. Command: `cluster/backend/README.md`, "On the cluster, the protocol plugin". It takes 3 to 4 minutes once it starts (about 17 s per variant in jobs 3487374, 3487637 and 3491662; the old "about 15 minutes" there was too high), 45 minutes at most.
- **Not covered:** a test file whose name isn't UTF-8 has its new function missed, and the handover is refused. The check reads lines, so a `def test…(` inside a string counts, and so does a whole test file moved or copied.
- **Review:** two reviews, standards and this ticket. Fixed from them: a comment that wraps a signature met the rule; the exception paired lines anywhere in the file, so a different test of the same name elsewhere was refused; P4's scenario met the rule only through the test subagent's file.
- **For ticket 28:** `analysis-plan.md`, "Contract tests", still says the plugin refuses the handover "without a test file"; it's now "without a new test function".

**2026-12-02, done: the plugin check passes** (job 3492395, cx07; `context/evidence/job-output/plugin-check-3492395.txt`; `ALL OK` on the first try, all six variants). It ran with this ticket's commit: none of ticket 18's later check lines are in it.
- **P3:** `c1` (nothing written), then an `implement` call after each of the comment, the changed assertion and the extended import line in the test file that was there before OpenCode started: all refused as `contract-tests-first`, word for word as the ticket says, with no subagent started. `w1`'s new test file without a function didn't meet the rule either. `t1` ran; the rule met there with `test_ignored` (a new file in a folder git ignores, through `write`) and `test_appended` (the existing file, through the shell).
- **P4:** `c1` and the three after the edits refused for both reasons; `c2`, with a function written through the shell, only because no `test` subagent had returned; `c3`, with that file gone and a test subagent back without a function, only for the function. `t4` ran; met with `test_contract` (the test subagent's new file) and `test_appended` (the existing file, through the shell). Approval rounds unchanged (2).
- Refusals by rule: P3 4 `contract-tests-first`, 2 `edit-lock`; P4 6 `contract-tests-first`, 2 `edit-lock`, 2 `separate-sessions`. Every refusal reached the agent and is in the log. B and P0–P2 as before.
- **Run time:** about 17 s per variant again; the job ended at 00:30, under 4 minutes after it started.
- **The exception holds** (your choice, 2026-12-02): a line that only replaces one with the same name and signature doesn't count. In `decisions.md`, "Contract tests first".
