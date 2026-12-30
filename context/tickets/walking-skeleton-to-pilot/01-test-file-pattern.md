# 01: Test-file pattern checked against the official patches

**What to build:** One fixed list of path patterns that defines which files count as test files. Four rules use it: grading undoes the agents' changes to test files; in P3/P4 the `implement` subagent may not edit test files; in P3 the frontier agent may edit test files despite the edit lock; in P4 the `test` subagent may edit only test files. The list is checked offline, on the laptop, against the official patches of the kept tasks. Those patches are never shown to the agents.

**Blocked by:** None (can start immediately)

**Status:** done (2026-11-20)

- [x] The pattern list is written down once in the repo, with a one-line reason for each pattern.
- [x] A laptop check over the pinned dataset reports, for the 101 kept tasks: hidden-test-patch files the pattern misses (must be 0) and official-fix files it catches (must be 0).
- [x] Any exception is listed per task with a decision on how it's handled.
- [x] The same numbers for all 110 tasks are recorded, for the method chapter.
- [x] The final list and the check result are recorded in `decisions.md` ("Agents and tools", test files).

**Read first:**

- `decisions.md`: "Agents and tools" (test files, edit lock), "One trial" step 10
- Kept tasks: `cluster/tasks/task-list.tsv`

## Comments

**2026-11-20, done.** List: `cluster/tasks/test-files.tsv`. Check: `cluster/tasks/check_test_files.py`. Output: `context/evidence/test-files.txt`. Result and exceptions: `decisions.md`, "Agents and tools".

- Kept tasks: 0 misses and 0 catches, apart from one exception: vera's `TESTING.md`, a doc in the test patch, left outside the pattern. All 110: 2 misses (that one, plus a file in reframe's `unittests/` folder; reframe was dropped), 0 catches.
- The patterns use OpenCode's `edit` permission syntax, not gitignore-style globs. OpenCode matches the whole repo-relative path, and `*` also matches `/`. So `**/tests/**` would miss a root `tests/` folder, and each folder rule comes in a root form and a deeper form. Verified against the v1.19.5 source: `edit`, `write` and `apply_patch` all ask for `edit` with `path.relative(worktree, file)`.
- For ticket 15: `test.sh` already resets every hidden-test-patch file before applying the patch (all 110 tasks checked). The grader's pattern revert covers the other test files. It should match with `match()` from `check_test_files.py`, or an exact copy of it.
- For tickets 16 and 17: the TSV's `pattern` column goes into the permission maps unchanged. A plugin-side check must use OpenCode's matching, not a glob library.
