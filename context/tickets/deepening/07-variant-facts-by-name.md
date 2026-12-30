# 07: The measures and the plugin check ask `variant_configs.py`, not variant names

**What to build:** The Python code that compares a variant's name with a fixed name asks a named fact in `bundle/variant_configs.py` instead. `COMPARISONS` there becomes the one list of the primary comparisons.

- **Two new names in `variant_configs.py`:**
  - `TEST_APPROVAL`: the variants with test approval, worked out from `ROLES` (every variant with a `test` role; today P4).
  - `BASELINE_VARIANT = "b"`. It isn't called `BASELINE`, because `regrade/runs.py` already has a `BASELINE` that means something else: the run of the contract tests on the original code.
- **The measures:**
  - `measures/delegation.py:134`: `t.variant == "p3"` becomes `t.variant in FRONTIER_WRITES_TESTS`.
  - `measures/delegation.py:145`: `t.variant != "p4"` becomes `t.variant not in TEST_APPROVAL`.
  - `measures/work.py:245` and `measures/tables.py:142, 146`: `"b"` becomes `BASELINE_VARIANT`.
  - The columns keep their names (`p3_test_file_first`, `p4_tests_approved` and the others), so the tables don't change.
- **The plugin check:** `backend/tests/check_plugin.py:488`, `"test" not in ROLES[v]`, becomes `v not in TEST_APPROVAL`.
- **The comparisons:** a laptop test in `backend/tests/test_variant_configs.py` checks that the printout pasted into `bundle/README.md` ("How the variants differ", the code block) is what `comparison()` prints. Ticket 27's script imports `COMPARISONS` (its comment of 2026-12-03). If that script exists when this ticket is done, its "each P variant against B" uses `BASELINE_VARIANT` too.

