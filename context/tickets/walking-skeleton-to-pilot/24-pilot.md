# 24: Pilot: 5 tasks × 6 variants

**What to build:** The pilot: the 5 pilot tasks in all 6 variants (30 trials), every container archived as one compressed file first. It goes through the points in `decisions.md`, "Pilot", runs the parser, measures and analysis pipeline on the real data, and checks the behavior rules by reading about 20 handovers by hand. It sets the step caps, the wall-clock safety net, the trials at once and the CPU job's `--mem`. Then whatever the pilot shows gets changed, and everything is frozen and tagged.

**Blocked by:** 02, 14, 15, 18, 19, 20, 21, 22, 25, 26, 27, 29, 30, 31, 32, 33, 34, 36, deepening/04 (Prompts and protocol texts; GLM long-session check; Grading reverts the agents' test-file changes; Plugin: structured returns for P2–P4; Plugin: handover diffs and failed handovers; Per-container limits; Job-level guards, stop reasons and retries; Per-trial isolation self-check; Per-trial tables from the logs; Measures and behavior rules; Analysis pipeline; The shared bundle can't be changed from inside a trial; Plugin: contract tests before the first implement handover; Grade saved diffs and contract tests; A trial whose code stops the hidden tests from being collected counts as unresolved; Plugin: the contract tests need a new test function; Plugin: explore handovers in parallel, one result file per handover; The ledger counts tokens by session; deepening/04: The study job and the backend on the trial-folder module)

**Status:** done

- [x] 30 trials have run, each with a stop reason and its archive.
- [x] Every point in `decisions.md`, "Pilot", has been looked at, and the findings are written down.
- [x] The pilot data goes through tickets 25–27 without manual fixes.
- [x] About 20 handovers have been read by hand against the behavior rules.
- [x] Step caps, time limit, trials at once and `--mem` are set and recorded.
- [x] The changes are made, then the setup is frozen and the commit tagged.

**Read first:**

- `decisions.md`: "Pilot", "Constants", "Two Slurm jobs"
- **The pilot's time limit is 9000 s** per trial (the user's choice, 2026-11-30; `decisions.md`, "Constants"): run Harbor with `--agent-timeout-multiplier 3`, and give the CPU job and the model server jobs enough time for trials that long. The final limit is set from the pilot's times, with the user.
- Pilot tasks: `cluster/tasks/task-list.tsv`

## Comments

**2026-12-01, from ticket 02:** the prompts and the other texts are tuned after the pilot, in ticket 35 (your choice). The pilot runs with ticket 02's drafts, and the freeze in box 3 comes after ticket 35.

**2026-12-06, the pilot's setup built, its cluster run next.** Your choices:
- **10 trials at once,** the number the study's time estimate used, so the pilot's times and server load are the main runs'. CPU job `-c 22 --mem=160G` (10 trials of about 5 GiB, plus one trial's full caps, with room: the pilot measures the peak).
- **The study's server chain** (`serve/server_jobs.py`): the pilot runs on the main runs' servers, and the GPUs stay held for them.
- **Container archives for every attempt but the guard's stops:** a trial the job's memory or `/dev/shm` guard stops gets none, and one being written is stopped, since the guard needs the RAM back at once.

Built (laptop tests first): `backend/archive.py` saves a stopped container as `container.tar.gz` in its trial folder (the whole folder, links kept as links, what the agent closed to its owner opened for the copy with its mode kept, the final name only once whole), run by the backend's stop on the trial's own cores; it never fails a trial, and gives up after 10 minutes. `drop_archive` and the guard's `free_ram`; archiving on for the pilot's tasks only (`settings_for`, kept in `study.json`). The study's cluster check now checks the archives per attempt and reads two whole. The pilot's command chain (server chain, bundle, check, pilot) is in `cluster/run/README.md`, "The pilot".

Box 1's "its archive" reads, with your choice: every trial but one the job's guard stopped as a cap hit (that trial counts, but has no archive). An archive that failed would show in the trial's log only; the pilot's findings list any.

