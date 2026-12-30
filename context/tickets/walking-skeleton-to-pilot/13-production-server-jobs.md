# 13: Production server jobs

**What to build:** The server jobs as they'll run in the pilot and the main runs. They serve until their time limit, the next week's job is queued in advance (`afterany`), and job-end mail is on. The CPU job becomes eligible once the GPU job starts and waits until both models answer. A CPU node is checked once to reach the server node.

**Blocked by:** 05 (Model servers: fit and throughput tests)

**Status:** done (2026-11-24)

- [x] One documented command submits the server job(s) and the follow-up job for the next week.
- [x] A CPU job reaches `/v1/models` on the server node.
- [x] When a server job ends, its address file disappears; the follow-up job writes a new one; the CPU side notices both.
- [x] Time limits end before any maintenance announced in the reservation list.

**Read first:**

- `decisions.md`: "Two Slurm jobs"
- `cluster.md`: "Weekly restarts"
- `cluster/serve/README.md`

## Comments

**2026-11-24, from ticket 05: the address file doesn't disappear when Slurm ends a server job.** This bears on the third box.
- **The cleanup doesn't run then:** `serve.sh` removes its address files only when the job ends by itself. When Slurm ends it (`scancel`, the time limit), the cleanup never runs. None of jobs 3429442, 3438352, 3440717 and 3440822 printed "servers stopped" (`cluster.md`, "A job's cleanup when Slurm ends it"). The weekly jobs end at their time limit, so this is the normal case here.
- **What's already in place:**
  - The next server job removes a leftover address file before its servers start, unless the job named in it still runs (`serve.sh`, ticket 05).
  - The CPU side's wait counts only the address file of the server job it's given (`servers.py --job`, ticket 09).
- **What's still open:** between the old job's end and the follow-up job's start, the file names a server that's gone, so the box doesn't hold yet. Two ways to close it:
  - Make `bash serve.sh` the job's main process, so Slurm's stop signal reaches its cleanup: `exec` in the `--wrap` command. The probable cause is that `--wrap`'s `sh` dies at once and Slurm then kills the rest. This is unchecked; one job cancelled on purpose would show it.
  - Or have the CPU side treat an address as gone once its job no longer runs.

**2026-11-24, built; the cluster check is next.**
- **The command:** `python3 ~/agentic-trust/serve/server_jobs.py`, documented in `cluster/serve/README.md` ("The study's server jobs"). It keeps one server job serving and next week's queued after it (`afterany`), with job-end mail to your student address (`--mail-type=END,FAIL`; the cluster sends nothing without `--mail-user`). Run it once to start the servers, again every week after the job-end mail, and whenever a maintenance is announced.
- **Maintenance (fourth box):** Slurm starts no job whose time limit reaches into a maintenance on its node. So each limit ends an hour before the next maintenance on the RTX Pro 6000 nodes in `scontrol show reservation`. With less than a day left before one, the job waits until it's over, and a later run lowers the limits of jobs already queued or running.
- **The address file at the job's end (third box):** the first of the two ways in the comment above, plus the second as a backstop:
  - the job runs `exec bash serve.sh`, so `serve.sh` is the job's main process. Slurm sends it USR1 5 minutes before the time limit (`--signal=B:USR1@300`), and its cleanup removes the address files and writes `serve/<job>/end.txt`. A `scancel` gives TERM, with the same cleanup;
  - the CPU side (`backend/servers.py`) doesn't count an address file whose job no longer runs (`squeue`). That covers a crash, and the old-style jobs without `exec`. `watch()` follows the servers across a restart without knowing the next job's id.
- **Laptop tests:** the planner against squeue, sinfo and reservation text (15 tests), and the CPU side against the stand-in server (4 new). The whole suite (157) and the type check pass.
- **Not here:** the study's CPU job itself. The command only prints its dependency, `--dependency=after:<the first server job>`; the job comes with tickets 21 and 24. Pausing trials while a server is down is ticket 21's, on top of `servers.watch()`.
- **Known limits (from the review):**
  - maintenance on any RTX Pro 6000 node counts for every job, because which node a job gets isn't known in advance;
  - a queued job that starts more than an hour after the job before it ends can reach into a maintenance, and Slurm then holds it until the maintenance is over. The weekly run after the job-end mail plans it again.
- **The check:** `python3 ~/agentic-trust/serve/server_jobs.py --check` runs two 25-minute server jobs one after the other, plus a CPU job that checks all four boxes from a CPU node (`backend/tests/check_server_jobs.py`). Whether Slurm's USR1 and TERM really reach `serve.sh` with `exec` is still unchecked: that's what the check shows.

**2026-11-24, first runs on the cluster.**
- **The dry run reads the cluster as intended:** the RTX Pro 6000 nodes gx31, gx32, gx33 and gx35, no maintenance announced, `another-group` ignored (no MAINT flag). Two 7-day jobs, the second after the first.
- **Job-end mail works:** cancelling the first check's server jobs (3454164, 3454165) sent you a mail for each.
- **Why that first check was cancelled:** it was queued next to ticket 11's server job (3454151). Every server job writes the same address files, so two serving at once would have broken both checks. The guard then saw only server jobs that were already serving. Now `--check` refuses while any other GPU job of yours is queued or running, and `--after JOB` queues it behind one. The check now waits for 3454151.
- **Python isn't allowed on the login node,** so the documented commands run `server_jobs.py` through `srun` on `pot-hpi-cpu-interactive`. The jobs it submits from there don't get the interactive job's `SLURM_*` variables.

