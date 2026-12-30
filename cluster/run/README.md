# The study's CPU job

Runs a set of tasks in a set of variants, one Harbor trial each, and everything that holds across trials (ticket 21): the queue, retries, stop reasons, the job's memory guard, and waiting for the model servers. The rules are in `context/decisions.md` ("Scheduling", "Two Slurm jobs", "Limits", "Stop reasons and retries"); this folder is how they are kept.

It starts Harbor's trials itself (`Trial.create`, `trial.run`), not through `harbor run`. Harbor's own queue deletes a failed attempt's folder before it retries (`trial/queue.py`), and with it the attempt's tokens. It also can't keep a task's variants together, pause while a server is down, or go on in a later job.

## The parts

| File | What it does |
|---|---|
| `study.py` | the program: sets each trial up as `harbor run` would (checked against ticket 16's P4 trial), and puts the parts together |
| `queue.py` | which trial starts next, and when one is retried |
| `gate.py`, `window.py` | whether a trial may start now |
| `attempt.py` | one attempt from its start to its end; stops it when it has to |
| `stop_reason.py` | why an attempt ended, from its trial folder |
| `ending.py` | how the frontier agent's run ended, from its last answer in `opencode.db` (the long-session check asks it too) |
| `ledger.py` | what is kept of every attempt, and where |
| `guard.py`, `node.py` | the job's memory and `/dev/shm` |

## How it runs

**The queue.** The tasks come in their seeded order (`tasks/task-list.tsv`), each task's six variants next to each other, in an order shuffled anew for every task (by a hash, as in `tasks/select_tasks.py`). The first trials start together, and whenever one ends, the first waiting trial takes its place. "All six variants start together" therefore means next to each other in the queue: with one place free at a time, one starts at a time.

**A retry** of an infrastructure failure takes the trial's old place in the queue, so it comes before any trial that hasn't started. After 2 retries the trial is unrunnable. A trial still running when the CPU job ends counts as an infrastructure failure too. A place is free only once the last trial's container is gone.

**Starting waits** while one of these holds, and is asked again every 30 s (the job's output says which):

- a server doesn't answer: no address file, one whose Slurm job no longer runs, or no answer to a request of one token. The model list alone isn't enough: a server whose engine hangs still gives it;
- a restart is near: the servers' Slurm job (5 minutes before its limit, when `serve.sh` stops its servers) or this job (10 minutes before its limit) ends within one maximum trial length. That is the sum of the trial's limits: start, agent setup, agent time limit, grading. Slurm is asked each time, since a limit can be lowered;
- a new trial would bring the job over 90 % of its memory, or `/dev/shm` under 5 GB free. It counts with 9 GiB (the most a kept task's files took was 8.8), and so does every trial that is still starting: their images are being unpacked, and the memory isn't used yet;
- the bundle on the share isn't as built (ticket 29), for instance while `setup/build-bundle.sh` runs. The job's own copy is made here, before the first trial.

**A server goes down.** The relay writes it into its record, and the attempt is stopped within 2 s and retried. A trial that asked nothing of that server meanwhile goes on (your choice, 2026-11-30). A server that sends no byte of an answer for 25 minutes counts as down too (`backend/relay.py`, `SILENT_SEC`), just before OpenCode's own 30. If the agent's time limit comes before that, 10 minutes without a byte are enough: the trial is then an infrastructure failure, not a time-out.

**Five failures in a row before any agent ran** stop the study: with the share gone, say, every start would fail within seconds, and the whole queue would be unrunnable. The job ends once the running trials have, and the same command goes on from there. The price: one task whose image is broken stops it too.

**The job's end.** On Slurm's USR1, 10 minutes before the limit, the program stops what still runs, copies its logs out and labels it. To end the job early, send it the same signal (`scancel --batch --signal=USR1 <job>`). A plain `scancel` also stops the relays and the containers' own processes, and kills everything after 30 s, so logs may be missing. A job that dies leaves attempts without a stop reason; the next job finds them and counts them as interrupted.

## Stop reasons

| Stop reason | Detail | When |
|---|---|---|
| finished | `own end` | the agent closed with text |
| | `empty answer` | the last answer had neither text nor a tool call, and OpenCode ended the run (your choice, 2026-11-30: finished, but named) |
| time-out | `agent time limit` | Harbor's `AgentTimeoutError`, and the trial was graded |
| cap hit | `disk`, `memory` | `cap_hit` in `limits.json`, whatever error it left |
| | `step cap` | the frontier agent's last request carried OpenCode's "maximum steps reached" |
| | `output cap` | the last answer was cut off at the output limit (your choice, 2026-11-30) |
| | `job memory guard` | the guard stopped it, and it used more than its task declares, memory plus storage |
| infrastructure | `bundle changed: …` | `changed` in `bundle.json` lists something, whatever the error (ticket 29). Also a graded trial whose `bundle.json` doesn't say |
| | `server down: …` | a chat request found its server down, however the attempt went on |
| | `server silent: …` | at the agent's time limit, a request was open and its server had sent nothing for 10 minutes |
| | `server error: …` | an error the server reported itself (a 5xx, or an error event in a stream) ended a session, the frontier agent's or a subagent's. One that a retry got over changes nothing |
| | `job memory guard`, `/dev/shm nearly full` | the guard stopped it |
| | `the CPU job ended`, `… died with it running` | |
| | `<error>: …` | any other error, by name: the start, the self-check, OpenCode ending with an error, grading that didn't run, was killed for memory or ran into its own time limit (your choice, 2026-11-30: all of these are retried) |
| | `grading killed for memory before a test ran` | `no_test_ran` in `grading/hidden-tests.json` (ticket 32), and a kill in `limits.json` since grading began. Any other "no test ran" is finished and unresolved |
| | `not graded …` | no reward, and no error that says why. After the agent's time limit, Harbor keeps only that error |
| | `no opencode.db`, `opencode.db can't be read …` | the trial can't be measured. Harbor only logs it when copying the agent's logs out fails. A row of it whose data can't be read counts too, whoever's session it was: the trial-folder module leaves it out and can't say whose it was, and the frontier agent's last answer may be in it (your choice, 2026-12-06, deepening/04) |
| | `its end couldn't be recorded` | the share was full, say. It's recorded when the trial's next attempt begins |

Checked against the 21 real trials copied to the laptop: all `finished: own end`, but for rapid-mlx (`empty answer`) and toqito (`output cap`) at both efforts, as ticket 14 found.

## What is kept

Below `…/agentic-trust/jobs/<name>/`. The trial folders' layout, the names of their files and of `trials/` and `interrupted/`, and every read of them are the trial-folder module's (`trial_folder/README.md`). Once an attempt has ended, its stop reason and its row in the ledger read its folder through one `TrialFolder`, so that each file is read once; only `attempt.py`'s watch of the relay's record while the trial runs reads that file on its own, as it grows.

- `trials/<task>__<variant>/`: the attempt that counts, or the one running;
- `interrupted/<task>__<variant>__<n>/`: attempt n, each infrastructure failure, with all its logs. The parser is run on `trials/` alone, so none is counted there;
- `attempts.tsv`: one row per attempt, with its stop reason, its time, and both agents' tokens from the relay's record, which is there however the attempt ended. A session is a subagent's when any of its requests names the session that started it, and then all its requests count for the subagent: its compactions name none (ticket 36). `failed_limit_checks` says how often a trial's disk or memory couldn't be measured: with many, it ran without that limit. Each folder has its row as `stop.json`, and `started.json` from its start;
- `container.tar.gz` in each attempt's folder, in the pilot only (the pilot's tasks, `--role pilot`; kept in `study.json` as `archive`): its container, saved before it was deleted (`backend/README.md`, "The pilot's container archive"). An attempt the guard stopped has none (your choice, 2026-12-06): the guard needs its RAM back at once. About 1.5 GB each: leave them out when copying trial folders to the laptop (`--exclude container.tar.gz`);
- `guard-<job>.json`: the most memory the job used, the least free space in `/dev/shm`, the slowest check, the longest time between two (anything that held the program up shows there), and every stop;
- `study.json`: the tasks, variants, model and time limit. A later job with other ones is refused. `running-job`: the job that runs it, so that no second one does at the same time.

A trial that filled `/logs/agent` up to its disk limit (32 GB) has all of it copied here. At the share's 1.2 s per GB (storage benchmark, job 3292693) that takes under a minute, so nothing is cut.

## The guard

Every 2 s. The job's memory is the kernel's count for the whole job (its cgroup), without what the kernel takes back by itself before it kills anything (cached files and caches of its own). Files in node RAM count. A trial's share is its container's folder, its bundle copy and its relay's folder, its processes' memory, the files in its other file systems in RAM (`/dev`), and deleted files its processes still hold open. A file in RAM that a process has mapped, such as a library, counts in part twice.

After a stop, the next trial is stopped only once the first has gone, or after 30 s: its processes are killed at once, but its files stay in RAM until its logs are copied out. In the pilot, a trial the guard stops isn't archived, and an archive being written when the guard picks its trial is stopped (`free_ram`, `RunningAttempt.stop`): the archive takes about as long as the guard waits.

## Commands

**The check (ticket 21).** One CPU job, no GPU and no server job: the model servers are a stand-in (`tests/stand_in.py`), with address files of its own in node RAM. `tests/check_study.py` lists what it checks; since ticket 24 also the pilot's container archives (kept or dropped per attempt, two of them read whole). It takes about 17 minutes, a few more with the archives. Passed in job 3487721 (2026-12-01, cx16), on main in job 3492451 (2026-12-02, cx16), with the trial-folder module in job 3690386 (2026-12-06, cx22; deepening/04), and with the pilot's container archives in job 3719990 (2026-12-06, cx08; ticket 24, 33–40 s per archive): `ALL OK`. Copy the `cluster/` folder over first (laptop Terminal):

```
rsync -a /path/to/agentic-trust/cluster/ cluster:~/agentic-trust/ --exclude .venv --exclude __pycache__
```

Then in the cluster session:

```
sbatch -A sci-group-swe-bench -p pot-hpi-cpu-batch -c 14 --mem=80G --time=02:00:00 -J study-check -o ~/job-output/study-check-%j.txt --wrap "bash ~/agentic-trust/run/tests/check-study.sh"
```

It ends with `=== SUMMARY` and `ALL OK`. The trial folders go to `…/checks/study/<job id>/`.

**A study.** `-c` is 2 per trial at once, plus 2. `--signal` and `exec` make the job's end clean: Slurm's warning reaches the program itself. The pilot runs 10 at once (your choice, 2026-12-06, the number the main runs are planned with), with `--mem=160G`, so the guard acts at 144 GiB. The real trials so far took about 4.5 GiB each (spack's P2–P4 trials, job 3491678: up to 3.5 GB of files and 1.1 GB of processes), plus 0.33 for the bundle copy: 10 of them and the margin of one trial's full caps (48 GiB) come to about 100 GiB. The most any kept task took in the oracle check was 8.8 GiB of files and 2.5 of memory (job 3486686, keras and qcodes, not pilot tasks); 10 trials that size would leave the margin about 30 GiB. The pilot's job peaked at 45 GiB, one trial at 6.4 GiB (job 3719991), and the main runs keep 10 at once with `-c 22 --mem=160G` (your choice, 2026-12-07, ticket 24; `decisions.md`, "Two Slurm jobs"). With N trials at once:

```
sbatch -A sci-group-swe-bench -p pot-hpi-cpu-batch -c <2N+2> --mem=<M>G --time=7-00:00:00 --signal=B:USR1@600 --dependency=after:<server job> --mail-type=END,FAIL --mail-user=you@example.com -J at-study -o ~/job-output/at-study-%j.txt --wrap "exec bash ~/agentic-trust/run/run-study.sh pilot --role pilot --at-once <N> --agent-timeout-multiplier 3"
```

Submitting the same command again goes on where it ended. `--first 20` gives the calibration batch's tasks (all six variants; your choice, 2026-12-03), under a name of its own for each of its two rounds.

**The pilot** (ticket 24), in one line in the cluster session, once `cluster/` is copied over: the study's server chain (`serve/README.md`, "The study's server jobs"), the bundle, the check above, and the pilot, which starts only once the check has passed (`afterok`) and the first server job has started (`after`). If the check fails, the pilot stays pending ("DependencyNeverSatisfied"): `scancel` it.

```
srun -A sci-group-swe-bench -p pot-hpi-cpu-interactive -n 1 -c 1 --mem=1G --time=00:10:00 python3 ~/agentic-trust/serve/server_jobs.py && B=$(sbatch --parsable -A sci-group-swe-bench -p pot-hpi-cpu-batch -c 1 --mem=2G --time=00:15:00 -J bundle-build -o ~/job-output/build-bundle-%j.txt --wrap "bash ~/agentic-trust/setup/build-bundle.sh") && C=$(sbatch --parsable -A sci-group-swe-bench -p pot-hpi-cpu-batch -c 14 --mem=80G --time=02:00:00 -J study-check -o ~/job-output/study-check-%j.txt --dependency=afterok:$B --wrap "bash ~/agentic-trust/run/tests/check-study.sh") && S=$(/usr/bin/squeue --me -h -n at-serve -o %i --sort=i | head -1) && echo "bundle job $B, check job $C, first server job $S" && sbatch -A sci-group-swe-bench -p pot-hpi-cpu-batch -c 22 --mem=160G --time=7-00:00:00 --signal=B:USR1@600 --dependency=afterok:$C,after:$S --mail-type=END,FAIL --mail-user=you@example.com -J at-study -o ~/job-output/at-study-%j.txt --wrap "exec bash ~/agentic-trust/run/run-study.sh pilot --role pilot --at-once 10 --agent-timeout-multiplier 3"
```

## Tests

On the laptop (`uv run pytest run/tests`): the stop reason of hand-made trial folders (`trial_folder/tests/made.py`), read through a `TrialFolder` as an attempt reads them; the queue with pretend trials; one attempt from its start to the ledger; the ledger; the guard with pretend memory, and the job's cgroup as a hand-made folder; the restart window with Slurm's end times; the trials' setup and the gate with stand-in servers; and the whole program with Harbor's own trials in a hollow container (`tests/test_harbor.py`). The relay's silence limit is in `backend/tests/test_relay.py`.