**Not in scope:**
- **The plugin** keeps finding approval rounds from the test handovers; it gets no new option.
- **`check_plugin.py`'s copy of `APPROVAL_ROLES` stays:** it is the check's own statement of the approval round, against which the plugin is checked (ticket 09, your choice of 2026-12-05). `parser/diffs.py`'s `DIFF_ROLES` is already held to the plugin by a laptop test.
- **`test_variant_configs.py`'s own statement of every variant's rules stays:** it is the independent check of the template against `decisions.md`.
- **The shell scripts' variant lists** (`check-plugin.sh`, `check-variants.sh`) and the stand-in model's scenario names (`scripted_model.py`, `check_plugin.py`'s `SCENARIO_OF`) stay.

**Blocked by:** None (can start immediately)

**Status:** done (2026-12-07)

- [x] `measures/` compares no variant with a fixed name outside its tests: a grep for `variant == "`, `variant != "` and `!= "b"` finds none.
- [x] `python -m measures` over `trials/`, with the same arguments before and after, writes the same tables.
- [x] The README test fails when the pasted printout and `comparison()` differ (tried once by hand).
- [x] `uv run pytest` passes (`test_variant_configs.py`, `test_check_plugin.py`, the measures' tests).
- [x] On the cluster, the plugin check (`backend/tests/check-plugin.sh`) passes with this ticket's `check_plugin.py`. It doesn't run for this ticket alone, but once, when 05, 07 and 09 are all done, before the pilot (ticket 09 has it; your choice, 2026-12-05). This ticket stays open until then. Passed in job 3722456 (2026-12-07), after the pilot; see the comments.

**Read first:**

- `cluster/bundle/variant_configs.py` (the tables at the top, `comparison`)
- `cluster/measures/README.md`
- `GLOSSARY.md`: "Baseline variant", "Test approval", "Approval round"

## Comments

**2026-12-03, from the architecture review** (your choices).
- **Why:** the measures stated some per-variant rules by the variant that has them today ("p3", "p4", "b"), while `variant_configs.py`, which the plugin's options come from, states the same rules by name. The numbers don't change and the variants are frozen for the study, so this doesn't fix a bug in the runs. The code then names the rule, and the two can't drift apart.
- **Why the plugin gets no test-approval option:** an approval round is the frontier agent's verdict on a test handover's contract tests, so the plugin knows it from the test handovers themselves. An option could only contradict them: on with no test role, no round ever comes; off with a test role, test handovers run with no verdict tracked.
- **Conflicts:** ticket 05 changes `check_plugin.py` too, elsewhere in the file (its `TrialLogs`); ticket 03 changes `measures/load.py`, not the files here.

**2026-12-07, built on the laptop; the plugin check is still to run, with ticket 09's.** The measures and the plugin check ask `variant_configs.py` which variants a rule holds in, and compare no variant with a fixed name.
- **Two new names in `variant_configs.py`:** `TEST_APPROVAL`, worked out from `ROLES` (every variant with a `test` role: P4), and `BASELINE_VARIANT = "b"`, with a comment on why it isn't called `BASELINE`.
- **The measures:**
  - `delegation.py`: P3's two flags ask `FRONTIER_WRITES_TESTS` (its local `p3` is now `frontier_writes_tests`), and `p4_tests_approved` asks `TEST_APPROVAL`;
  - `work.py`'s offloadable share and `tables.py`'s break-even ratio ask `BASELINE_VARIANT` (`tables.py`'s local `b` is now `baseline`).
  - The columns keep their names. `measures/README.md` says which table each rule asks.
- **The plugin check:** `check_approval_rounds` asks `v not in TEST_APPROVAL`. `APPROVAL_ROLES` stays, as the ticket says.
- **Ticket 27's script exists** (`analysis/`, done 2026-12-06). It already took the five comparisons from `COMPARISONS`. Its `B` in `analysis/compare.py` is now `BASELINE_VARIANT`, so "each P variant against B" asks it too. The other analysis modules import `B` from there, so they follow.
- **New laptop tests** in `test_variant_configs.py`:
  - the printout pasted into `bundle/README.md` ("How the variants differ") is what `comparison()` prints, line by line. `bundle/README.md` says the test is there and what to paste after a change;
  - two small ones, against the test file's own statement of who the frontier agent may call (`CALLS`): the baseline variant is the one that hands work to nobody, and test approval is P4's alone.
- **The comparisons** (one-off, on the laptop; before is HEAD b7c7206, after is HEAD with this ticket's files, each run from a clean copy in the scratch folder, output there too, nothing written into `trials/`):
  - `python -m measures` over the 33 trial folders in `trials/`, with the README's arguments: the same 5 tables, byte for byte, and the same printout but for the output folder. The changed rules are all in use there: P3's two flags in 3 trials, `p4_tests_approved` in 3, the offloadable share in 11 B trials, and a break-even ratio for each P variant.
  - The plugin check on the test builder's six runs, one per variant (`test_check_plugin.py`'s `played`): the same 185 CHECK lines, none failed; `p4-approval-rounds` only in P4, as before.
- **Box 3, tried by hand** on a copy: with "1 setting differs" changed to "2 settings differ" in the pasted printout, the README test fails and names the line; with P4 vs P3 dropped from `COMPARISONS`, it fails too (8 lines more printed than pasted). With both put back it passes. At HEAD no test held the printout.
- **The ticket's grep** finds nothing in `measures/`, tests included. Left as they are, outside the ticket's list and no rule of a variant: `check_plugin.py`'s `if "p0" in variants`, which only picks the tool list it prints; the made-up tables' `"test" in ROLES[variant]` (`analysis/made.py`), which gives test handovers to a variant with a `test` role; and the study check's choice of B and P0 for its guard part (`run/tests/check_study.py`).
- **Checks:** 1,390 laptop tests pass (3 new), on exactly this commit's tree. The type check gives only `check_plugin.py`'s two known diagnostics.
- **Fixed after the two reviews:**
  - the `measures/README.md` paragraph, reworded in plainer words;
  - the README test's comment said to paste the printout after its first line, but a blank line follows it;
  - one test that held two facts, split in two;
  - `TEST_APPROVAL`'s comment, which read more into the glossary than it says;
  - the locals `writes_tests` and `b`, renamed `frontier_writes_tests` and `baseline`.

  Kept: `B` in `analysis/compare.py` as a short name for `BASELINE_VARIANT`, which six analysis modules use in many places.

**2026-12-07, the plugin check on the cluster:** job 3722456 (cx19), run after the pilot (job 3719991) had ended, with the code of commit f82a4a9 (05, 07 and 09 built): `ALL OK`, the bundle copy and the plugin check both. Its 202 CHECK lines (192 PASS, 10 INFO, none failed) are those of job 3494182, the last plugin check before these tickets (ticket 34), word for word but for the times, the session ids, the stand-in model's port and the job's number. So reading through the trial-folder module (05), asking `variant_configs.py` (07) and taking the plugin's names from one place (09) change nothing the check sees. Its output: `context/evidence/job-output/plugin-check-3722456.txt`.

07 has no box left open: done.
