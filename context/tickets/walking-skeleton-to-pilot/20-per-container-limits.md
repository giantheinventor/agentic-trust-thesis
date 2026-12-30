# 20: Per-container limits

**What to build:** The limits from `decisions.md`, "Limits", for each trial container:
- a disk watchdog: 2× declared storage, checked every 2 s, stops the trial;
- a 5 GB file-size cap (`RLIMIT_FSIZE`);
- the memory watchdog: Harbor's Singularity watchdog, changed to kill only the biggest process; the trial ends only if that's OpenCode;
- a process cap (about 4096, set inside the container; confirmed in job 3486685);
- CPU pinning to the declared cores;
- the highest "kill me first" score for container processes, 0 for Harbor and the relays.

**Blocked by:** 09 (First B trial end to end, with Qwen standing in for GLM)

**Status:** done (2026-11-30)

- [x] In constructed test trials, each limit triggers, and the trial gets the right stop reason ("cap hit"; none for the file-size and process caps).
- [x] A normal trial is unaffected: the oracle tasks still pass.
- [x] The values and the test results are recorded in `decisions.md` and `technical-notes.md`.

**Read first:**

- `decisions.md`: "Limits"
- `technical-notes.md`: "Limits without per-container cgroups", Harbor's memory watchdog

## Comments

**2026-11-30, built on branch `ticket-20`; waiting for the cluster run.** Built in a worktree of its own, so that ticket 14's runs, which compare two reasoning efforts in separate jobs, both run without the limits. It's merged once they're done.

- **Your choices (2026-11-30):** a declared core is a whole core, both its hyperthreads; the oracle check is all 101 kept tasks.
- **The code:** `backend/limits.py` (the values, and the command each program is started with), `backend/cores.py` (which CPUs a trial gets), `backend/watchdogs.py` (disk and memory). The self-check has a new check, `limits`. How each works: `cluster/backend/README.md`, "The limits".
- **Laptop:** the tests and the type check pass.
- **Dry run in Docker** (Linux 7.0, with a stand-in for Enroot made of `unshare`, `nsenter` and `chroot`, smaller numbers and stand-in tasks): both cluster checks ran through. What failed was the laptop's own (no hyperthreads, and Docker's init process in the list of leftovers) and the task made to fail on purpose, which the control run without limits cleared. A limit hit in the middle of the log copy left the copy whole.
- **The code review** (a standards and a spec reviewer) found, and these are fixed:
  - six Harbor runs in one job (`check-variants.sh`) would all have pinned their trial to the same core: cores are now locked per job, not per process;
  - a limit hit during the copy of the agent's logs killed the copy;
  - a limit hit after the hidden tests could leave a graded trial marked "cap hit": the verifier now checks;
  - with the share full, writing `limits.json` failed and the limit wasn't held;
  - no Harbor trial ran into the process cap (`processes`), and none into a limit while graded (`grading`): both added. The container check no longer starts 4096 processes on a shared node: it reads the real cap, as `decisions.md` says.
- **Left as it is:** Harbor's "memory explosion" warning, a log line only, isn't taken over.
- **Found on the way, and fixed:** a folder the agent had closed to its owner (mode 000) couldn't be deleted at stop, so the container's files stayed in node RAM until the job ended (`chmod -R u+w` is now `u+rwX`). And a process in a process list of its own (`unshare --pid`) wasn't killed at the agent's end.
- **The cluster checks:** `tests/check-limits.sh` and `tests/check-limits-oracle.sh` (README, "On the cluster, the limits"). Existing checks need more CPUs now, 2 per trial at once and 2 more; the README's commands have them.

**2026-11-30, both cluster checks pass (jobs 3486685 and 3486686, `ALL OK`).** Run from the branch's own folder on the cluster, while ticket 14's 64k test ran. The outputs are in `context/evidence/job-output/`.

- **Each limit triggers** (box 1): disk, also while grading, and memory with OpenCode the biggest process end the trial with `CapHitError` and `cap_hit` in `limits.json`. The file-size and process caps, and a program killed for memory, leave the trial going: reward 1 each.
- **Normal trials are unaffected** (box 2): 101 of 101 kept tasks get reward 1, with no limit hit, nothing killed and no failed watchdog check. 13 minutes for all of them, 8 at once.
- **The process cap counts per container,** as read in the kernel's source: the **TEST** mark in `decisions.md` is gone.
- **A limit can be passed until the next check:** by 18 % (disk), 26 % and 47 % (memory), with programs written to be fast. Noted for ticket 21's job guard.
- **`containers__ramalama-2487` passes too,** which ticket 06 had ruled out. `CLAUDE.md` was hidden, and `solve.sh`'s fallback, `patch`, skipped it (ticket 06, comment of 2026-11-30). The check's exception for this task is gone: every task must pass.

**2026-11-30, merged into `main` (`65a5ec9`), and it runs together with the plugin** (job 3487374, `ALL OK`): the plugin check with tickets 17 and 19's plugin, all six variants, with the limits on. No limit was hit, nothing killed, no watchdog check failed. OpenCode and its programs took at most 0.66 GiB of memory. The cluster's backend files had the merged ones' checksum.
