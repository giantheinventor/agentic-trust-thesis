# 22: Per-trial isolation self-check

**What to build:** At the start of every trial, a self-check confirms there's no network, no home and no host processes, the environment is clean (only the whitelist), the forwarder answers and the conda environment is active. If any check fails, the trial is an infrastructure failure.

**Blocked by:** 07, 09 (Model link: a sealed container reaches the model through forwarder and relay; First B trial end to end, with Qwen standing in for GLM)

**Status:** done (2026-11-24)

- [x] Every trial folder holds its self-check result.
- [x] Constructed failures (for example a stopped forwarder, or an extra environment variable) make the trial an infrastructure failure.

**Read first:**

- `decisions.md`: "Proof of isolation" (self-check), "What a container can reach"

## Comments

**2026-11-24, built; the cluster check is still to run.**

- **What it is:** `cluster/backend/self_check.py`, run as the last step of the backend's start. A script inside, run like an agent's command but with the bundle's own Python, reports what it sees; the backend adds what the node sees (whether the container shares its network and process namespaces) and judges seven checks: `network`, `mounts`, `home`, `processes`, `environment`, `forwarder`, `conda`. The result goes to `self-check.json` in the trial folder. A failed check, or a script that reports nothing, raises `SelfCheckFailedError` before the agent runs. `cluster/backend/README.md`, "The self-check", has each check; `decisions.md`, step 4 and "Proof of isolation", the summary.
- **The forwarder check** sends `GET /at-self-check` through the forwarder. The relay refuses it with its own 403, so the whole link up to the relay is shown without reaching a model server. The relay's record therefore starts with that refusal. The parser and the record checks count only chat requests that weren't refused, so they're unaffected.
- **The whitelist** (your choice, 2026-11-24): fixed names for the image and bash, plus what `conda activate` set at start and what the backend added (the Dockerfile's `_JAVA_OPTIONS`, the offline flags). pid 1's own variables are held to the fixed list.
- **Seams** (agreed 2026-11-24): the judge (facts in, a verdict per check out) and the plumbing (`run_self_check` with a stand-in container, and the real script against the real forwarder and relay on the laptop). `cluster/backend/tests/test_self_check.py`, 32 tests.
- **Cluster check** (your choice: all kept tasks): `tests/check-self-check.sh`, one CPU job. The command is in `cluster/backend/README.md`, "On the cluster, the self-check". It runs the self-check in all 101 kept tasks' containers, then four Harbor trials with the oracle agent: one normal, and three constructed failures (`tests/constructed.py`: forwarder stopped, an extra variable through Enroot's `environ.d`, an extra mount through its `mounts.d`). There's no constructed failure for `network` or `processes`, since neither can be made safely (`cluster/backend/README.md`, "On the cluster, the self-check"). Their rules are tested on the laptop.
- **What it doesn't see:** Harbor's own variables for the agent's commands, added after start (left for ticket 21, see there).

**2026-11-24, done: the cluster check ends with `ALL OK`.** CPU job 3455330 on cx08. The output is in `context/evidence/job-output/self-check-3455330.txt`; the table and trial folders are in `…/checks/self-check/3455330/`.

- **Every kept task passes (box 1):** 101 of 101, each with `self-check.json` in its trial folder.
  - The self-check adds a median of 0.71 s to a trial's start; the slowest took 1.02 s (`pypa__twine-1309`).
  - All 101 containers have the same 16 mounts. From the node there are only `/opt/bundle` and `/run/at-relay`.
  - Beyond the whitelist's fixed part, every task has conda's 8 variables, `_JAVA_OPTIONS` and the 4 offline flags.
  - One task, `genericmappingtools__pygmt-4463`, has 8 more, which its conda environment's own activation sets: `GDAL_DATA`, `GDAL_DRIVER_PATH`, `CPL_ZIP_ENCODING`, `PROJ_DATA`, `PROJ_NETWORK`, `GSETTINGS_SCHEMA_DIR`, `GSETTINGS_SCHEMA_DIR_CONDA_BACKUP`, `XML_CATALOG_FILES`. With a fixed list for conda too, that task would have been unrunnable.
  - cx08 gave the containers no tunnel devices (`up: lo; down: none`).
- **A normal trial is unaffected:** the oracle agent on `delgan__loguru-1451` got reward 1, as in the oracle check. Its `self-check.json` passed in 0.91 s, the trial log has `Self-check passed: …`, and the relay's record starts with the probe, `GET /at-self-check` refused with 403.
- **Constructed failures (box 2):** each ended with `SelfCheckFailedError` after 8 s. The agent never started (no agent setup or run) and there was no reward. Each failed exactly the one check it should:
  - forwarder stopped: `forwarder: … no answer: ConnectionRefusedError`;
  - an extra variable through Enroot's `environ.d`: `environment: not on the whitelist: AT_EXTRA_VARIABLE`;
  - an extra mount through its `mounts.d`: `mounts: other mounts: /root/node-home`.
- **Nothing left** in RAM or running.
