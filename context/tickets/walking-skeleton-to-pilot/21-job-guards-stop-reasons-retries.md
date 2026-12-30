# 21: Job-level guards, stop reasons and retries

**What to build:** What the CPU job does across trials:
- the job memory guard: at 90% of `--mem`, the trial using the most memory is stopped;
- the `/dev/shm` check: under 5 GB free, the running trials are labelled;
- a stop reason on every trial (finished, time-out, cap hit or infrastructure);
- infrastructure failures retried from scratch up to 2 times, then reported as unrunnable;
- no new trials while a model server is down, and none one maximum trial length before a planned restart;
- the tokens and time of interrupted attempts recorded;
- one rolling queue in the seeded task order, all six variants of a task started together in shuffled order, a finished trial replaced at once.

**Blocked by:** 13, 20 (Production server jobs; Per-container limits)

**Status:** done (2026-12-01)

- [x] Constructed cases: the memory guard stops and labels the right trial; a server going down mid-trial makes it an infrastructure failure that is retried, and new trials wait until the server is back; the restart window is respected.
- [x] Every trial in a test run has exactly one stop reason; retries are counted; interrupted attempts' tokens are kept.
- [x] The queue starts the six variants of a task together, in shuffled order, and replaces finished trials at once.

**Read first:**

- `decisions.md`: "Limits" (job rows), "Stop reasons and retries", "Two Slurm jobs", "Constants" (scheduling)

## Comments

**2026-11-23, from ticket 12 (the relay).**

- **What the relay records for this ticket:** `server_down` on each request where the address file was missing, the server didn't answer, or it broke off an answer. The container hanging up doesn't count.
- **Two cases it doesn't mark down.** This ticket decides how to label them:
  - **An error the server reports itself.** The record keeps the status and the server's message (`server_error`): an error event in a stream, under status 200, or a 5xx answer. vLLM's engine dying mid-answer probably shows up like this first, and its next request finds it down.
  - **A server that hangs without answering.** The relay waits with no time limit, so the request ends when OpenCode gives up (its raised `chunkTimeout`) or the trial ends. It's recorded as the container hanging up, or as "relay stopped", not as `server_down`. A trial that then runs into its time limit would be labelled a time-out. A watchdog on the record, for example no byte from the server for N minutes, would belong here.

**2026-11-24, from ticket 22 (the self-check).**

- **A failed self-check** ends the trial with `SelfCheckFailedError` (in `result.json`, `exception_info`), raised by the backend's start before the agent runs. Retry it like `GradingDidNotRunError`: `--retry-include SelfCheckFailedError`. Harbor's own table of errors (`models/trial/error_policy.py`) doesn't know either name, so it files them as "unclassified" (`retry=True`, `grade=True`). `harbor run` retries nothing by default (`max_retries` 0, which is why ticket 15's check saw one trial). How "unclassified" counts in Harbor's job totals is for this ticket's stop reasons.
- **The CPU job's environment.** Harbor's OpenCode adapter takes `OPENAI_API_KEY`, `OPENAI_BASE_URL` and `OPENAI_API_BASE` from `--ae` or, failing that, from the CPU job's own environment, and adds them to the agent's commands (`agents/installed/opencode.py`, `MODEL_CONNECTION`). That happens after the self-check, so it can't see them. The CPU job script should `unset` them before `harbor run` (or check that they're unset).

**2026-11-30, from ticket 14: two endings Harbor records as a normal end.** OpenCode 1.19.5 ends the agent's run on any answer without a tool call (`technical-notes.md`, "Step caps"). So these runs end with no error in `result.json`, as a finished one does:
- an answer cut off at the output limit (`vprusso__toqito-1538`, jobs 3486251 and 3486253);
- an answer with neither text nor a tool call (`raullenchai__rapid-mlx-227`, same jobs).

`backend/tests/check_long_session.py` (`last_answer_end`) tells them apart from the database, from the session's last answer. The stop reasons need a way to do the same, or a cut-off trial counts as "finished".