**2026-11-24, the check (jobs 3454265, 3454266, 3454267 on gx35 and cx05): the first half passes, the follow-up's GLM hung.** Raw logs: `context/evidence/job-output/at-serve-check-3454265.txt`, `-3454266.txt`, `server-jobs-check-3454267.txt`, and `context/evidence/serve/3454265/`, `3454266/`.
- **Second box:** from cx05, both servers on gx35 answered `/v1/models` 4.5 min after the job's start.
- **Fourth box:** no maintenance announced. Neither check job's limit reaches into one, nor would the study's two 7-day jobs.
- **Third box, first half:** `serve.sh` was the job's main process ("yes"). USR1 came at 18:41:50, 5 min before the 25-min limit. The address files were gone at once and the servers had stopped 7 s later. The CPU side counted both servers gone within 5 s. The job had also removed the address files ticket 11's job 3454151 left behind, as it should.
- **The follow-up started 10 s later** (18:42:00, same node, GPUs free), as `afterany` should. But GLM hung in NCCL's communicator setup, where the 8-GPU job 3438346 hung, and `serve.sh` stopped it after 10 silent minutes. Qwen had started fine. So "the follow-up job writes a new one" didn't happen. Details in `technical-notes.md` ("vLLM 0.34.0"): 1 start in 11, no pattern in which GPUs GLM got.
- **The check job didn't notice the follow-up's end:** it kept waiting the full 45 minutes. It now stops waiting once a server job has ended without its servers answering.
- **Your call: an in-job restart now, P2P measured later.** `serve.sh` now starts a stuck server again within the job, up to 2 more times (`RETRIES=2`). It waits first until the server's GPUs have no memory in use. `glm-check.sh` and `glm-rtx-check.sh` keep `RETRIES=0`, since they count their tries themselves. The speed cost of `NCCL_P2P_DISABLE=1` gets a test job of its own (`serve/README.md`, "GLM with NCCL's GPU-to-GPU transfers off").
- **Next:** the check again. The `scancel` path (fifth step) is still unchecked.

**2026-11-24, the hang's cause** (`serve/p2p-check.sh`, job 3455309 on gx35; raw output `context/evidence/job-output/p2p-check-3455309.txt`).
- **The cause:** NCCL's setup hangs whenever GLM's 4 GPUs include a3c9a014 and 540eafd9. They are the only two GPUs of the node behind one PCIe switch, and the only pair NCCL connects directly. With `NCCL_P2P_DISABLE=1`, every set starts. Details in `technical-notes.md`.
- **So the restart inside the job doesn't help with this hang:** a restart gets the same GPUs.
- **Next:** the speed test (job 3455310) runs GLM with P2P off on exactly that pair. If it starts, and its speed matches job 3438345, `NCCL_P2P_DISABLE=1` goes into GLM's default settings, and the check runs again.

**2026-11-24, P2P off works** (job 3455310 on gx35; raw output `context/evidence/job-output/glm-p2p-off-3455310.txt`).
- **Tested on exactly the two GPUs whose direct link hangs,** with `NCCL_P2P_DISABLE=1`. GLM started in 2 min and passed the smoke test.
- **And it was faster:** 47.7 instead of 38.6 tokens/s per request at 8 at once, 30.5 instead of 13.3 at 16 (job 3438345).
- **So `NCCL_P2P_DISABLE=1` is now part of `serve.sh`'s link settings.** The restart inside the job stays, as a safety net for other hangs. `glm-rtx-check.sh` keeps its tries as they ran (`LINK_FIX=0`, with its own a2 settings).
- **For the timeline:** at 8 at once, GLM's speed per request is about a quarter above the 38.6 tokens/s of job 3438345. Ticket 05's rough estimate of 4–6 days for the main runs used that figure.
- **Next:** the check again, `server_jobs.py --check`.

**2026-11-24, the check ran twice at once** (jobs 3455377–3455382). The documented `srun` command had no `-n 1`. The cluster hands out whole cores (2 CPUs), so `srun` started `server_jobs.py` once per CPU. Both copies passed the "nothing queued" guard before either had submitted anything, so there were two check chains. The second (first job 3455378, not yet started) was cancelled; the first ran on. Fixed: `-n 1` in every documented `srun`, and the script ignores every `srun` task but the first.

**2026-11-24, the check passes: all four boxes hold** (server jobs 3455377 and 3455379 on gx35, check job 3455381 on cx08). Raw output: `context/evidence/job-output/server-jobs-check-3455381.txt`, `at-serve-check-3455377.txt`, `-3455379.txt`.
- **Second box:** from cx08, both servers on gx35 answered `/v1/models` 3.5 min after the first job's start.
- **Fourth box:** no maintenance announced. Neither the check's limits nor the study's two 7-day jobs reach into one.
- **Third box, at the time limit:** USR1 came at 20:29:29, 5 min before the first job's limit. The address files were gone at once, the servers had stopped 5 s later, and the CPU side counted both servers gone.
- **Third box, the follow-up:** it started 1 s after the first job ended, on the same node. It wrote new address files, and the CPU side found both servers answering about 4 min after its start. The CPU side followed the switch from 3455377 to 3455379 on its own (`servers.watch`).
- **`scancel` reaches the cleanup too:** TERM came at 20:33:26, the address files were gone at once, and the servers had stopped 5 s later, before Slurm's final SIGKILL. The backstop showed as well: in the moment between `scancel` and the cleanup, the CPU side already didn't count GLM's address file, because Slurm no longer listed its job as running.
- **GLM started on the GPU pair that used to hang,** in both jobs (GPUs 0–3 include a3c9a014 and 540eafd9), in about 2 min and without a restart. So `NCCL_P2P_DISABLE=1` holds.
- **Before the first real run:** `at-push` from the laptop, since the `-n 1` fix isn't on the cluster yet. While the study's server jobs serve, no other server job (ticket 11's, the GLM checks) may serve at the same time: they all share the same address files.