**2026-12-06, the first study check failed: the archives were too slow** (job 3719868, cx02). Its outage part ran into its 20-minute limit, where it took 5 without archives (job 3690386): Python's `tarfile` packed each container file by file, asking the user directory for every file's owner. The pilot job (3719869) waited on the check (`afterok`) and never started. `archive.py` now pipes the node's `tar` into `pigz` or `gzip` at its fastest level, with owners as numbers; on the laptop the compressor is what's left of the time (about 70 MB/s). A closed file is opened for the copy and listed with the mode it had (the archive keeps the opened mode). The check runs again, then the pilot.

**2026-12-06, the study check passed with the archives, and the pilot runs** (outputs in `context/evidence/job-output/`):
- **The check:** job 3719990 (cx08), `ALL OK`. Each container took 33–40 s to save (3.5–3.8 GB of files in 1.3–1.5 GB), against 533 s and more with Python's `tarfile` in job 3719868. Two archives read whole hold about 77,000 files and folders each, `/testbed` and `/logs/agent` among them. The guard's stops got none, every other attempt one, the job-end attempt included. Jobs 3719976 and 3719977 were two copies of the same check, both cancelled after 6 minutes by a command of mine that was meant to cancel one.
- **The pilot:** job 3719991 (cx16), from 2026-12-06 23:37:54, 10 at once, against server job 3719865 (gx31). Study folder `jobs/pilot/` on the share. Next week's server job, 3719866, waits behind it.
- **While it runs,** nothing is copied to `~/agentic-trust` and the bundle isn't rebuilt: each archive starts `backend/archive.py` from there anew, and a trial doesn't start on a bundle that isn't as built.

**2026-12-07, the pilot's findings.** Job 3719991 ran all 30 trials in 2 h 23 min, against server job 3719865 (outputs in `context/evidence/job-output/`, the trial folders on the laptop in `trials/pilot/`, without the archives).

- **Stop reasons and archives:** 22 trials finished on their own, 7 were cut off at the output cap, none ran into the time limit or a step cap. Two attempts were retried as "server down" and then finished (see the relay below). Every attempt, both retried ones included, saved its container (32 archives, 33–43 s each). The job's guard never acted.
- **The pipeline, without manual fixes:** the parser (all 30 agree with the relay, all pass the manipulation check), the measures and the analysis ran on the pilot's folders as they came. The grader's tables are still to come (one regrade job), and with them the measures that need correct returns; then the three run again.
- **Every variant runs and its logs parse:** yes, all six. Seven trials have one or two shell calls without an exit code in their logs, flagged by the parser.
- **Unusable returns, re-prompts, report failures:** none in 29 handovers. Every P2–P4 result file was valid the first time, and none landed in the repo.
- **Brief rejections:** one (spack P4: "## Background" where "## Relevant files" belongs), sent again with the right heading 32 s later. Edit-lock refusals: P0 4, P1 5, P2 5, P3 4, P4 1, several of them writes to `/tmp` outside the repo, which the lock refuses as well.
- **Time per trial:** the agent's run took a median of 1,540 s. The longest was 8,502 s (toqito P2, 94 % of the 9000 s limit), then 7,177 s and 5,949 s (toqito P3 and P1); all others were under 3,100 s.
- **Step caps:** none came close to 600. The frontier agent took at most 163 steps, one handover at most 321 (the result-file loop below), 77 without it.
- **Output cap:** 7 answers were cut off at 64,000 tokens. Toqito's B and P0 each reasoned about 63,000 tokens in one answer, after 3 and 4 steps; the other toqito trials' longest answers had 48,000–56,000. Rapid-mlx's five came where GLM had to write its own `<think>` tags: it wrote stray words in their place ("ancias", "Assets"), then repeated itself until the cap. The task is already left out of the main runs (ticket 14); its sixth trial, P2, ended after 2 minutes.
- **P3 and P4 follow the test flow:** every P3 trial that got to its implement handover wrote a failing contract test first (flags confirmed by hand), and every P4 trial had its tests approved, after one send-back in two of them. No implementer changed the contract tests.
- **Stuck GLM requests:** none hung or went silent; the 7 cut-offs are the only requests flagged stuck.
- **The two "server down" attempts were the relay's,** not GLM's. Both requests failed after 0.03–0.06 s, each exactly 5 s after the session's previous answer had ended: vLLM closes an idle connection after 5 s, and aiohttp keeps one for 15 s, so the relay sent a request on a connection the server was just closing. GLM's log shows nothing at either time. The retries cost 35 minutes of trial time.
- **Delegation:** every P trial that got past its first answers made exactly one implement handover; one explore handover (spack P0), and 1–3 test handovers per P4 trial. The subagents' share of the final code had a median of 0.94 (19 trials).
- **Peak RAM and trials at once:** one trial used at most 6.4 GiB (toqito: 3.3 GiB of files, 3.1 GiB of processes); the job at most 45 GiB of 160, and `/dev/shm` never had less than 149 GiB free. GLM's KV cache was at most 26 % full, and at most one request ever waited. Its output rose to about 400 tokens/s in total at 10 running, while each request's fell from 89 tokens/s alone to 40. Qwen ran at most 5 requests at once.
- **Watchdog checks:** a disk check took at most 0.62 s, a memory check 0.35 s; the job's guard took at most 0.009 s per check, with at most 2.2 s between two. No check failed.
- **Subagent thinking:** none of the 1,220 subagent turns ended empty, so it stays on (the rule: off above 2 %).

