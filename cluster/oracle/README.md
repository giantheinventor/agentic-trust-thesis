# Oracle check

Checks which of the 110 tasks can be graded reliably, before any agent touches them (`context/decisions.md`, "Task selection"). Each task gets 4 runs, each in a fresh sealed container:

| Run | What it does | Expected |
|---|---|---|
| `fix1`, `fix2`, `fix3` | Apply the official fix, then run the hidden tests | pass (reward 1) |
| `nofix` | Run the hidden tests with no change at all | fail (reward 0) |

A task is **kept** if all 3 fix runs pass and the no-fix run fails. `oracle-check.sh` uses the same scripts and the same order as Harbor's oracle agent and verifier: `/solution/solve.sh` first, then `/tests` is copied in and `/tests/test.sh` runs.

## Running it

It needs both setup jobs to be done: `setup/install-harbor.sh` for the task folders, and `setup/import-images.sh` for the images. Copy the `cluster/` folder over first (`setup/README.md`, step 0).

**Smoke test** on 2 tasks (8 runs, a few minutes). Their images are the first ones imported:

```
ssh cluster 'sbatch -A sci-group-swe-bench -p pot-hpi-cpu-batch -c 4 --mem=48G --time=01:00:00 -J oracle-smoke -o ~/job-output/oracle-smoke.txt --wrap "WORKERS=4 bash ~/agentic-trust/oracle/oracle-check.sh aallan__vera-662_interface agronholm__anyio-1121"'
```

**Full run** (440 runs, 8 at a time; probably 1–3 hours). Runs that already finished, for example in the smoke test, are skipped:

```
ssh cluster 'sbatch -A sci-group-swe-bench -p pot-hpi-cpu-batch -c 16 --mem=96G --time=08:00:00 -J oracle -o ~/job-output/oracle.txt --wrap "bash ~/agentic-trust/oracle/oracle-check.sh"'
```

To start it automatically once the image import has finished successfully, add `--dependency=afterok:<job id of the import>` after `sbatch`.

- **Memory:** each run holds an unpacked container in node RAM: 2.5–5 GB for most tasks, 8 GB for the three keras tasks. Its tests use more on top. So each run reserves its image's size plus the 8 GB its task declares (`task.toml`), and a run starts only while all reservations fit into `--mem` minus 4 GB. With `--mem=96G` that's about 8 runs at once, or 5 keras runs.
- **OOM kills:** if the job still runs out of memory, the kernel kills a process (an "OOM kill"). That could be any run's test, which would then fail for the wrong reason. So every run that was going at that moment is marked `OOM_KILL` instead of getting a result.
- **Resubmitting** is safe. Runs marked `CREATE_FAIL`, `START_FAIL` or `OOM_KILL` are retried; the summary says how many there are. A run that finished, or that hit the 3000 s test time limit, is kept as it is.

## Output

In `/sc/projects/sci-group/swe-bench/agentic-trust/oracle/`:

| File | Content |
|---|---|
| `tasks.tsv` | One line per task: `keep`, fix runs passed (`3/3`), reward without the fix, median test time, flags |
| `runs.tsv` | One line per run: status, reward, FAIL_TO_PASS and PASS_TO_PASS counts (total, passed, not found), how the test patch applied, timings, first error line |
| `runs/<task>/<run>/` | That run's logs: `agent/oracle.txt` (the fix), `verifier/test-stdout.txt`, `verifier/report.json`, `verifier/reward.txt` |

The job's output file ends with a summary: how many tasks are kept, which aren't and why, and every flag.

To copy the results to the laptop (`context/evidence/oracle/` and `context/evidence/oracle.txt`), where `tasks/select_tasks.py` reads them:

```
ssh cluster 'cd /sc/projects/sci-group/swe-bench/agentic-trust && tar -czf - oracle -C ~ oracle.txt' | tar -xzf - -C /path/to/agentic-trust/context/evidence/
```

**Flags** mark things worth a look, whether or not the task is kept:

| Flag | Meaning |
|---|---|
| `test-patch-fuzz` | `git apply` refused the test patch, and the fallback `patch --fuzz=5` applied it loosely |
| `test-patch-rejected` | Part of the test patch didn't apply at all |
| `flaky-with-fix` | 1 or 2 of the 3 fix runs passed |
| `fix-did-not-apply` | `solve.sh` exited with an error |
| `f2p-tests-not-found-with-fix` | Some FAIL_TO_PASS tests didn't show up in the pytest output |
| `nofix-f2p-tests-not-found` | Without the fix, the FAIL_TO_PASS tests never ran: the task fails, but not because its tests failed |
| `nofix-N-of-M-f2p-pass` | Without the fix, N of the M FAIL_TO_PASS tests already pass |
| `<run>:<status>` | A run didn't finish normally, for example `fix2:TEST_TIMEOUT`, or `fix2:OOM_KILL` (retried on resubmit) |
