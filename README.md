# agentic-trust-thesis

The experiment repository of the bachelor's thesis "Agentic Reliance: Handover design for token efficient agent-to-agent communication".

| Tag | What it holds |
|---|---|
| `v1.0` | the code and prompts used for the trials |
| `v1.1` | the measurement and analysis code, the per-trial tables and the final results |

In the author's private working repository `agentic-trust`, `v1.0` was set on 7 December 2026, before the first main trial. The two commits here were made on 30 December 2026, when this extract was built.

## Folders

| Folder | What's in it |
|---|---|
| `cluster/` | The experiment's code. Each subfolder's `README.md` explains it. The prompts and the handover rules are in `cluster/bundle/`, the measures in `cluster/measures/`, the analysis in `cluster/analysis/`. |
| `trials/` | The per-trial tables and the final results (below) |
| `context/decisions.md` | The study design as a dated decision log |
| `context/analysis-plan.md` | The analysis plan, with dated changes at its end. Descriptive analyses added after the first results are described in `context/tickets/main-runs/` and `cluster/analysis/README.md`. |
| `context/tickets/` | The specifications, split into tickets |
| `context/variants/` | Where the wording of the prompts comes from |
| `docs/adr/` | Architecture decision records |
| `GLOSSARY.md` | The definition of every term |

The code and the plans keep older names:

| Thesis | Here |
|---|---|
| V0 to V4 (B is the same) | P0 to P4 |
| main agent | frontier agent |
| handover design | protocol |
| reliance | trust |

The code, plans and tickets were written with Claude Code, as Appendix G of the thesis explains.

To run the tests, which need git, [uv](https://docs.astral.sh/uv/) and Node: `cd cluster && uv run pytest`.

## The results

The thesis's results come from eleven repetitions of 91 tasks in six variants, 6,006 trials in all. `trials/` holds:

- **`main/` and `main-2/` to `main-11/`:** the per-trial tables of each repetition. `measures/` has `trials.tsv`, `handovers.tsv` and `returns.tsv`, with one row per trial, handover or return, and `variants.tsv` with sums per variant; `columns.tsv` explains every column. A quoted cell can contain line breaks, so read the tables with a CSV reader. `attempts.tsv` lists every attempt at a trial.
- **`calibration-1/` and `calibration-2/`:** the same measures of the calibration batch.
- **`analysis-main-to-main-11/`:** the analysis's output. Start with `report.md`. The thesis's Figure 5.2 is `token-means.svg` with the units in the panel titles instead of on the axes. The output also holds results that are not in the thesis's results chapter: the verdicts on the predictions (`predictions.tsv`), the compute estimate and the break-even ratio, which were dropped on 15 December 2026 after the first repetition had been analysed (`docs/adr/0006-cost-measured-in-tokens-only.md`), the check without retried trials and the side analysis.

To make `analysis-main-to-main-11/` again from the tables, install git and [uv](https://docs.astral.sh/uv/) and run this from the repository's root, in bash or zsh. The first run also downloads the Python packages. The analysis takes about four minutes and overwrites the folder with the same files:

```
cd cluster && T=../trials && uv run python -m analysis $T/main/measures $T/main-{2..11}/measures --out $T/analysis-main-to-main-11 $(printf -- '--attempts %s ' $T/main/attempts.tsv $T/main-{2..11}/attempts.tsv) --calibration $T/calibration-1/measures $T/calibration-2/measures
```

The tables themselves can't be made again from this repository. That needs the raw trial folders (115 GB), which are not in it. `cluster/measures/README.md` explains how the tables were made.

## What was changed and left out

This is an extract of the working repository. This README, `.gitignore` and `LICENSES/` were added for it. In the other files, only this was changed:

- Placeholders stand for the author's e-mail address (`you@example.com`), the cluster account and its project folder (`sci-group`), an internal IP address (`192.0.2.1`), an internal host name (`slurm-api.example.org`), another group's reservation (`another-group`) and the folder on the author's laptop (`/path/to/agentic-trust`).
- Three details about the cluster were removed, one in `cluster/serve/serve.sh` and two in ticket 29.
- The full texts of published prompts were removed from `context/variants/prompt-reference.md`, and three links there were corrected.
- The licence notice of the original was put back into `cluster/enroot/system/hooks.d/10-devices.sh`.

Many files name files and folders that are not included, most often `context/evidence/`, `technical-notes.md` and `cluster.md`. `.soft/`, which a few files name, is the author's folder of thesis drafts. Two tests in `cluster/backend/tests/test_grading.py` read `context/evidence/oracle/` and therefore fail here. All other tests pass.

## Material by others

- `cluster/bundle/plugin/ajv.js`: Ajv and its dependencies, with their licences at the top of the file
- `cluster/enroot/system/hooks.d/10-devices.sh`: based on a file of Enroot 4.2.1, Copyright (c) 2018-2026 NVIDIA CORPORATION, Apache License 2.0 (`LICENSES/Apache-2.0.txt`)
- `match()` in `cluster/tasks/testfiles.py`: follows OpenCode's matcher, Copyright (c) 2025 opencode, MIT License
- the task data in `cluster/tasks/`: from the dataset [nebius/SWE-rebench-leaderboard](https://huggingface.co/datasets/nebius/SWE-rebench-leaderboard), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), with columns selected and the sizes of the fixes and the results of the checks added
