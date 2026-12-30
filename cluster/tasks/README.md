# Tasks

- `swe-rebench-2026_03.tsv` lists all 110 tasks of SWE-rebench split `2026_03`, before any selection.
- `task-list.tsv` is the task list for the study: the 5 pilot and 91 main tasks, drawn from the 101 the oracle check kept (`cluster/oracle/`, results in `context/evidence/oracle/`). 5 more are dropped: their text or fix holds the models' own tags (`model-tags.tsv`).
- `model-tags.tsv` lists the tasks whose text or official fix holds the tags GLM and Qwen use as switches (below).
- `starting-commits.tsv` is each task's starting commit: the commit its repo is checked out at when the agent starts.
- `test-files.tsv` is the test-file pattern: which paths in a task repo count as test files. `check_test_files.py` checks it against the official patches.

## `swe-rebench-2026_03.tsv`

| Column | Meaning |
|---|---|
| `task` | Task name. It equals the SWE-rebench instance ID and the Harbor task folder name |
| `repo` | GitHub repository |
| `created_at` | When the task's issue or PR was created |
| `interface` | `spec`: the task text includes an interface spec (the 24 tasks named `…_interface`). `criteria`: it includes "Additional acceptance criteria" instead (15 tasks). `none`: neither (71 tasks). The HF column `interface` holds both kinds of text, which is why "39 tasks with an interface" counted them together |
| `image` | Docker Hub image the task's Dockerfile starts `FROM` |
| `digest` | That image's content hash on 2026-11-19. Images are imported by this digest, so a moved `:latest` tag can't change them |

## Pins

| What | Pin |
|---|---|
| Hugging Face dataset `nebius/SWE-rebench-leaderboard` | revision `34d5a58864acf91613740a09ec5d205228dcfa39` (2026-07-28), split `2026_03` |
| Harbor Hub dataset `swe-rebench/swe-rebench-leaderboard` | `sha256:ebe7444e313a0d8db94fa541139826eaebe2b0abcd4900c6f73e750494910dca` (revision 2, tag `latest`, published 2026-06-25, 860 tasks) |
| Images | `digest` column; all are single-platform amd64 OCI images |

## Checks done when the table was built

- Every task has a Harbor folder of the same name.
- Every task Dockerfile has only the four expected lines: `FROM <image>`, `ENV _JAVA_OPTIONS=""`, the uv install, and `mkdir -p /logs`. Its `FROM` matches the dataset's `docker_image`.

## `task-list.tsv`

`select_tasks.py` builds it. The kept tasks are sorted by `sha256("agentic-trust-2026-11-20:<task>")`. That's a fixed random order that doesn't depend on any library's random number generator, so anyone can recompute it. The first 5 are the pilot, and the rest are the main tasks (100 at most; with 101 kept, that's 96), except the 5 in `model-tags.tsv`, which are dropped (ticket 14, 2026-11-30). That leaves 91. `decisions.md` rules out topping up from split `2026_02`.

| Column | Meaning |
|---|---|
| `task` | Task name, as in `swe-rebench-2026_03.tsv` |
| `role` | `pilot`, `main`, or `dropped`: a task after the pilot listed in `model-tags.tsv` |
| `interface` | As in `swe-rebench-2026_03.tsv` |
| `fix_files`, `fix_lines` | Size of the official fix: files changed, and lines added plus removed |
| `src_files`, `src_lines` | The same, source files only: without docs and changelogs (a `docs`/`doc`/`documentation` or changelog folder, `.md`/`.rst`/`.adoc` files, `CHANGELOG`-like names) |
| `oracle_test_s` | Median time the hidden tests took in the oracle check's fix runs, in seconds |

Fix size stands in for difficulty, since the benchmark has none. It's computed from the dataset's `patch` column at the pinned revision, which is exactly what each task's `solution/solve.sh` applies. Over all 110 tasks it gives a median of 36 lines (33.5 in source files), and 66 fixes touch a single source file, the same as the earlier analysis (`plan-review-evidence.md`).

