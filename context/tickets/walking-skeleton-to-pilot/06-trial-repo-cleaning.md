# 06: The trial repo hides the fix and the AI-agent files

**What to build:** Git in the task repo can't recover the fix: nothing points past the starting commit (other branches, tags, the reflog), and no object nothing points to is left. The images turned out to be like that already, so this is checked once on the images rather than cleaned in every trial (comment of 2026-11-22). Before the agent starts, the AI-agent files (`AGENTS.md`, `CLAUDE.md`, `CONTEXT.md`, `opencode.json(c)`, `.opencode/`, `.claude/`, `.agents/`, including copies in subfolders) are moved out of the container into the trial folder and marked `skip-worktree`, so `git status` stays clean. Before grading they're put back and the marks removed.

**Blocked by:** 04 (Harbor's oracle agent passes tasks through the Enroot backend)

**Status:** done (2026-11-23)

- [x] In every kept task's image, no branch, tag, reflog entry or unreachable object leads to a commit past the starting one.
- [x] Every AI-agent file is in the trial folder, and `git status` in the container is clean.
- [x] Before grading, the files are back and the `skip-worktree` marks are gone.
- [x] The oracle agent still passes the tasks from ticket 4.
- [x] The number of kept tasks that have AI-agent files is recorded.

**Read first:**

- `decisions.md`: "One trial" steps 2 and 9
- `technical-notes.md`: "Instruction files", "Project config and plugins"

## Comments

**2026-11-21, built (waiting for the cluster job).** `cluster/backend/trial_repo.py` cleans the history and hides and puts back the AI-agent files. The Enroot backend calls it at the end of `start`. `cluster/backend/verifier.py` puts the files back before grading (`harbor run --verifier backend.verifier:TrialVerifier`). How it works: `cluster/backend/README.md`, "The trial repo".

- **Why a verifier:** Harbor's trial events (`AGENT_END`, `VERIFICATION_START`) give their callbacks no access to the container. A verifier gets the trial's container and runs right before grading, so ticket 15's test-file revert can go there too.
- **Tests agreed for this ticket:**
  - on the laptop, through a stand-in container that runs commands there:
    - history cleaning, 14 tests: other branch, tag, annotated tag, stash, reflog, dangling commit, `ORIG_HEAD`, `FETCH_HEAD`, kept pack, detached HEAD; files and index untouched; tags and branches at or behind the start kept, so `git describe` still works; the count of removed commits; a commit cleaning can't remove stops the trial;
    - hiding and putting back, 8 tests;
  - on the cluster, `backend/tests/check-trial-repo.sh`: every kept task's container, checked with git's own tools, then an oracle job with the verifier. A laptop dry run of its check script, with a stand-in backend, passes as built and fails when cleaning or hiding is left out.
- **The oracle can't apply one kept task's fix:** `containers__ramalama-2487`'s official fix edits `CLAUDE.md`. It's the only kept task whose fix or test patch touches an AI-agent file (checked on the pinned dataset). With `CLAUDE.md` hidden, the oracle's `git apply` fails, so the oracle job leaves this task out. For the study's agents nothing changes: the hidden tests don't read `CLAUDE.md`, and at grading the original goes back over whatever the agent wrote there.
- **Decided while building** (several after the review):
  - refs at or behind the starting commit stay; only those pointing past it go, as the spec says. Deleting every other tag would break `git describe`, which version tools such as versioneer call at import;
  - at grading, the original AI-agent files replace whatever is at their paths, and the trial log warns, naming the paths, when the agent had written there or brought a file back from git. The skip-worktree mark doesn't stop that: `git show HEAD:CLAUDE.md > CLAUDE.md` works, and so does checking out another commit and back;
  - if grading starts with the files still hidden (`harbor run` without `--verifier`), the backend stops the trial with an error;
  - an AI-agent file that can't be copied out of the container (a link to an absolute path) stops the trial as an infrastructure failure instead of being lost;
  - so does a commit beyond the starting one that cleaning can't remove (for example one borrowed from another repo's object store).
- **Left for ticket 15:** step 8, killing every process in the container when the agent stops. Until then, the files are put back while processes the agent left running could still change them.
- **To record once the job has run:** the number of kept tasks with AI-agent files, how many images held commits beyond the starting one, and how long cleaning takes.

**2026-11-22, cluster job 3437568: 87 of 101 tasks pass, the oracle job passes** (`context/evidence/trial-repo-3437568.txt`).

