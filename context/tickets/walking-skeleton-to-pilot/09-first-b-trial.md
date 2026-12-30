# 09: First B trial end to end, with Qwen standing in for GLM

**What to build:** The walking-skeleton milestone: one complete trial of the baseline variant. Harbor runs the OpenCode agent from the bundle in our backend: no install step, the offline flags, and the B config kept where Harbor doesn't overwrite it, with long prompts as file references. A CPU job waits until the model servers it needs answer, then runs Harbor on one pilot task. Qwen plays the frontier agent's model for now, because its GPU is easier to get. Switching to GLM later changes one address.

**Blocked by:** 03, 06, 07 (The OpenCode bundle runs offline in a sealed task container; The trial repo hides the fix and the AI-agent files; Model link: a sealed container reaches the model through forwarder and relay)

**Status:** done (2026-11-24)

- [x] `opencode debug config` inside the container shows the intended B config: the frontier agent as primary and default agent, `general` disabled, the provider pointing at the forwarder, the limits set.
- [x] One B trial on one pilot task runs to the end and is graded (its reward is recorded, whatever it is).
- [x] The trial folder holds the whole OpenCode data folder (`opencode.db` with its `-wal` and `-shm` files), copied after all processes are dead, and the relay's record.
- [x] The CPU job waits while the servers don't answer, and starts the trial once they do.
- [x] Checked with a CPU job plus a model server job you submit (the GLM job: GLM straight away, without a Qwen run first, your call on 2026-11-23).
- [x] Also run with GLM as the frontier model (the 4-bit on 4 RTX Pro 6000s, chosen 2026-11-23), and `check_frontier_output.py` passes on that trial: at least 20 tool calls, no tool-call markup left in text or reasoning, clean output. See the comment of 2026-11-23 from ticket 05.

**Read first:**

- `technical-notes.md`: "OpenCode adapter", "OpenCode V1 (1.19.5)"
- `decisions.md`: "One trial" steps 7 and 11, "Two Slurm jobs"

## Comments

**2026-11-23, built; waiting for the cluster run.** Everything below is checked on the laptop (`uv run pytest`: 69 tests, and the type check). The ticket is done once the cluster check passes.

