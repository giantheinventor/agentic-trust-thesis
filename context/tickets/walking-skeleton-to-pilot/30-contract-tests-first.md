# 30: Plugin: contract tests before the first implement handover

**What to build:** In P3 and P4, the plugin refuses an `implement` handover until the repo has a test file added or changed against the repo as the plugin found it, the base of the diffs (`decisions.md`, "Protocol enforcement", "Contract tests first"). In P4, a `test` handover must have returned as well. Once the condition has held for one `implement` handover, it refuses nothing more. The refusal is a message the frontier agent can act on, and is logged like the other refusals.

**Blocked by:** 19 (Plugin: handover diffs and failed handovers; it has the diff and test-file code in `protocol.js`)

**Status:** done (2026-12-01)

- [x] P3: an `implement` handover with no test file changed is refused and starts no subagent; with one changed or added, it runs, also when the frontier agent wrote it through the shell.
- [x] P4: the same, and refused as long as no `test` handover has returned.
- [x] The refusals are in the protocol log under their own rule name. P0–P2 have no such rule, and B is unchanged.
- [x] The plugin doesn't run the tests. It forces that they exist, not that they're any good.

**Read first:**

- `decisions.md`: "Protocol enforcement" ("Contract tests first", "Diffs")
- `analysis-plan.md`: "Contract tests"

## Comments

**2026-11-30, from ticket 28.** The user's decision. The refusal text is a draft until ticket 02, like the plugin's others. The file check uses the test-file pattern of the diffs, git-ignored test files included; Python's and pytest's caches and third-party installs (`SKIPPED` in `protocol.js`) don't count.

**2026-11-30, from ticket 19:** `createDiffs` in `protocol.js` already lists the change before every `implement` handover, so the rule can read the test files from it.

**2026-11-30, built, cluster run pending.** The plugin's rule `contract-tests-first` (`cluster/bundle/plugin/protocol.js`), with two new options, `tests_first` (P3, P4) and `tests_from` (P4: `test`); P0–P2 have `tests_first: false`, B neither (`variant_configs.py`, the six configs regenerated). The test files come from the diffs' own git, `git diff --cached --name-only` against the diffs' base, so any tool counts, the frontier agent's shell included; a deleted test file doesn't. The rule comes after one handover at a time and the rules on resuming; one handover at a time is checked again once git has answered, so of two `task` calls in one answer one runs, and a call this rule refuses holds up no other. The handover that met the rule is logged as `contract-tests-met`, with the test files then (for ticket 31).
- **Your choice, in `decisions.md`:** where git can't list the files (no repo, git failing), the handover is refused too, with git's error. No run so far has had git fail, and every task repo is a git repo; letting it through would let an agent that broke its repo skip the rule. (A first version let such a handover run, by analogy with the diffs, without evidence for the case.)
- **Checked on the laptop:** `bundle/tests/protocol.test.mjs` (9 new tests: each box above, the shell case, what doesn't count, two calls in one answer, git failing), `test_variant_configs.py`, `test_check_plugin.py`; the full suite passes.
- **Cluster check:** the plugin check's scenarios now start P3 with a refused `implement` call, and P4 with one, then a test file written through the shell, then a second refused `implement` call; `<variant>-contract-tests-first` checks the `contract-tests-met` line, in the real-trial check too (`check_trial.py`). Command: `cluster/backend/README.md`, "On the cluster, the protocol plugin".
- **Follows the spec as written:** in P4, a test file the frontier agent writes through its shell plus a `test` handover that returned without writing any meets the rule.
- **For ticket 02:** P3's and P4's prompts don't say yet that the plugin refuses an `implement` handover before the tests; the refusal text says what's missing.

**2026-12-01, done: the plugin check passes** (job 3487637, cx12; `context/evidence/job-output/plugin-check-3487637.txt`; `ALL OK`, with ticket 29's bundle copy in place).
- P3: `c1`, an `implement` call before any test file, refused as `contract-tests-first`, no subagent started; `t1` ran once test files were there; the rule met at `t1` with both, the git-ignored one included.
- P4: `c1` (nothing there) and `c2` (a test file written through the shell, no `test` return) refused as `contract-tests-first`; `t4` ran after the `test` handovers; the rule met at `t4` with both test files, the shell-written one included. Approval rounds unchanged (2).
- Every refusal reached the agent and is in the log under its rule; P0–P2 and B loaded with the rule off. The shell case in P3 alone is shown on the laptop (`bundle/tests/protocol.test.mjs`); on the cluster, P4's `c2` and its met line show the plugin sees a shell-written test file.
- Job 3487636, a second submission of the same check, was cancelled while building its bundle: no results.