- The oracle job: 4 of 4 trials reward 1 with the verifier, including the two kept tasks with AI-agent files whose tests run fastest. In `huggingface__huggingface_hub-4056` 8 files went back (`.opencode/` holds 6), in `macbre__sql-metadata-625_interface` 2. Nothing left in RAM, no process left.
- On all 101 containers: no ref past the start, an empty reflog, nothing unreachable, and the AI-agent files in the trial folder, none left in the repo and none in `git status`. Putting them back gave the same files, no marks, and the same `git status`.
- **The 14 failures are a gap in the check, not in the cleaning.** The check took the starting commit from `test.sh`'s `git checkout <commit> <files>`. That line resets the test files the hidden tests change, so a task whose test patch only adds a file has none. That's so for exactly these 14 (checked on the pinned dataset). The check now compares HEAD with the dataset's `base_commit` (`cluster/tasks/starting-commits.tsv`, all 110 tasks). A laptop dry run passes with a `test.sh` that names no commit and fails when the starting commit is wrong. Re-run needed.
- **Simplified after this job.** I removed the parts of the check written for cases the images turned out not to have:
  - the check against `test.sh`'s commit;
  - picking the oracle job's tasks during the job, with its fallback for "no task has AI-agent files": the two tasks are now named;
  - comparing `git status` before and after, written in case an image's repo was dirty at start. `git status` must now be clean while the files are hidden, as the ticket says. After they're back, it may list only the untracked AI-agent files;
  - the 300 s limit on start time.

  The dry run still fails when cleaning or hiding is left out, when the starting commit is wrong, and when the repo has a stray file.
- **Recorded:**
  - **40 of 101** kept tasks have AI-agent files; 8 of them have some in subfolders (the most: 7 in `dagster`, 6 in `sqlfluff` and `qwenpaw`).
  - **0 of 101** images held a commit beyond the starting one, a ref past it or a reflog entry. The cleaning guards against what the images could hold, and found nothing to remove.
  - **0 of 101** images had a non-empty `git status` at start.
  - Start, including the cleaning, with 4 containers at once: median 11.2 s, 8.5–32.3 s; the three keras tasks are the slowest (27.5–32.3 s). Ticket 04 measured 7.5–8.9 s without the cleaning for its 2 tasks (now 10.5 and 8.9 s), so the cleaning costs a few seconds.

**2026-11-22, the history cleaning dropped.** Job 3437568 found no commit past the start in any of the 101 images. The one thing it didn't measure: file versions that nothing points to, which the cleaning's `git gc --prune=now` would have deleted unseen. That's where a staged-then-undone fix would sit. So the backend no longer cleans; instead the check tests the images as they come:
- HEAD is the starting commit;
- git stores no other commit but its ancestors;
- `git fsck` finds no object nothing points to (a reflog entry doesn't count as pointing).

Then no branch, tag, stash or reflog entry can lead past the start. The images are imported by content hash, so one check covers every trial.
- Removed: the cleaning (`clean_history` and its scripts in `trial_repo.py`), its 14 laptop tests, and the removed-commits count in the trial log, which now reads `AI-agent files in /testbed: …`. The cleaning decisions above (refs at or behind the start kept, a commit that can't be removed stops the trial) no longer apply.
- `decisions.md`, "One trial", step 2 now says the history is checked once on the images, not cleaned.
- The laptop dry run of the check fails, as it should, for a later commit with a tag, a stored file version nothing points to, a stash, a wrong starting commit, a stray file, and the AI-agent files not hidden. It passes for repos with just their starting history.
- If the re-run finds an image that fails, the cleaning comes back for it.

**2026-11-23, cluster job 3440323: all 101 tasks pass, the oracle job passes; done** (`context/evidence/trial-repo-3440323.txt`). It ran on the backend with the model link (ticket 07).

- **History, on all 101 images:**
  - HEAD is the dataset's starting commit;
  - git stores no commit other than it and its ancestors;
  - `git fsck` finds no object that nothing points to.

  So the cleaning isn't needed, and it doesn't come back.
- **AI-agent files, on all 101 containers:** they're in the trial folder, none are left in the repo, and `git status` is clean. With the files still hidden, the guard stops grading. After putting them back, the files are the same, there are no marks, and `git status` lists only untracked AI-agent files.
- **The oracle job:** 4 of 4 trials get reward 1 with the verifier, including ticket 04's two tasks (`delgan__loguru-1451`, `marshmallow-code__marshmallow-2925_interface`). 8 files went back in `huggingface__huggingface_hub-4056`, 2 in `macbre__sql-metadata-625_interface`. Nothing is left in RAM, and no process is left.
- **Recorded:**
  - **40 of 101** kept tasks have AI-agent files, the same as job 3437568.
  - **Start time,** with 4 containers at once: median 12.2 s, range 9.7–35.7 s. The three keras tasks are again the slowest (28.1–35.7 s). This now includes starting the model link and no longer includes the cleaning.

**2026-11-30, from ticket 20: the oracle agent does pass `containers__ramalama-2487`** (job 3486686, reward 1). The comment of 2026-11-21 was deduced, not run. Its first half holds: with `CLAUDE.md` hidden, `git apply` fails ("CLAUDE.md: No such file or directory"). But `solve.sh` is `git apply … || patch --fuzz=5 …`, and `patch` skips `CLAUDE.md` and applies the fix to `ramalama/common.py`. The trial log shows that `CLAUDE.md` was hidden and put back, so hiding works as it should.