Medians: pilot 50 lines in 2 files (source only 34 in 1), main 36 lines in 2 files (source only 32 in 1). Pilot: 1 task with an interface spec, 2 with acceptance criteria, 2 with neither. Main: 18, 13 and 60. Before the 5 were dropped, main was 96 tasks: source only 32.5 lines in 1 file; 20, 13 and 63.

## `model-tags.tsv`

The tasks whose task text (`instruction.md`) or official fix (`solution/solve.sh`) holds `<think>`, `</think>`, `<tool_call>`, `<arg_key>` or `<arg_value>`. GLM uses these tags as switches, to mark its thinking and its tool calls, and Qwen uses the same `<think>` tags. Neither can write them as plain text. In ticket 14's B trials on `raullenchai__rapid-mlx-227` (jobs 3486251, 3486253), GLM's answer broke off where it was to write `<think>` into the code. It had no text and no tool call, so OpenCode ended the run after 18 and 36 seconds, both times with reward 0. In the P variants, a subagent asked to write such code would probably return nothing. Its empty returns and re-prompts would then come from the models' vocabulary, not from the protocol.

Found on 2026-11-30 with `grep -rlE '</?think>|</?tool_call>|</?arg_(key|value)>' --include=instruction.md --include=solve.sh` over the task folders on the project share. Column `found_in` says where. The 5 main ones are dropped (your choice, 2026-11-30), decided before any main trial and without looking at their outcomes. The pilot keeps `raullenchai__rapid-mlx-227`, so the pilot shows what each variant does with such a task.

## `starting-commits.tsv`

`starting_commits.py` builds it from the dataset's `base_commit` column at the pinned revision, for all 110 tasks (`uv run tasks/starting_commits.py`, on the laptop from the `cluster/` folder). The trial-repo check (`backend/tests/check_trial_repo.py`, ticket 06) compares it with HEAD in each task's container. The task folders don't record it for every task: `test.sh` names it only when the hidden tests change files already in the repo.

## `test-files.tsv`

One pattern per row, with the reason in column `reason`. A path is a test file if any pattern matches it. Four rules use it: grading reverts the agents' changes to test files; P3/P4 implementers can't edit test files; in P3 the frontier agent may edit test files during the edit lock; the P4 `test` role may edit only test files (`context/decisions.md`, "Agents and tools").

Patterns use OpenCode 1.19.5's `edit` permission syntax, so they go into the permission maps as they are:

- The pattern must match the whole path relative to the repo root.
- `*` matches any run of characters, including `/`. `?` matches one character. Everything else is literal.
- So `tests/*` is only a `tests` folder at the root, and `*/tests/*` is one deeper down. `*/test_*.py` also matches a `.py` file below a folder whose name starts with `test_`.

Anything else that applies the pattern, such as the grader or the plugin, must match the same way. `match()` in `testfiles.py` is a Python copy of OpenCode's matcher, standard library only; the grader (`backend/grading.py`) and `check_test_files.py` both import it.

The check, on the laptop, from the repo's `cluster/` folder: `uv run tasks/check_test_files.py`. For the kept tasks and for all 110, it reports the hidden-test-patch files the pattern misses and the official-fix files it catches. It fails if a kept task has a miss or a catch that isn't in its `EXCEPTIONS` list. Result and exceptions: `context/decisions.md`, "Agents and tools"; output: `context/evidence/test-files.txt`.

## Rebuilding

`task-list.tsv`, on the laptop, from the repo's `cluster/` folder: `uv run tasks/select_tasks.py`. It gives the same list as long as the oracle results don't change.

`swe-rebench-2026_03.tsv`, on the laptop, from the repo's `cluster/` folder:

```
harbor download swe-rebench/swe-rebench-leaderboard@sha256:ebe7444e313a0d8db94fa541139826eaebe2b0abcd4900c6f73e750494910dca -o /tmp/ds
uv run tasks/build_table.py /tmp/ds/swe-rebench-leaderboard
```

A rebuild resolves the digests again. If an image tag has moved since, the digests change, so `git diff` shows it. The committed table is the pin.
