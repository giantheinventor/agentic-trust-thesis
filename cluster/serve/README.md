# Model servers

`serve.sh` is the GPU job that serves both models with vLLM 0.34.0, until the job ends:

| Server | Model (revision as downloaded) | GPUs |
|---|---|---|
| frontier | NVIDIA's 4-bit `nvidia/GLM-5.3-Flash-NVFP4` @ `1d007386…`, the study's frontier model (`decisions.md`, 2026-11-23); with `GLM_VARIANT=fp8` the official `zai-org/GLM-5.3-Flash` @ `46a050be…` | `GLM_GPUS` GPUs (tensor parallelism): 4 RTX Pro 6000s in the study |
| subagent | `Qwen/Qwen3.6-35B-A3B-FP8` @ `c653bba4…` | 1 GPU, unless `QWEN=0`. In the same job, or in a job of its own (`GLM_GPUS=0`) on any single GPU with native FP8, such as an RTX Pro 6000 |

What it does, in order:

1. Logs the driver and the GPUs Slurm gave the job. vLLM 0.34.0 needs driver 580 or newer. vLLM 0.32.0 gave noise for the 4-bit GLM on RTX Pro 6000s (jobs 3432541, 3437570), and 0.34.0 doesn't (job 3438345).
2. Unpacks the image into node RAM, one container per server. Each container gets only its own GPUs. The models come from the project share, read-only and offline. The containers use the cluster's normal Enroot config, not the sealed one for task containers: these are our own servers.
3. Waits until the servers answer (up to 75 minutes; the first start compiles kernels), and saves vLLM's startup lines on memory and attention. A server whose log stays silent for 10 minutes is stuck: the job prints where its processes are, stops it, waits until its GPUs are free, and starts it again, up to 2 more times (`RETRIES`). That's a safety net for the weekly restart. The hangs seen so far had a cause a restart on the same GPUs doesn't fix, and `LINK_FIX` covers them. The earlier tries' logs are kept as `glm-try1.log` and so on.
4. Runs `smoke_test.py` against each server:
   - the model answers "What is 17 + 25?" correctly; the job output shows the start of its reasoning and answer. If the answer is wrong, the output is garbled (broken kernels give noise without any error, job 3432541): the other checks are skipped, no address file is written, and the job stops (exit code 4);
   - the API key is required;
   - a tool call arrives as a tool call, not as text or inside the reasoning;
   - reasoning comes back separately, in the tool-call answer or the 17 + 25 one. GLM decides itself how long to think, and at reasoning effort high it often doesn't think at all before an easy tool call (job 3430471);
   - token counts include cached tokens;
   - the conversation continues after a tool result;
   - prefix caching works;
   - streaming works the way OpenCode reads it.
5. In a test job (`TEST=1`): runs `bench.py`, a rough throughput check at 1, 4, 8 and 16 requests at once, then stops the servers and ends the job by itself. Otherwise:
6. Writes each server's address file and keeps serving. When the job ends, or one of its servers dies, the job's servers stop, their address files are removed and everything in RAM is deleted. When Slurm ends the job (the time limit, `scancel`), this cleanup runs only if `serve.sh` is the job's main process, as in the study's server jobs (see "The study's server jobs" below). The other commands here run `bash serve.sh` without `exec`, so there Slurm's stop skips the cleanup. Then the node wipes `/dev/shm` anyway, and the next server job removes the address files.

## Settings

Set as environment variables in front of the command, for example `GLM_GPUS=2 QWEN=0 bash …/serve.sh`.

| Variable | Default | Meaning |
|---|---|---|
| `GLM_GPUS` | 4 | GPUs for GLM (tensor parallelism); 0 serves no GLM |
| `QWEN` | 1 | 0 serves GLM only |
| `REASONING_EFFORT` | high | GLM's reasoning effort (`decisions.md`; the model's own default is max) |
| `MAX_MODEL_LEN` | 262144 | longest conversation in tokens; OpenCode's `limit.context` must equal it |
| `GLM_GPU_UTIL`, `QWEN_GPU_UTIL` | 0.92, 0.90 | share of GPU memory vLLM may use |
| `MAX_NUM_SEQS` | 32 | requests a server works on at once |
| `MAX_BATCHED_TOKENS` | 32768 | large, so long prompts are split into fewer pieces |
| `IMAGE_TAG` | `v0.34.0-x86_64` | another imported image: `v0.32.0-x86_64`, or `v0.32.0-x86_64-cu129` for drivers older than 580 |
| `LINK_FIX` | 1 | the settings that get GLM past its startup hangs: sockets on loopback, NCCL without InfiniBand, vLLM's optional all-reduce paths off (`glm-check.sh` try `a2`), and NCCL's direct GPU-to-GPU link off (`NCCL_P2P_DISABLE=1`, ticket 13). The direct link between the two GPUs behind one PCIe switch hangs on gx35. Without it, GLM was faster under load, not slower (see "Commands"). 0 leaves them all out |
| `TEST` | 0 | 1: smoke test and throughput check, then the job ends by itself (no address files) |
| `RETRIES` | 2 | how often a server that gets stuck while starting is started again within the job; 0 stops the job at the first hang (`glm-check.sh` and `glm-rtx-check.sh` count their tries themselves) |