**2026-11-30, from ticket 20 (the limits).**

- **The stop reason "cap hit" for disk and memory:** read `cap_hit` in the trial folder's `limits.json` (`"disk"`, `"memory"` or null). The error in `result.json` is usually `CapHitError`, but not always: if the limit cut a copy into or out of the container short, Harbor records that copy's error (`AddTestsDirError`, for instance). Don't retry such a trial, whatever the error's name. Harbor's table doesn't know `CapHitError`, so it files it as "unclassified" (`retry=True`).
- **A process killed for memory during grading** doesn't end the trial (it isn't OpenCode), but it can end pytest. If that happens before pytest has collected its tests, the verifier raises `GradingDidNotRunError`, an infrastructure failure, and a retry would run into the same thing. `limits.json` lists every process killed (`events`), so this can be told apart. How it counts is for this ticket to decide.
- **Failed checks:** `failed_checks` in `limits.json` counts measurements of the watchdogs that failed. A trial where most failed ran without that limit.
- **The job guard's numbers:** each trial's watchdogs already measure its memory and its folder (`backend/watchdogs.py`, `NodeView`). The guard also has to count what they miss: files in the container's `/dev`, and deleted files still open.
- **CPUs:** 2 per trial at once and declared core, plus 2 (`sbatch -c`). With fewer, a trial that finds no free core fails at start with a `RuntimeError` that says so. With a rolling queue, don't start a trial before the one it replaces has stopped.
- **A limit isn't a ceiling:** between two checks, test programs written to be fast passed the disk limit by 18 % and the memory limit by 26 % and 47 % (job 3486685, limits of 8, 2 and 1 GiB). Up to 50 % of the memory limit, the next check can be 3 s away. The job guard and `--mem` have to allow for that.
- **Copying out a full disk:** a trial that filled `/logs/agent` up to the disk limit has all of it copied to the project share.