- **B config** (`cluster/bundle/variants/b.json`, explained in `cluster/bundle/README.md`, "The B config"): the frontier agent as primary and default agent, its prompt `{file:../prompts/base.md}`, `general` and the title call off, both providers at the forwarder with the served models, `limit.context` 262144 and `limit.output` 32000, compaction on without pruning. Tools: B hands over to nobody (`task` denied as a whole, so it's left out of the tool list), no web tools, the file tools kept out of `/logs`. From the source: OpenCode denies `question`, `plan_enter` and `plan_exit` by default, and the frontier agent's `"*": "allow"` would switch them back on, so they're denied again. No step cap: the caps come from the first full-length B trials. No frontier model either: the trial job's `-m` names it, the one address to change for GLM. Provider timeouts and reasoning hand-back stay with ticket 16.
- **Prompts moved** to `cluster/bundle/prompts/`, unchanged (your choice, 2026-11-23): the bundle is built from the rsynced `cluster/` folder, which `context/` never reaches. `context/variants/prompt-reference.md` points there.
- **Kept where Harbor doesn't overwrite it:** Harbor writes `~/.config/opencode/opencode.json` at every start, even without `opencode_config` (laptop dry run of `harbor run` with a stand-in backend). The B config comes in through `OPENCODE_CONFIG` (`--ae`), which ranks above that file.
- **No install step, offline flags:** the backend now puts `/opt/bundle/bin` first on `PATH` and adds `offline.env` to every command (`with_bundle` in `enroot.py`); Harbor runs with `--ak skip_install=true --ak version=1.19.5`.
- **The agent's end** (`decisions.md`, "One trial", step 8): when Harbor copies `/logs/agent` out, the backend first stops the forwarder and kills every process left in the container except pid 1 and pid 1's own idle `sleep` (`end_agent`). So the copy of OpenCode's data folder is taken while nothing writes to it. A trial whose agent ends cleanly leaves nothing to kill, so the cluster check also runs this once with two background processes left over.
- **Waiting for the servers:** `backend/servers.py`, `python -m backend.servers qwen`.
- **Cluster check:** `backend/tests/check-b-trial.sh` with `check_b_config.py` and `check_b_trial.py`; commands in `cluster/backend/README.md`, "On the cluster, the first B trial". Pilot task `raullenchai__rapid-mlx-227`. A stop at the task's time limit counts as the trial's end (reported); any other agent error fails the check. If Qwen already answers when the CPU job starts, the wait is reported rather than shown: the waiting itself is covered by `test_servers.py`.

**2026-11-23, from ticket 05: also run the first B trial with GLM.** The frontier model is chosen: the 4-bit GLM (`nvidia/GLM-5.3-Flash-NVFP4`) on 4 RTX Pro 6000s, vLLM 0.34.0 (`decisions.md`, "Setup"). Two checks the 4-bit GLM still has to pass come from this trial: one OpenCode session with at least 20 tool calls, all arriving as tool calls, and clean output over it (`decisions.md`, "Choosing the frontier model"). What changes here:

1. **`backend/tests/check-b-trial.sh`: make the frontier model and its server settable,** so the same script runs with Qwen or GLM.
   - For GLM: `FRONTIER_MODEL=glm/nvidia/GLM-5.3-Flash-NVFP4` and `SERVERS=(glm)`.
   - The job cancelled at the end is then the GLM server job, so the `QWEN_JOB` argument (and `qwen_job` in `check_b_trial.py`) becomes the server job in general.
2. **After step 4, run the frontier check on the trial and include it in the summary:**
   `python -m backend.tests.check_frontier_output "${OUT}/jobs/b-trial"`
   - The file exists, with 17 tests in `test_frontier_output.py`; the whole suite and the type check pass.
   - It reads the trial's `opencode.db`, the root session only. It checks:
     - at least 20 tool calls;
     - no GLM tool-call markup (`<tool_call>`, `<arg_key>`, `<arg_value>`) left in the text or reasoning parts;
     - clean output: no U+FFFD, no control characters, no character 100 times in a row, no phrase 8 times in a row.
   - It reports, as information, calls that OpenCode couldn't match to a tool (`invalid`), calls that ended with an error, and steps cut off at the output limit.
   - It takes Harbor's job folder or the trial folder.
3. **The GLM server job for this check:** GLM alone on 4 GPUs, because B never calls Qwen, and 4 GPUs are easier to get than 5. `serve.sh` serves the 4-bit GLM by default now. GLM is slower than Qwen (about 85 against 200 tokens/s for a single request), so it gets 3 hours; the check cancels it once it's done:
   `sbatch -A sci-group-swe-bench -p pot-hpi-gpu-batch -N 1 --gpus=rtx_pro_6000:4 -c 8 --mem=384G --time=03:00:00 -J glm-b-trial -o ~/job-output/glm-b-trial-%j.txt --wrap "QWEN=0 bash ~/agentic-trust/serve/serve.sh"`
   The CPU job's time limit has to allow for the slower trial too.
4. **Pick a pilot task that needs at least 20 tool calls.** `raullenchai__rapid-mlx-227` has a one-file fix, and GLM might finish it in fewer than 20 calls. Then the frontier check fails on the count alone, and a second trial would be needed.

Whether the Qwen version runs first (1 GPU, quicker to schedule) or the GLM version straight away is open. Ticket 05 records the frontier check's result.

**2026-11-23, ready for the GLM run** (your call: GLM straight away, no Qwen run first). The four points above:

1. `check-b-trial.sh` takes `FRONTIER_MODEL` and `TASK` from the environment, by default `glm/nvidia/GLM-5.3-Flash-NVFP4` and `spack__spack-52244`. The server it waits for is the model address's first part (`glm`), and the job it cancels at the end is the server job given (`SERVER_JOB`; `check_b_trial.py` had already been made general in the review). For Qwen: `FRONTIER_MODEL=qwen/Qwen/Qwen3.6-35B-A3B-FP8` in front of the command.
2. Step 5 runs `python -m backend.tests.check_frontier_output "${OUT}/jobs/b-trial"` and counts in the summary. Checked on the laptop against a made-up job folder laid out like Harbor's. `check_frontier_output.py` and its tests are the ticket 05 session's files; they're still uncommitted, so they aren't in the ticket 09 commit, but `at-push` takes them to the cluster.
3. GLM job: `QWEN=0 bash serve/serve.sh` on 4 RTX Pro 6000s (`serve.sh` serves the 4-bit by default), `--time=03:15:00`; the CPU job gets `03:00:00`. It starts together with the GLM job and needs it to the end. Commands in `cluster/backend/README.md`, "On the cluster, the first B trial".
4. Task `spack__spack-52244` (from the dataset's issue texts): make `spack containerize` group-aware, a fix in 3 source files of a very large repo, so the agent has to explore; its tests take about 14 s. `raullenchai__rapid-mlx-227` was dropped: its issue spells out the steps and the fix is in one file, so it could stay under 20 tool calls. The other candidates: `vprusso__toqito-1538` (a new optimisation API, 141 lines; likely a long trial) and `stanfordnlp__dspy-9478_interface` (2 files).

**2026-11-23, two GLM runs: the trial passes, two bugs in the checking fixed.** CPU jobs 3440718 and 3440823, GLM jobs 3440717 and 3440822 (4 RTX Pro 6000s on gx35); the outputs are in `context/evidence/job-output/`.

- **The trial, both times:** ran to its end and was graded, reward 1.0 (the task's 11 tests pass). 21 and 14 minutes; 166 and 140 model requests, every one answered by the 4-bit GLM; 97% of the prompt tokens came from vLLM's cache.
- **B config:** every key of `b.json` comes back from `opencode debug config` with its value, both times.
- **Trial folder:** OpenCode's data folder (the database passes SQLite's integrity check and holds one frontier session) and the relay's record. There were no `-wal` and `-shm` files: OpenCode closed its database cleanly, and SQLite then folds the WAL into `opencode.db` and deletes both. The agent's end ran before the copy and found nothing left to kill.
- **Frontier output** (for ticket 05): 174 and 144 tool calls; no tool-call markup in any of the 75 and 72 text and reasoning parts; clean output; no step cut off at the output limit. `check_frontier_output.py` passes both times.
- **Failed 1, `check_b_config.py`'s agent end with processes left over** (both runs): its container had no `/logs/agent`, so the copy failed before the exercise showed anything. In a trial, Harbor's mounts make that folder. The check now makes it with one file in it, and checks that the file was copied out.
- **Failed 2, the wait in run 2 took a leftover address file for the new server.** `serve.sh` removes its address file when it stops by itself, but its cleanup has never run when Slurm ended a server job: no "servers stopped" line in jobs 3429442 and 3438352 (time limit), nor in 3440717 and 3440822 (scancel). So job 3440717's `glm.address` was still there. The new job came up on the same node and port, so the old address answered, 8 seconds before the new server had passed its smoke test. `check_b_trial.py` caught it (`answered-by-the-server-job`). The wait now takes `--job SERVER_JOB` and counts only the address file that job wrote (two new tests in `test_servers.py`). `check-b-trial.sh` passes the server job.
- **Still to do:** one more run with an `ALL OK` summary for the open boxes (the agent's end with leftovers, the wait, the check). Job 3440822's `glm.address` is probably still on disk, so that run should show the wait refusing it.
- **Not fixed here:** `serve.sh`'s cleanup when Slurm ends the job. That is the server job's side, and `serve.sh` has uncommitted changes from the ticket 05 work.

**2026-11-23, from ticket 05: `serve.sh`'s side of failure 2 is fixed.**
- Before starting a server, `serve.sh` now removes that server's address file, unless the job named in it still runs (tested with a fake `squeue`; `cluster.md`, "A job's cleanup when Slurm ends it").
- Together with the wait's `--job`, a leftover file is now refused twice over.
- For the next run: the new GLM job removes 3440822's leftover `glm.address` as it starts. So the wait shows a refusal only if the CPU job asks before the GLM job has started.
- Ticket 05 is done with the frontier check's result; its comment has the numbers.

**2026-11-24, done: the third GLM run ends with `ALL OK`.** CPU job 3451860, GLM job 3451859 (4 RTX Pro 6000s on gx31); the outputs are in `context/evidence/job-output/`.

- **The wait:** no address file at the first ask; 5.7 minutes later the server of job 3451859 answered, and the trial started 2 minutes after that. The leftover `glm.address` of job 3440822 didn't show up: `serve.sh` now removes, at its start, an address file whose job doesn't run any more. So the wait's refusal of a leftover file is shown only by `test_servers.py`, which is enough, since both sides now guard against it. `serve.sh`'s cleanup still doesn't run when Slurm ends the job (no "servers stopped" after the scancel).
- **The agent's end with processes left over:** before the copy, the forwarder and both `sleep`s were running; afterwards nothing but pid 1, which still answered, and the file the check put in `/logs/agent` was copied out.
- **The trial:** reward 1.0 (11 tests pass), 22.6 minutes, 190 model requests, all answered by the 4-bit GLM. The relay's record and OpenCode's data folder are in the trial folder; the database passes its integrity check and holds one frontier session.
- **Frontier output:** 194 tool calls, no tool-call markup in any of the 87 text and reasoning parts, clean output. That is three passing GLM sessions in all (174, 144 and 194 tool calls).
