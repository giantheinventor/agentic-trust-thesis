# 04: Harbor's oracle agent passes tasks through the Enroot backend

**What to build:** The minimal environment backend that lets Harbor run a trial on the cluster. It unpacks the task image into node RAM and starts the container sealed with our Enroot config, keeping it running for the trial. It runs every command with `enroot exec`, with the task's conda environment active. It copies files in and out through the container as one stream, never through host paths an agent could have turned into links. At the end it kills every process in the container and deletes it. Harbor's built-in oracle agent, which applies the official fix, proves the whole path without any model.

**Blocked by:** None (can start immediately)

**Status:** done (2026-11-21)

- [x] `harbor run` with the oracle agent and our backend gives reward 1 on 2 kept tasks, the same result as the oracle check.
- [x] Harbor's trial folder holds the verifier output (reward, test output), copied out of the container.
- [x] Commands run with the task's conda environment active.
- [x] After the trial, nothing of the container is left in RAM and none of its processes is running.
- [x] Checked with a CPU job you submit.

**Read first:**

- `technical-notes.md`: "Harbor" ("Environments", "Verifier")
- `decisions.md`: "One trial" steps 1, 3, 4, 8, 11, 12; "What a container can reach" (no server inside, copies as streams)
- The oracle check's sealed start and its results in `context/evidence/oracle/`

## Comments

**2026-11-21, built (waiting for the cluster job).** The backend is `cluster/backend/enroot.py` (`-e backend.enroot:EnrootEnvironment`, with `cluster/` on `PYTHONPATH`); how it works, how it differs from Harbor's Docker backend, and the job command are in `cluster/backend/README.md`.

- **Tests agreed for this ticket:** on the laptop, copy-out safety, the task check at setup and the conda rule (`uv run pytest`, 11 tests, all pass); on the cluster, `backend/tests/check-backend.sh`. That job drives the backend on a real container (`check_methods.py`), then runs a Harbor job with the oracle agent on `delgan__loguru-1451` and `marshmallow-code__marshmallow-2925_interface` and checks its trials (`check_oracle_job.py`). A laptop `harbor run` with a stand-in `enroot` confirmed that Harbor loads the backend, passes `--ek` settings and records a failed start cleanly.
- **Conda:** activated once at container start (name from the `conda activate` line in `/root/.bashrc`, else `testbed`); the variables it adds go into every command.
- **Command output goes to files, not pipes.** The review found that Python 3.12's asyncio `wait()` only returns once every pipe is closed, so a command that left a detached process holding its output (a test server, `(cmd &)`) would never return, not even on a time-out. Shown on the laptop; the cluster job checks it.
- **Not in this ticket:**
  - step 4's fixed whitelist of variables and OpenCode's offline flags: ticket 09 (ticket 22 checks the whitelist). For now commands get the image's variables, conda's and whatever Harbor passes;
  - step 8, killing every process when the agent stops: ticket 15. Until then the backend kills everything only at stop;
  - step 11's "copy `/logs` out after all processes are dead": ticket 09. Harbor copies `/logs/agent` and `/logs/verifier` right after the agent's and the verifier's commands, before stop;
  - step 12's stop reason (ticket 21) and the pilot's container archive (ticket 24); the delete is here;
  - the bundle and relay-socket mounts (tickets 03, 07);
  - limits (ticket 20).

**2026-11-21, job 3432782 (cx31): all passed except the conda line in the trial log; fixed, needs a second run.** Raw output: `context/evidence/enroot-backend-3432782.txt`, trial folders in `context/evidence/enroot-backend/3432782/`.

- The backend's methods on a real container: all 23 checks passed. Conda was on (Python from `/opt/conda/envs/testbed`), the default folder was `/testbed`, and the time-outs returned after 3.0 s and killed the processes. The links to node paths were skipped or refused, and after stop no process was left and nothing was left in RAM. Unpacking and starting took 7.5 s.
- The Harbor job: reward 1 on both tasks, no exceptions, 10 s for both; `report.json`, `reward.txt` and `test-stdout.txt` were copied out; nothing was left in RAM and no process was left in the job.
- `conda-env-on` failed on both trials, but the commands did run with conda on: the overlay had `PATH`, `CONDA_PREFIX` and the rest. The image itself already sets `CONDA_DEFAULT_ENV=testbed` (Docker `ENV`), so `conda activate` doesn't change it, and the log line read the name from what activation changed: "conda environment None". The line now gives the name and folder that commands get (`conda environment testbed at /opt/conda/envs/testbed`), and the check requires the folder to be that environment's.

**2026-11-21, job 3433868 (cx22): ALL OK, done.** Raw output: `context/evidence/enroot-backend-3433868.txt`. Its trial folders stayed on the share (`checks/enroot-backend/3433868/`); its checks list the same files as job 3432782's, which are committed.

- The backend's methods on a real container: all 23 checks passed again.
- The Harbor job: reward 1 on both tasks, as in the oracle check (kept, fix runs 3/3); no exceptions; the verifier's output was copied into both trial folders. Conda was on in both trials (`conda environment testbed at /opt/conda/envs/testbed`). Afterwards nothing was left in RAM and no process was left in the job.
- Recorded in `technical-notes.md` ("Enroot 4.2.1", "Our backend on the cluster"): the image's folder and variables, what conda sets, what a command sees, and the timings. What `enroot exec` passes on by itself turned out not to matter: every command starts with `env -i` in a folder the backend names.