**2026-11-30, from ticket 29 (each trial's own copy of the bundle).**

- **A trial that changed its own bundle** is an infrastructure failure: read `changed` in the trial folder's `bundle.json`. If it lists anything, the trial is one, whatever the error in `result.json`: that is usually `BundleChangedError`, but Harbor keeps the first error, so it can be `AgentTimeoutError`, `CapHitError` or `GradingDidNotRunError`. `[]` means nothing was changed. `null` means that isn't known: the trial was never checked (a crash of Harbor, the job's end), or its container was gone before its mounts could be compared. A trial with a reward never has `null`, unless something is wrong with the record.
- **`BundleNotAsBuiltError`** at start: a file of the bundle on the share is missing or differs from `MANIFEST.tsv`, for instance while `setup/build-bundle.sh` runs. A retry helps only once the bundle is whole again, so don't start new trials until then.
- **The job guard's numbers:** what root inside writes to the bundle copy or the relay's folder, once it has switched off their read-only flag, is in neither the container's folder nor a process. It's another thing the guard has to count (`<ram_dir>/bundles/`, `<ram_dir>/links/`). The copies themselves take 0.33 GB per trial, and once more per job (`/dev/shm/agentic-trust-<job id>-bundle/`).

**2026-12-01, from ticket 32: fewer trials end with `GradingDidNotRunError`.** A trial where the hidden test patch applied and pytest ran no test is finished and unresolved, with the stop reason "finished", and isn't retried (your choice; `decisions.md`, "One trial", step 10). The error is left for a patch that didn't apply and a repo that couldn't be made ready. Still open here: a process killed for memory during grading that ends pytest before it collected anything now counts as unresolved too, unless this ticket labels it from `limits.json` (`events`).

**2026-12-01, from ticket 32, built: what this ticket's branch has to read.** On branch `ticket-21`, tests killed for memory before pytest collected any are an infrastructure failure (your choice, 2026-11-30), and that rests on `GradingDidNotRunError`. Once both are on main, such a trial ends without an error and with reward 0, so `stop_of` would call it "finished".
- **To keep that choice**, `stop_of` has to read `grading/hidden-tests.json` itself: `no_test_ran` set, and a process killed while grading in `limits.json` (`events`). `no_test_ran` is `pytest killed` if pytest itself was killed (or crashed on a signal) before it had collected. If the watchdog killed a process of pytest's instead, the cause is another.
- **Its test** for this (`test_tests_killed_for_memory_before_pytest_collected_any_are_an_infrastructure_failure`) builds the trial with `GradingDidNotRunError`, so it would still pass and not show the gap.
- **`decisions.md`:** the branch's list of infrastructure failures still has "or pytest ran no test". Main's version no longer does.

**2026-12-01, built on branch `ticket-21`; waiting for the cluster check.** In a worktree of its own (`agentic-trust-ticket-21`), as ticket 20: ticket 29's session was editing `enroot.py` and `verifier.py` at the time. Ticket 29 is merged into it.

- **The code:** `cluster/run/` (`run/README.md` has each rule and how it's kept). Small changes in `backend/`: the relay's silence limit and the time of a server's last byte, what a trial takes in node RAM, `squeue` off the event loop, and an interrupted unpacking no longer goes on next to its deletion.
- **Why Harbor's queue isn't used:** it deletes a failed attempt's folder before it retries, and with it the tokens. The study starts Harbor's trials itself.
- **Your choices (2026-11-30):**
  - a cut-off last answer is "cap hit", an empty one "finished" with the detail "empty answer";
  - OpenCode ending with an error, grading cut short by the memory limit and grading at its own time limit are all retried;
  - a server outage ends only the trials that noticed it, at once; under 5 GB in `/dev/shm`, every running trial is stopped and retried;
  - the five test points, plus the cluster check.
- **Decided here, from this file's open questions:**
  - *A server that hangs* counts as down after 25 minutes without a byte, just before OpenCode's own 30; after 10, when the agent's time limit comes first.
  - *An error the server reports itself* counts if it ended a session (the frontier agent's or a subagent's). A 4xx never does.
  - *Waiting for a server* asks for one token, not only for the model list, which a hanging engine still gives.
  - *The maximum trial length* is the sum of the trial's limits: start, agent setup, agent time limit and grading.
  - *Failed checks* of a trial's limits are a column of `attempts.tsv`. *Copying out a full disk* isn't cut: under a minute for 32 GB.
  - *A bundle that isn't as built* (ticket 29) holds the queue, and the job's copy of it is made before the first trial.
- **Not asked for, so for you to confirm or drop:**
  - five failures in a row before any agent ran stop the study. With the share gone, every start would fail within seconds, and the whole queue would be unrunnable. The price: one task whose image is broken stops it too;
  - no trial starts unless 9 GiB fit for it and for every trial still starting. Without it, the guard would stop what had just started.
- **Laptop:** 143 tests in `run/tests`, the whole suite and the type check pass. Deliberate breaks of 22 pieces, one at a time, were each caught by a test. The labels of the 21 real trials copied here are ticket 14's: rapid-mlx `empty answer`, toqito `output cap`, the rest `own end`.
- **The code review** (a standards and a spec reviewer, the latter twice) found, and these are fixed:
  - one trial that couldn't be read, or recorded, would have ended the whole study; a file cut off by a crash would have kept it from going on;
  - six trials starting together weren't counted until they used memory, so the guard would have stopped all of them, three times over;
  - a cap hit whose logs were being copied when the guard came would have been retried;
  - a trial stopped just as its container went would have been replaced before it was gone;
  - `squeue` held up the guard and the trials' watchdogs;
  - a changed bundle (ticket 29) wasn't read, and a missing `opencode.db` counted as "finished";
  - two checks of the cluster check would have failed, or passed, for the wrong reason.
- **A gap in the glossary,** for `/domain-modeling`: "attempt". A trial has one attempt, or up to three; a failed one doesn't count, but is kept. `GLOSSARY.md` calls a trial itself an attempt, and a failed one "discarded".
- **For the pilot (ticket 24):** the CPU job's command is in `run/README.md`, without the trials at once and `--mem`. `guard-<job>.json` has the job's peak memory.
- **For the analysis (ticket 27):** stop reasons, retries, and the interrupted attempts' tokens and time are in `attempts.tsv`.

**2026-12-01, first cluster check (job 3487679, cx05, 16 minutes): everything passes but one line.**

- **What passes** in real containers: the stop reasons of all parts, the outage (five trials stopped within 64 s, the sleeping B trial going on, nothing started while the servers were down, retries first), a finished trial replaced within 0.4 s, the guard (it stopped the right trial, as infrastructure and as cap hit, and counted `/dev` and deleted files: 16.4 GiB), `/dev/shm`, the restart window, the job's end and going on after it. The job's memory limit is found in its cgroup (80.0 GiB of `--mem`), at the level `step_batch/user`.
- **What failed:** `queue-six-variants-start-together`, 26.3 s instead of under 10. The second trial started 25 s after the first; in every later part, two trials start within the same second.
- **The cause, reproduced on the laptop:** Harbor loads `harbor.llms.litellm_config`, and with it some 2,700 Python modules, when it first reads a model's name, so while the first trial is made. Nothing else in the program runs meanwhile: 2.9 s on the laptop, where it is the only hold-up in a whole hollow study. That the 25 s from the project share are the same wasn't measured there. It's now loaded before anything runs. litellm also fetches a price list from the internet as it's loaded, which both scripts now switch off.
- **What it also meant:** the guard didn't check every 2 s then. `guard-<job>.json` now has the longest time between two checks (`longest_gap_sec`), and the cluster check holds it under 5 s and prints what the program was held up in.
- **Not explained yet:** the five toqito trials that started first took 36 to 42 s and ended in the same second, though they started 6 s apart; the sixth took 18 s. That may be the image read cold, or a hold-up. The next run shows it.

**2026-12-01, done: the second cluster check passes (job 3487721, cx16), `ALL OK`, 54 checks.**

- **The six variants start together:** within 1.4 s, against 26.3 s before.
- **The guard kept its 2 s:** the longest time between two checks was 2.0 s with six trials running, and 2.4 s while it measured and stopped one. Nothing held the program up for 0.5 s or more during any part (the one line printed is the check deleting its own 1 GiB file).
- **The toqito trials** took 38 to 45 s again, so it wasn't a hold-up. What it was isn't measured; the image being unpacked five times at once fits.
- **Your choices (2026-12-01):** five failed starts in a row stop the study; a trial waits until 9 GiB are free for it and for every trial still starting; a server silent for 10 minutes at the agent's time limit makes the trial an infrastructure failure.
- **Ticket 32** (merged in): your choice that tests killed for memory before pytest collected any are retried holds with it. `stop_of` reads `no_test_ran` from `grading/hidden-tests.json` and the kill from `limits.json`. This was added after the check and has run on the laptop only, as has the merge with tickets 02, 18, 30, 31 and 32. Merged into main on 2026-12-01; 1,018 tests pass there.
- **Not seen in real containers:** a real model server going down (the stand-in's crash was), a 7-day job, and Slurm's own USR1 (the check sent it itself). The pilot shows them.

**2026-12-02, the cluster check again, on main after the merge (job 3492451, cx16, 18 minutes): `ALL OK`.** From the normal folder, with the share's bundle as job 3492446 built it.

- **As before:** the six variants started within 2.6 s, the guard's longest gap was 2.4 s, the outage, guard, cap, `/dev/shm`, restart and job-end parts pass, and nothing was left in RAM or running.
- **The bundle check, for real:** job 3492446 rebuilt the share's bundle just as the check began. For 14 s six files didn't match `MANIFEST.tsv` and no trial started; once the bundle was whole, starting went on. Trials that start after a rebuild get the new bundle (ticket 29), and each trial's `bundle.json` has its manifest's checksum.
- **Still not seen in real containers:** a real model server going down, a 7-day job, Slurm's own USR1, and tests killed for memory during grading (laptop tests only). The pilot shows them.
