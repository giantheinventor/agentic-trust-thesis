# 01: Ten reruns of the main run at high

**What to build:** Ten more runs of the main run on the frozen setup (`v1.0`), as the studies `main-2` to `main-11`, each with the main run's settings, reasoning effort `high` included. Then every task and variant has up to 11 runs. Each finished rerun is graded and copied to the laptop. Whether the analysis uses the reruns is decided later, if there is time. Until then the result is the plan's one trial per task and variant, in `main`.

**Blocked by:** None

**Status:** done (2026-12-19)

- [x] Every rerun has either run to its end or been stopped, and the ticket says which reruns are complete.
- [x] Each finished rerun is graded on the cluster and copied to the laptop (`trials/main-N`, `trials/regrade/main-N`).
- [x] The GPUs are freed once the last rerun has ended or the reruns are stopped.
- [x] Decided: whether the analysis uses the reruns. If it does: a dated note in `analysis-plan.md`, and the analysis averaging a task's runs in each variant. If not: they stay unused, or measure noise only.
- [x] `decisions.md` ("Setup", Runs; "Constants") says that the reruns replace the repeat at `max`.

**Read first:**

- `decisions.md`: "Setup" (the Runs row), "Constants" (the repeat at `max`), "Two Slurm jobs"
- `analysis-plan.md`: "Tests" (one trial per task and variant), "Other measures" (Noise) and the dated note of 2026-12-05
- `cluster/run/README.md`: "How it runs" (the job's end), "Commands"
- `cluster/regrade/README.md`: "Running it"

## Comments

**2026-12-10, the reruns queued.** Your choices:
- **More data at `high` is worth more than the repeat at `max`**, which `decisions.md` names for time left after the main runs. The repeat at `max` isn't run. Each rerun also gives every task a second P0 trial, the other extra `decisions.md` names.
- **10 reruns, queued as one chain.** Each rerun is its own study job, started only once the one before it has ended successfully (`afterok`). If time runs out, the chain is stopped and what has finished is used.
- **The reruns' analysis is decided later,** if there is time. No dated note in `analysis-plan.md` for now.

What ran before, all on `v1.0`: calibration rounds 1 and 2 (jobs 3724621 and 3724622, 120 of 120 trials each) and the main run (job 3724623, 2026-12-08 07:05 to 2026-12-09 01:51: 546 of 546 trials, 545 finished on their own, 1 time-out, no retries). After the main run, the first server chain (jobs 3719866 and 3724125) was cancelled. On 2026-12-10, `serve/server_jobs.py` submitted a new one, in the same command as the reruns (cluster session):

```
srun -A sci-group-swe-bench -p pot-hpi-cpu-interactive -n 1 -c 1 --mem=1G --time=00:10:00 python3 ~/agentic-trust/serve/server_jobs.py && S=$(/usr/bin/squeue --me -h -n at-serve -o %i --sort=i | head -1) && D=after:$S && for i in 2 3 4 5 6 7 8 9 10 11; do J=$(sbatch --parsable -A sci-group-swe-bench -p pot-hpi-cpu-batch -c 22 --mem=160G --time=7-00:00:00 --signal=B:USR1@600 --dependency=$D --mail-type=END,FAIL --mail-user=you@example.com -J at-study -o ~/job-output/at-study-%j.txt --wrap "exec bash ~/agentic-trust/run/run-study.sh main-$i --role main --at-once 10 --agent-timeout-multiplier 3") && echo "main-$i: job $J" && D=afterok:$J; done
```

The jobs it submitted:
- **Servers:** 3853749, with its limit set to run from 2026-12-10 15:37 to 2026-12-17 15:37, and next week's server job 3853750 queued behind it (`afterany`), to 2026-12-24 15:37. No maintenance was announced on the RTX Pro 6000 nodes.
- **Reruns:** `main-2` 3853751, `main-3` 3853752, `main-4` 3853753, `main-5` 3853754, `main-6` 3853755, `main-7` 3853756, `main-8` 3853757, `main-9` 3853758, `main-10` 3853759, `main-11` 3853760. `main-2` waits for 3853749 to start (`after`), and each later one for the one before it to end successfully (`afterok`).

**How long.** A rerun takes about 19 hours once the servers answer (the main run took 18 h 46 min). Ten take about 8 days, so the last one ends around Dec 18–19 at the earliest, plus however long the GPUs took to free up. The weekly server restart, at 3853749's limit on Dec 17, falls inside the chain: run `server_jobs.py` again after its end mail. The study pauses for the restart by itself.

**Why reruns help, measured on the calibration batch.** These numbers come from the relay's `frontier_total` and `subagent_total` in both rounds' `attempts.tsv`, on 20 tasks, so they are rough.
- **One trial's count varies a lot between runs.** The run-to-run spread of frontier context processed, on the log scale, is 0.29 (P4) to 0.69 (P1). That is a factor of about 1.3 to 2 between two runs of the same task and variant.
- **Almost all of a comparison's spread is noise.** Run-to-run noise is 98–100 % of the spread over tasks in every frontier comparison, and 82–100 % in the subagent comparisons. The spread itself is 0.57–0.82 in the frontier comparisons (the plan assumed 0.6) and 1.3–1.6 in the subagent ones.
- **So averaging runs narrows the intervals almost as far as it can.** The table gives the smallest drop in frontier context processed that a test finds 80 % of the time, with 91 tasks and Holm's first step over the nine tests (P0 vs B, with all five comparisons in brackets):

| Runs per task | Interval width | Smallest detectable drop |
|---|---|---|
| 1 (`main` alone) | 100 % | 25 % (19–27 %) |
| 2 | 71 % | 18 % (14–20 %) |
| 3 | 58 % | 15 % (12–16 %) |
| 5 | 45 % | 12 % (9–13 %) |
| 11 | 30 % | 8 % (6–9 %) |

The gain flattens: going from 6 runs to 11 narrows the intervals only by about another quarter. Each task's solved/unsolved outcome also becomes a solve rate, which helps the quality rule. The flips between the two calibration rounds weren't counted yet, because round 2's results were still being copied.

**Using reruns that have finished.** Each rerun has its own folder, `jobs/main-N`, which is final as soon as its job ends. It can be graded, copied and analysed while the later reruns run. A rerun that is stopped partway holds complete sets of all six variants for the tasks it reached, since a task's six variants run next to each other in the queue. The trials cut off by the stop count as infrastructure failures and have no result.

**To stop the chain** (cluster session, in this order):
1. The reruns that haven't started: `scancel -u $USER -n at-study -t PENDING`
2. The running rerun, which ends cleanly, keeping its trials' logs: `scancel --batch --signal=USR1 -u $USER -n at-study -t RUNNING`
3. The GPUs, the waiting server job first: `scancel -u $USER -n at-serve -t PENDING && scancel -u $USER -n at-serve`

**Grading and copying a finished rerun:** the same as for the main run. Run `regrade/regrade.sh` on `jobs/main-N`, writing to `regrade/main-N` (`cluster/regrade/README.md`, "Running it"). Then copy both folders with `rsync -a` into `trials/` and `trials/regrade/` on the laptop. A rerun is about 7 GB.

**If the analysis uses the reruns** (decided later):
- **The plan counts one trial per task and variant**, the first that counts, and says repeats only measure run-to-run noise (`analysis-plan.md`, "Tests"). The reason is that the tests were fixed before any data. Averaging the runs changes the frozen plan, so it needs a dated note. The cost: decided after the main results have been seen, the change can look like a choice made to fit them.
- **The analysis code stops on a second trial for a task and variant** (`cluster/analysis/README.md`, "The command"). It would have to average a task's runs in each variant, on the log scale, as the geometric-mean estimate does. If the chain was stopped, tasks would have different numbers of runs.
- **The noise tables** (`--calibration ROUND1 ROUND2`) already take any two runs of the main tasks: `analysis/noise.py` pairs the tasks both runs have.

**2026-12-13, decided: the analysis uses the reruns** (your choice), as averages over the repetitions of the experiment. The dated note is in `analysis-plan.md`; the change to the analysis code is ticket 02.

**2026-12-14, `main-2` to `main-5` are complete, graded, copied and measured.** `main-6` (job 3853755) has been running since 2026-12-13 19:01.

| Run | Study job | Ended | Time-outs | Memory cap hits | Grading job | Grading runs |
|---|---|---|---|---|---|---|
| `main-2` | 3853751 | 2026-12-11 10:30 | 2 | 1 | 3899440 | 1,267 |
| `main-3` | 3853752 | 2026-12-12 05:48 | 0 | 0 | 3899441 | 1,266 |
| `main-4` | 3853753 | 2026-12-13 00:27 | 4 | 2 | 3899442 | 1,291 |
| `main-5` | 3853754 | 2026-12-13 19:00 | 2 | 0 | 3899787 | 1,299 |

- **Each has all 546 trials,** 0 unrunnable. One attempt in `main-3` crashed (smolvm-172, P3, infrastructure) and finished on its retry. A rerun takes 18.5 to 19.3 h.
- **All grading runs ran.** `main-4`'s job ends with `PROBLEM` because of one trial, anyio-1134 P0: it hit the memory limit while its `implement` subagent was working, so that handover has no `after.diff` to grade. Nothing to grade again. The trial counts as not solved, like the other two ungraded cap hits (`main-4` anyio-1134 B, `main-2` meltano-9950 P4).
- **The copy is complete:** all 230,930 files of the four study folders have the size they have on the cluster.
- **Parser and measures** ran on the laptop (`trials/main-N/tables`, `trials/main-N/measures`, with `parser.log` and `measures.log`), on e3eab92. No trial fails the manipulation check. The parser finds 12 trials that disagree with the relay, always by one request that `opencode.db` doesn't have. In 11 of them it is the answer that a time-out or cap hit cut off. The twelfth is a finished trial, `main-4` toqito-1484 P0: the connection dropped during a subagent call, which was then sent again (14,143 tokens, 2 % of that subagent's context).

Two corrections to the comment of 2026-12-10:
- **A run is about 9 GB** in about 58,000 files, not 7 GB. Copying the files one by one is slow, since the cluster opens each of them (about 40 per second), and `rsync` hung twice. Packing a run into one file on a compute node first avoids both.
- **`server_jobs.py` doesn't have to run again after the restart on Dec 17,** unless a maintenance is announced. Server job 3853750 is already queued and lasts until about Dec 24, after the last rerun. Another run would only queue a third server job.

**2026-12-29, closed.** All ten reruns, `main-2` to `main-11`, ran to their end with all 546 trials, the last one on 2026-12-18 at 23:23. All are graded, copied and measured. The server job 3853750 was cancelled on 2026-12-19 at 11:43, which freed the GPUs.