Fixed in the script:
- Sampling, pinned on the server: GLM `temperature 1.0, top_p 0.95`; Qwen `temperature 1.0, top_p 0.95, top_k 20, min_p 0, presence_penalty 0`. These are each model's own `generation_config.json`, confirmed 2026-11-24 (`decisions.md`, "Constants", has them next to the model cards' recommendations).
- Qwen's `preserve_thinking` is on.
- The parsers: `glm47` for GLM; `qwen3` and `qwen3_coder` for Qwen.
- FP8 KV cache for GLM (on RTX Pro 6000s `fp8_ds_mla`, the only layout vLLM's attention for GLM takes there), prefix caching on, MTP off.
- `--language-model-only`, which skips the vision part of both models.
- vLLM gets the downloaded snapshot folder directly (`/hf/hub/models--…/snapshots/<revision>`), with `--served-model-name` for the usual model name. A lookup by name and revision failed offline with the image's older Hugging Face library (`technical-notes.md`).

## Output

In `/sc/projects/sci-group/swe-bench/agentic-trust/serve/`:

| File | Content |
|---|---|
| `<job id>/gpus.txt` | `nvidia-smi` at the start: driver, GPUs |
| `<job id>/commands.txt` | the exact `vllm serve` command of each server (the key isn't in it) |
| `<job id>/glm.log`, `qwen.log` | each server's full log |
| `<job id>/startup.txt` | vLLM's lines on KV cache size, maximum concurrency, block size and attention backend |
| `<job id>/smoke-glm.txt`, `smoke-qwen.txt` | the smoke test, one PASS or FAIL line per check |
| `<job id>/bench-glm.txt`, `bench-qwen.txt` | test jobs only: output tokens per second in total, time to first token and speed per request, at 1, 4, 8 and 16 requests at once |
| `<job id>/end.txt` | written by the cleanup: why the job stopped (for example "USR1 from Slurm: the time limit is 5 minutes away"), when the address files went, and when the servers had stopped |
| `glm.address`, `qwen.address` | one per server: `JOB`, `NODE`, `URL`, `MODEL`, `GPU`, `IMAGE`, `SMOKE_TEST`, `SINCE` as `KEY=VALUE` lines, written once the server passed its smoke test. The CPU job finds both servers whether they run in one job or two. The cleanup removes the file. When the cleanup doesn't run (see step 6, or a crash), the file stays behind: the next server job removes it before its servers start (job 3440717's was found by job 3440823), and the CPU side doesn't count it, because its job no longer runs (`backend/servers.py`) |

The API key is in `~/.config/agentic-trust/vllm-api-key`, made on the first run and readable only by you. vLLM gets it as an environment variable, so it doesn't show up in the node's process list.

## The study's server jobs

`server_jobs.py` submits the server jobs of the pilot and the main runs (ticket 13). Copy the `cluster/` folder over first (on the laptop, `at-push`, or see `setup/README.md`, step 0). Python isn't allowed on the login node, so `srun` runs the script in a short interactive CPU job and comes back when it's done. `-n 1` matters: the cluster hands out whole cores (2 CPUs), and without it `srun` ran the script once per CPU, twice at the same moment. The script also ignores every `srun` task but the first. In the cluster session:

```
srun -A sci-group-swe-bench -p pot-hpi-cpu-interactive -n 1 -c 1 --mem=1G --time=00:10:00 python3 ~/agentic-trust/serve/server_jobs.py
```

Each time you run it, it:
- **Keeps two server jobs in the queue:** the one serving now (or waiting for its GPUs), and next week's, queued after it with `--dependency=afterany`. That job starts once the one before it has ended, however it ended. The script submits whatever is missing, so with both there, it submits nothing.
- **Gives each job** `serve.sh` with its defaults: the 4-bit GLM on 4 RTX Pro 6000s and Qwen on a fifth GPU of the same node (`decisions.md`, "Hardware"), `-c 12 --mem=480G` as in job 3440367, up to 7 days. The job name is `at-serve`, and the output goes to `~/job-output/at-serve-<job>.txt`.
- **Turns job-end mail on,** to you@example.com (`--mail-type=END,FAIL`). The cluster sends no mail without `--mail-user`.
- **Keeps every time limit out of maintenance.** Slurm starts no job whose time limit reaches into a maintenance on its node: such a job waits until the maintenance is over. So:
  - each limit ends an hour before the next maintenance on the RTX Pro 6000 nodes in `scontrol show reservation`, on any of them, since which node a job gets isn't known in advance. A reservation counts as maintenance if it has Slurm's `MAINT` flag or "maint" in its name;
  - with less than a day left before one, the job waits until it's over;
  - for a maintenance announced later, the next run lowers the limits of the jobs already queued or running (`scontrol update`). You can lower your own jobs' limits, but not raise them.
- **Makes the cleanup run at the time limit.** Slurm sends `serve.sh` the signal USR1 5 minutes before the limit (`--signal=B:USR1@300`). `serve.sh` then removes its address files, stops its servers and ends the job itself. For this, the job runs `exec bash serve.sh`: `exec` makes `serve.sh` the job's main process, in place of the little shell script `--wrap` writes. Without it, USR1 would reach only that shell script, which it ends at once. The cleanup also runs on `scancel` (TERM). Without `exec`, it never ran at the time limit or on `scancel` (jobs 3429442, 3438352, 3440717, 3440822, 3451859), probably for the same reason (`cluster.md`). With `exec`, the check below passes for both (jobs 3455377 and 3455379, ticket 13). `serve/<job>/end.txt` records why the job stopped.
- **Prints** the maintenance it found, each job with its limit and when it should start and end, and the dependency for the CPU job: `--dependency=after:<the first job>`, so the CPU job becomes eligible once that job starts.

`--dry-run` at the end of the command shows the same but submits and changes nothing. The jobs it submits don't get the interactive job's Slurm variables (`SLURM_*`), so they run as if submitted from the login node.

**When to run it:**
- once, to start the servers;
- every week, after the job-end mail: next week's job has started by then, and the one after it gets queued. A queued job's limit assumes it starts within an hour of the job before it ending. If it waits longer and would then reach into a maintenance, Slurm holds it until the maintenance is over. This run plans its limit again from the time it starts;
- whenever a maintenance is announced (#sc-announce).

**The CPU side** (`backend/servers.py`) finds the servers by their address files alone, whichever server job wrote them, so it follows the chain across the restarts. An address file whose job no longer runs (`squeue`) doesn't count. That covers a job that died without its cleanup.

**The check (ticket 13).** In the cluster session:

```
srun -A sci-group-swe-bench -p pot-hpi-cpu-interactive -n 1 -c 1 --mem=1G --time=00:10:00 python3 ~/agentic-trust/serve/server_jobs.py --check
```

- It submits two short server jobs (`at-serve-check`, 25 minutes each), the second queued after the first, otherwise exactly as above, job-end mail included.
- It also submits a CPU job (`backend/tests/check-server-jobs.sh`) that starts once the first server job does. Its checks:
  - both servers answer `/v1/models` from the CPU node;
  - no time limit reaches into a maintenance: neither check job's, nor those the study's jobs would get if submitted now;
  - 5 minutes before its time limit, the first job removes its address files itself, the CPU side counts its servers as gone, and its `end.txt` says USR1;
  - the follow-up writes new address files, and the CPU side finds its servers answering;
  - after `scancel`, the follow-up removes its address files too, and its `end.txt` says TERM.
- It refuses while any other GPU job of yours is queued or running. Every server job writes the same address files, so two serving at once break each other's trials. Job 3454164 of the first check was queued next to ticket 11's server job (2026-11-24). To queue it behind such a job, add `--after <that job>`: the check's first server job then starts once that job has ended (`afterany`). `--after` works the same for the study's first job.
- The whole check takes about 45 minutes, with 5 GPUs held twice for about 20 minutes. Its output is `~/job-output/server-jobs-check-<job>.txt` and ends with `=== ALL CHECKS PASSED`. You should also get two mails: the first job COMPLETED, the second CANCELLED.

## Commands

Copy the `cluster/` folder over first (on the laptop, see `setup/README.md`, step 0).

**Once: import the vLLM images** (CPU job, about 30 min, about 50 GB on the share). Then the **GLM test on 2 GPUs**, GLM only, which starts by itself once the import has worked. In the cluster session:

```
J=$(sbatch --parsable -A sci-group-swe-bench -p pot-hpi-cpu-batch -c 8 --mem=100G --time=02:00:00 -J vllm-import -o ~/job-output/import-vllm.txt --wrap "bash ~/agentic-trust/setup/import-vllm.sh") && echo "import job $J" && sbatch -A sci-group-swe-bench -p pot-hpi-gpu-batch -N 1 --gpus=b200:2 -c 24 --mem=384G --time=01:00:00 -J glm-test -o ~/job-output/glm-test-%j.txt --dependency=afterok:$J --wrap "TEST=1 GLM_GPUS=2 QWEN=0 GLM_GPU_UTIL=0.95 bash ~/agentic-trust/serve/serve.sh"
```

**GLM check on 2 B200s** (`glm-check.sh`, ticket 05). The first GLM test (job 3429442) hung while vLLM linked the two GPUs, and nothing else ran in its hour. This job tries up to four times, each time with one more workaround switched on:
- it stops a try once its log has been silent for 8 minutes (a healthy start is never silent for more than a minute);
- it stops at the first try where GLM starts, then runs the smoke test and, unless the output is garbled, the throughput check;
- if GLM starts but has no GPU memory left for the KV cache, it tries once more with GPU memory share 0.97 and prefill chunks of 16,384 tokens;
- once the FP8 model has got past the hang, it runs the 4-bit model with the same settings (try `n`), if it's downloaded and at least 25 minutes are left. So both versions are measured on the same GPUs.

Typical length is about 50 minutes; the worst case is about 90. In the cluster session:

```
sbatch -A sci-group-swe-bench -p pot-hpi-gpu-batch -N 1 --gpus=b200:2 -c 24 --mem=384G --time=02:00:00 -J glm-check -o ~/job-output/glm-check-%j.txt --wrap "bash ~/agentic-trust/serve/glm-check.sh"
```

The job output ends with two lines, `=== RESULT FP8:` and `=== RESULT NVFP4:`. Each try has its own folder, `serve/<job id>-a1/`, `-a2/`, …, `-n/`. When a try gets stuck, the output also shows where each of vLLM's processes was waiting, and NCCL's last lines.

Job 3430471 (2026-11-21) settled it: try `a1` hung again, and try `a2` started both versions. Both answer correctly (`technical-notes.md`).

**The 4-bit GLM on 4 RTX Pro 6000s** (`GLM_VARIANT=nvfp4`: `nvidia/GLM-5.3-Flash-NVFP4`, 190 GiB, served under that name with the official chat template). The 8-bit version doesn't fit there (job 3429843). In the cluster session, this downloads the model first (a CPU job) and starts the test once the download has worked:

```
J=$(sbatch --parsable -A sci-group-swe-bench -p pot-hpi-cpu-batch -c 4 --mem=16G --time=12:00:00 -J nvfp4-download -o ~/job-output/download-nvfp4.txt --wrap "ONLY=nvidia/GLM-5.3-Flash-NVFP4 bash ~/agentic-trust/setup/download-models.sh") && echo "download job $J" && sbatch -A sci-group-swe-bench -p pot-hpi-gpu-batch -N 1 --gpus=rtx_pro_6000:4 -c 8 --mem=384G --time=01:00:00 -J glm4-rtx-test -o ~/job-output/glm4-rtx-test-%j.txt --dependency=afterok:$J --wrap "TEST=1 GLM_VARIANT=nvfp4 GLM_GPUS=4 QWEN=0 bash ~/agentic-trust/serve/serve.sh"
```

Both RTX runs with vLLM 0.32.0 started and fit, but the output was noise: only "!", token 0, which is what comes out when the computation gives invalid numbers. That happened with vLLM's own kernels (job 3432541) and with Marlin for the experts and for all 4-bit layers (job 3437570; `technical-notes.md`). vLLM 0.34.0 has two fixes for exactly this kind of NaN output on this GPU family, so **`glm-rtx-check.sh`** now tries, one after another, until GLM answers correctly:
- `n34`: vLLM 0.34.0, its own kernel choice;
- `n34m`: vLLM 0.34.0, the experts on Marlin (`--moe-backend marlin`);
- `e32`: vLLM 0.32.0 in eager mode (`--enforce-eager`, Marlin for all 4-bit layers). This is only a diagnosis, since eager mode is about 5 times slower: it shows whether the bug is in what vLLM compiles or in a kernel.

Every try uses the settings of `glm-check.sh` try `a2`, which got GLM past the startup hang. Without them, job 3433852 hung before GLM answered at all.

The check needs the vLLM 0.34.0 image (`setup/import-vllm.sh` imports it next to the 0.32.0 ones and skips those). In the cluster session, this imports it first (a CPU job, about 30 min) and starts the check once the import has worked:

```
J=$(sbatch --parsable -A sci-group-swe-bench -p pot-hpi-cpu-batch -c 8 --mem=100G --time=02:00:00 -J vllm-import -o ~/job-output/import-vllm-034.txt --wrap "bash ~/agentic-trust/setup/import-vllm.sh") && echo "import job $J" && sbatch -A sci-group-swe-bench -p pot-hpi-gpu-batch -N 1 --gpus=rtx_pro_6000:4 -c 8 --mem=384G --time=01:30:00 -J glm4-rtx-check -o ~/job-output/glm4-rtx-check-%j.txt --dependency=afterok:$J --wrap "bash ~/agentic-trust/serve/glm-rtx-check.sh"
```

A garbled try stops about a minute after GLM answers (about 5 minutes per try). The first try that answers correctly runs the whole smoke test and the throughput check (about 15 more minutes, longer in eager mode). The job output ends with `=== RESULT:`. Each try has its own folder, `serve/<job id>-n34/`, `-n34m/`, `-e32/`.

Job 3438345 (2026-11-22) settled it: the first try, `n34`, answered correctly and passed the whole smoke test (`technical-notes.md`). `serve.sh` now uses vLLM 0.34.0 and try `a2`'s settings by default, so the plain commands below need neither.

**The 8-bit GLM on 8 RTX Pro 6000s** (a whole node; Qwen then runs in its own job). One user runs exactly this in production (vllm#53963, `technical-notes.md`). It's a plain test run of `serve.sh`, whose defaults are now vLLM 0.34.0 and the `a2` settings; `NCCL_DEBUG=INFO` puts NCCL's own log lines into `glm.log`, in case it hangs. In the cluster session:

```
sbatch -A sci-group-swe-bench -p pot-hpi-gpu-batch -N 1 --gpus=rtx_pro_6000:8 -c 16 --mem=512G --time=01:00:00 -J glm8-rtx-test -o ~/job-output/glm8-rtx-test-%j.txt --wrap "TEST=1 QWEN=0 GLM_VARIANT=fp8 GLM_GPUS=8 EXTRA_ENV=NCCL_DEBUG=INFO bash ~/agentic-trust/serve/serve.sh"
```

Job 3438346 (2026-11-23) hung at startup, in NCCL's setup for the 8 GPUs (`technical-notes.md`). 4 GPUs hang there too, whenever they include two GPUs behind one PCIe switch, because NCCL's direct link between them hangs (jobs 3454266, 3455237, 3455309). `serve.sh` now switches that link off (`LINK_FIX`).

**GLM with NCCL's GPU-to-GPU transfers off** (`NCCL_P2P_DISABLE=1`: data between the GPUs goes through host memory). This setting got 8 RTX PRO 6000 Server Edition GPUs past the same hang [for another user](https://discuss.vllm.ai/t/vllm-hangs-during-worker-initialization-on-blackwell-pcie-gpus-unless-disable-custom-all-reduce-is-used/2540). It probably costs speed. This test job measures how much, against job 3438345 (GLM alone on 4 GPUs, the same throughput check). In the cluster session:

```
sbatch -A sci-group-swe-bench -p pot-hpi-gpu-batch -N 1 --gpus=rtx_pro_6000:4 -c 8 --mem=384G --time=01:00:00 -J glm-p2p-off -o ~/job-output/glm-p2p-off-%j.txt --wrap "TEST=1 QWEN=0 EXTRA_ENV=NCCL_P2P_DISABLE=1 bash ~/agentic-trust/serve/serve.sh"
```

A test job writes no address files, so it can run next to other server jobs.

Job 3455310 (2026-11-24, gx35) ran it on exactly the two GPUs whose direct link hangs. GLM started in 2 min and passed the smoke test, and it was faster than with the direct link (job 3438345). In tokens/s per request at 1 / 4 / 8 / 16 at once: 93.6 / 66.5 / 47.7 / 30.5, against 85.6 / 63.4 / 38.6 / 13.3. In total output tokens/s: 82 / 201 / 274 / 339, against 72 / 176 / 211 / 171. So `NCCL_P2P_DISABLE=1` is now part of `LINK_FIX`, and this command is only needed again for a comparison.

**Which GPU pairs can't talk directly** (`p2p-check.sh`, ticket 13). Both of GLM's hangs on gx35 had the same 4 GPUs (jobs 3454266, 3455237), while other sets on that node started fine (`technical-notes.md`). This job, pinned to the node, tests the GPUs it gets inside the vLLM image (the same torch and NCCL as vLLM):
- a direct copy of 1 GiB between every pair of GPUs, in both directions;
- NCCL's setup and one all-reduce for every set of 4 GPUs, three ways: as torch does it, with `NCCL_CUMEM_ENABLE=0`, and with `NCCL_P2P_DISABLE=1`;
- each test with a time limit, so a hang shows up as HUNG instead of blocking the job.

It also prints each GPU's bus id and IOMMU group, and what `nvidia-smi topo` reports about the links. About 15 minutes. In the cluster session:

```
sbatch -A sci-group-swe-bench -p pot-hpi-gpu-batch -N 1 -w gx35 --gpus=rtx_pro_6000:5 -c 8 --mem=96G --time=00:45:00 -J p2p-check -o ~/job-output/p2p-check-%j.txt --wrap "bash ~/agentic-trust/serve/p2p-check.sh"
```

The job output ends with `=== SUMMARY`: every test that didn't pass, then how many did. Each test's own log is in `serve/<job id>-p2p/`.

**Both servers in one job on one RTX node:** the 4-bit GLM on 4 RTX Pro 6000s and Qwen on a fifth GPU (`decisions.md`, "Hardware"). Both start together, but the job waits until 5 GPUs on one node are free at the same time. As a test job (smoke test and throughput check for both, then it ends by itself, about 15 minutes; job 3440367 passed):

```
sbatch -A sci-group-swe-bench -p pot-hpi-gpu-batch -N 1 --gpus=rtx_pro_6000:5 -c 12 --mem=480G --time=01:00:00 -J serve-rtx-test -o ~/job-output/serve-rtx-test-%j.txt --wrap "TEST=1 GLM_VARIANT=nvfp4 GLM_GPUS=4 bash ~/agentic-trust/serve/serve.sh"
```

On B200s it was 4+1 with `--gpus=b200:5`, or 2+1 with `GLM_GPUS=2` and `--gpus=b200:3`; the B200s are no longer available to you (2026-11-22).

**Qwen alone on an RTX Pro 6000** (a short check of the whole server path on a GPU that's easier to get than a B200):

```
sbatch -A sci-group-swe-bench -p pot-hpi-gpu-batch -N 1 --gpus=rtx_pro_6000:1 -c 4 --mem=96G --time=00:45:00 -J qwen-test -o ~/job-output/qwen-test-%j.txt --wrap "TEST=1 GLM_GPUS=0 bash ~/agentic-trust/serve/serve.sh"
```

**Or each server in its own job.** Qwen runs on one GPU, which doesn't have to be a B200 on gx24. Submit it with `--dependency=after:<GLM job>` so it only starts once GLM is running and doesn't sit idle. Trials only start once both address files exist. Keep Qwen on the same GPU type for the whole study (`cluster.md`, "Weekly restarts").

- **Test jobs end by themselves** once the smoke test and throughput check are done, so they hold the GPUs only for startup plus about 10 minutes. Priority (fair-share) only counts the time a job actually runs, not its limit. A tight `--time` still helps, because Slurm can then fit the job into shorter gaps (wiki `SLURM/Scheduling-and-Priorities.md`).
- GPU jobs must go to `pot-hpi-gpu-batch`. `pot-hpi-gpu-shortrun` accepts only interactive jobs (`cluster.md`).
- `/usr/bin/squeue --me --start` shows when Slurm expects a waiting job to start.
- `tail -n 60 ~/job-output/glm-test-*.txt` shows progress. The job is ready when it prints `SERVING`. Before that come the GPUs and driver, the startup lines and the smoke test.

**What the 2-GPU test answers:** whether GLM fits on 2 B200 at all, and with how much room. Look for these lines in `startup.txt`:
- `GPU KV cache size: N tokens`;
- `Maximum concurrency for 262,144 tokens per request: X`.

16 trials at once need roughly 2 million tokens of KV cache. If GLM doesn't fit, its log ends with an out-of-memory or "not enough KV cache" error, and the job stops by itself.