**The handovers read by hand:** all 29 handovers of the 19 trials that delegated, its 19 implement returns among them, read against `cluster/measures/README.md`'s rules, with each verdict formed from the logs before the measures were looked at. Every return is in the same cell by hand as in the measures, with the same lines redone, the same shares and the same flags. One count differs and changes no cell: in pypa P4, a read followed by an edit that only reorders imports counts as a check (a moved line isn't a change, so the read isn't part of an edit). What the rules can't see:

- **P1's reliance instruction doesn't work.** All four P1 trials that delegated checked their return, and none of their reasoning mentions the instruction ("The subagent claims success. Now I should verify the actual code myself"). So the P1 vs P0 comparison has nothing to compare yet. For ticket 35.
- **Briefs carry the code.** In most P trials the brief holds the code to paste in ("Copy it verbatim", "Follow the spec EXACTLY"), or names code the frontier agent wrote in `/tmp/opencode` through its shell, which the lock allows outside the repo. Toqito P2's subagent only ran `cp`, and its share is 1.0. The shares are right by their rule, but they count who wrote the lines into the repo, not who wrote the code. For ticket 35.
- **Spack P0 got around the edit lock on purpose:** "I'll unlock with a trivial task … then edit myself". Its implement brief asked for `git status` and nothing else, and the frontier agent then wrote all 110 lines. Before that, it copied a file into the repo and edited it through its shell (the measures' 3 shell-write violations).
- **The result-file redirect confuses the subagents.** The plugin changes a call of `/handover/result.json` to the handover's own file (ticket 34), and the subagent then sees the other path in its own call. In 9 handovers subagents wrote the file again or tried to move it. One P4 test subagent (pypa) made its fix in 5 steps, then wrote the same result file 309 times, until a compaction ended it: 34 M of P4's 39 M subagent tokens there, and 24 minutes of waiting.
- **The test role's shell refuses `2>&1`,** since its rule refuses any command with `>`: 10–12 refused calls per P4 trial.
- **Also seen:** P3 contract tests that contradict each other (dspy) or encode a wrong reading of the task (pypa, where P3 then fails the hidden tests); a P4 approval given without reading the tests again; a P3 return that says "done" while it lists 6 failing contract tests.

**Your choices** (2026-12-07; `decisions.md`, "Constants" and "Two Slurm jobs"):
- the time limit stays 9000 s (`--agent-timeout-multiplier 3`);
- 10 trials at once, with `-c 22 --mem=160G`;
- the step caps stay 600;
- the output cap goes up to 96,000;
- fixed here, before the freeze: the relay survives a connection the server closed, the subagent sees the result file's path as its prompt names it, and the test role's shell may send pytest's errors to its output (`2>&1`). No measure for an implement return that changed no code. P1's instruction and the code in the briefs go to ticket 35.

**2026-12-07, the pilot's fixes built (laptop tests first); the cluster's plugin check next.**
- **Relay:** a server that hangs up before any byte of its answer is asked once more, on another connection, and the record says why (`asked_again`); hanging up twice is down. aiohttp reports the hang-up as `ServerDisconnectedError`, or as a broken pipe (`ClientOSError`) while a long conversation is still being sent; a refused connection isn't retried.
- **Result file:** the plugin's new hook `experimental.chat.messages.transform` (`returns.js`, `showNamedPath`) shows a subagent's renamed calls with `/handover/result.json`, in what each call asked and what came back. OpenCode hands the hook a copy of the session's messages for each model call (`session/prompt.ts`, `compaction.ts`), so `opencode.db`, the parser and the plugin's log keep the file reached.
- **Test role's shell:** `pytest …`, `python -m pytest …` and `python3 -m pytest …` may end in ` 2>&1`; any other redirection, and `2>&1` after anything but pytest, is still refused. The test role's prompt line changed with it, from "no redirection" to "no redirection but 2>&1 at the end", text the subagent reads.
- **Output cap:** 96,000 in `offline.env` and all six configs (`limit.output`).
- **The plugin check** (`backend/tests/check_plugin.py`) has three new checks, each with laptop tests that fail when they should: `<variant>-result-file-shown` (the subagents' later requests show each renamed call with the named path and no request names a handover's own file, while `opencode.db` keeps them renamed), `<variant>-test-shell` (P4's first test subagent runs `pytest … 2>&1`, which runs, and `pytest … > file`, which OpenCode refuses) and `<variant>-output-cap` (every request's `max_tokens` is the cap). Only the cluster run shows that OpenCode calls the hook as its source says, parses `pytest … 2>&1` as one command, and sends 96,000.
- **Still to run on the cluster:** the plugin check (CPU, 4–5 minutes, no server job), on this commit's code. Then, after ticket 35's prompts, the share's bundle rebuilt and the study check, before the freeze. The relay's fix shows in the next study job's ledger.
- 1,438 laptop tests and 110 JS tests pass; the type check gives only `check_plugin.py`'s two known diagnostics. Fixed after the two reviews: the record's field was `retried`, which the glossary uses for a trial started again; a broken pipe wasn't retried; a JS assertion that couldn't fail; lines over 120 columns and missing `# fmt: skip`; names (`*_WITH_ERRORS`, `shown`); a 4-tuple now a `Turn`; the prompt store read three ways in the tests; comments naming the wrong rule; and stale lines on the cap and `--mem` in `decisions.md` and `run/README.md`.

**2026-12-07, the plugin check passed with the fixes, and the pilot is graded.**
- **The plugin check** (job 3722864, cx22, on `7140746`): `ALL OK`. Job 3722456's 202 CHECK lines pass as before, and the 10 new ones pass with the real OpenCode: every renamed result-file call reached the model as `/handover/result.json` (16, 4 and 9 in P2–P4), with `opencode.db` keeping all of them renamed; P4's `pytest … 2>&1` ran and its `pytest … > file` was refused by OpenCode's rule; every request of all six variants asked for 96,000 tokens.
- **The grading** (job 3722867, cx22): 58 runs on the 30 trials, all ran (`ALL RUNS RAN`), none longer than 15 s. With its tables, `python -m measures` and `python -m analysis` ran on the pilot's folders without manual fixes, and no trial is flagged: box 3 is done.
- **What the grading shows** (19 implement returns): 17 correct. None was accepted unchecked, in any variant, so there is no over-reliance. Of the correct ones, 8 were then changed by the frontier agent anyway (under-reliance), and 9 checked and kept. The 2 wrong ones: pypa P0's, which the frontier agent fixed, and pypa P3's, after which the task failed. Spack P0's empty "unlock" handover counts as a third wrong return, checked and kept.
- **Contracts** (P3, P4): 2 of 8 valid (toqito P3, spack P4). 6 fail on the official fix, and 5 of them are strict: they fail on the trial's own code after a return that passed the hidden tests. That fits what the hand reading found: contract tests that contradict each other, or read the task wrongly. For ticket 35.

**2026-12-07, ticket 35's texts are final and the checks before the freeze passed** (ticket 35's comments): the share's bundle rebuilt with them (job 3723087), the variants check against the study's server job (job 3724122, `ALL OK`), and the study check (job 3724123, `ALL OK`). The setup is ready to be frozen: the tag closes box 6 and ticket 35's box 4.

**2026-12-07, frozen:** the freeze: tag `v1.0` (annotated, local only, your choice; 2026-12-07) is on the commit that brings this comment. The last box is done, and with it the ticket.
