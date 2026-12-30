# 27: Analysis pipeline

**What to build:** One script from the per-task measures to every table and figure the analysis names:
- per comparison, the geometric-mean ratio over tasks with a paired bootstrap interval that resamples tasks;
- the sign-flip p values and Holm's correction over the co-primary tests of the variants that ran (9 in full);
- "about the same" as an interval within 0.80–1.25;
- the trust tables (correct and wrong returns) and the contract-test tables with their range;
- one verdict per predicted part (supported, contradicted, inconclusive);
- the sensitivity checks (without tasks with a time-out or cap hit; without retried tasks);
- the secondary measures, the solved-in-both view, the moderator (fix size) and the cost–quality plot;
- the table of detectable effects, filled in once the calibration batch exists.

It runs end to end on made-up data shaped like the real tables, and later on the pilot.

**Blocked by:** 26, 31 (Measures and behavior rules; Grade saved diffs and contract tests)

**Status:** done (2026-12-06)

- [x] The script runs end to end on made-up data and recovers an effect built into it.
- [x] Every output is listed and labelled.
- [ ] It runs on the pilot data (ticket 24). The pilot runs it (24 is blocked by this ticket): see the comment of 2026-12-06.

**Read first:**

- `analysis-plan.md`

## Comments

**2026-12-01, from the analysis-plan review** (your choices; all three are in `analysis-plan.md`):
- **The trust tables have four cells** per variant, for correct and for wrong returns (checked or not × kept or not), from ticket 26. Under-reliance is the "changed or sent back" column for correct returns.
- **The quality rule has three labels,** for each of the five comparisons and for each P variant against B: a quality cost (the whole interval of the paired difference in solved tasks below −10 points), no quality loss larger than 10 points (wholly above), or a loss of 10 points not ruled out. Every verdict on frontier context processed is printed next to its label.
- **Trials whose code kept the hidden tests from being collected** count as unresolved (ticket 32); their number per variant is a line in the output.

**2026-12-02, from ticket 18: a trial stopped at its time limit can carry two flags; don't stop on them.** In job 3492448 the P4 trial reached its agent time limit mid-work. The relay's record has the frontier agent's last answer and `opencode.db` doesn't, so the parser marks the trial as disagreeing with the relay (`relay_agrees` false, and `python -m parser` exits 1). A shell call still running at the end has its `before.diff` only (`diffs_saved` false). Both are expected after a time-out, not a fault: the trial's stop reason is "time-out", and the study's tokens come from the relay's record (`run/ledger.py`), which has that answer. So the pipeline shouldn't stop on the parser's exit code, nor drop such a trial for these two flags.

**2026-12-02, from ticket 26: what the measures give you** (`cluster/measures/README.md`; every column in its `columns.tsv`). `python -m measures FOLDER OUT_DIR --regrade … --glm-tokenizer … --qwen-tokenizer …` writes `trials.tsv` (one row per trial: the per-task values every comparison pairs), `returns.tsv` (one row per `implement` return, with its cell), `handovers.tsv` and `variants.tsv`.
- **Tokens come from `opencode.db`, not the relay's record** (your choice, 2026-12-02), unlike the comment above: a trial stopped at its time limit lacks the answer the limit cut off, and stays flagged by the parser's `relay_agrees`. Don't drop it for that.
- **The trust tables:** `returns.tsv`'s `cell` (accepted, overrode unchecked, checked and kept, checked and changed), `correct` and `last`; per trial, `under_reliance`, `over_reliance`, `broke_correct_code`, `accepted_but_wrong` and `first_correct_cell`. An empty one is left out as the plan says (a time-out or cap hit, no grader's verdict).
- **The break-even ratio** in `variants.tsv` is the point estimate over the tasks a P variant and B both ran: (B's frontier computed − the variant's) / the variant's subagent computed. Its interval is this ticket's: resample tasks, as for the ratios.
- **Setup** is `setup_tokens`; the side analysis's trials are `subagent_share` ≥ 0.5 with `shell_write_violations` 0; the trials whose hidden tests couldn't be collected are `collection_error`, counted per variant in `variants.tsv`. Contract validity is the grader's `trials.tsv`, not the measures'.

**2026-12-03, from the architecture review: take the comparisons from `bundle/variant_configs.py`** (your choice). Its `COMPARISONS` is the one list of the five primary comparisons (variant, reference, what the comparison shows); it matches `analysis-plan.md`, "Tests". Import it rather than writing the five pairs again. "Each P variant against B" is every variant in its `VARIANTS` except B. A deepening ticket will give B a name there; if that lands after this script, it changes this script's line too.

**2026-12-06, done: boxes 1 and 2; box 3 is the pilot's** (`cluster/analysis/`; its README has every rule as the code applies it, every output and the command for the pilot's tables).
- **Your choices, during the work:**
  - the calibration batch reruns all six variants twice on the first 20 main tasks (2026-12-03; `decisions.md`, "Setup", the glossary, `todo.md`, `run/README.md`);
  - "indistinguishable from run-to-run noise" means the paired result doesn't exclude "no difference": a Holm-adjusted p of 0.05 or more for the nine tests, an interval holding 1 (or 0) for the rest (the plan's dated note of 2026-12-05).
  - A second dated note, raised for you: of the 91 main tasks 28 are newer than Qwen's release, not 39 (39 is over all 110).
- **Box 1:** on made-up tables with effects built in (`python -m analysis.made`, 91 tasks, all six variants, the calibration's two rounds), the analysis finds them:
  - P0 vs B frontier: built in 0.70, found 0.66 (0.59–0.75), supported;
  - P3 vs P2 frontier: built in 0.85, found 0.83 (0.75–0.93), supported;
  - P2 vs P0 subagent: built in 1.30, found 1.35 (1.18–1.54), supported;
  - P1's acceptance of correct returns: +45 points built in, +49 found (28–69), supported;
  - P4's contract validity below P3's, at both ends of the range, supported;
  - the comparisons with no effect built in carry the noise label.
  - One interval of the nine misses its value (P4 vs P3 subagent, 1.09 for 1.30): the made-up tables themselves have 1.09 for that seed, and over 12 seeds the generator is unbiased.
  - The test runs it end to end at 1,000 resamples; the plan's 10,000 take about 70 s.
- **Box 2:** `outputs.tsv` lists the 23 outputs with their labels, `columns.tsv` explains every column, and `report.md` shows every table under its label (`describe.tsv` by name only).
- **Box 3:** ticket 24 runs the parser, the measures and this analysis on the pilot's trials; the laptop command is in the README. On real tables so far, job 3486859's six spack trials (one task, all six variants) run end to end: P4's trial there is an infrastructure failure, so unrunnable, and one task gives no interval, so every part is inconclusive.
  - The measures must be run again first: their `trials.tsv` gets a new column (below), and the analysis stops on tables without it.
- **Added to the measures:** `frontier_after_first_correct`, the frontier context processed after the first correct return. The plan reports the cost of "checked and kept" as this, and ticket 26 didn't compute it. `after-correct-return.tsv` gives it per cell.
- **Rules set here, for you to confirm or change before the freeze** (each in the README):
  - **The contract range's two ends** pair like with like: P4's low end with P3's low end ("can't be judged" as not valid in both) and high with high. Why: the range comes from one open question, how a "can't be judged" contract counts, and the same answer then holds in both variants. Cost: the other reading, pairing P4's high end with P3's low end and the reverse, gives a wider range, and fewer verdicts on prediction 5 would be supported or contradicted.
  - **The interval** is the bootstrap's percentile interval, and fewer than 2 tasks give none, so no verdict rests on one task.
  - **The sign-flip p:** with up to 13 tasks every swap is tried once, the exact value the random swaps approach; otherwise (1 + those as far) / (1 + 10,000), so it is never 0.
  - **Wilcoxon's test** is exact, with tasks without a difference dropped.
  - **Holm's method** applies within each sensitivity check. The family is the tests whose variants ran, even one with no task left (as p = 1).
  - **Without retried tasks:** a task leaves a comparison if either of its two trials was retried, not every comparison.
  - **The side analysis** keeps all of B, and leaves out a P trial whose subagent share is unknown.
  - **The repository bootstrap** gives intervals only.
  - **The share parts of the predictions** are decided on all trials with a value; the comparison over the tasks where both variants had one is printed beside.
  - **P1's manipulation check** is the share of trials with no return re-checked, and reads "check passed" or "check failed".
  - **The moderator** is the slope of the log ratio on the log fix size, in source lines and in all lines.
  - **Subgroups:** spec, criteria and none apart; the tasks newer than Qwen's release and the older ones, for the nine measures and for tasks solved.
  - **Re-prompts** are no ratio (mostly 0): `describe.tsv` has them per variant.
  - **The detectable effects** use t quantiles, from the planning spreads and the calibration's, never the study's own spread after the fact.
  - **The cost–quality plot:** compute cost per task (geometric mean) against tasks solved.
- **Also there, beyond the plan's note:** `noise-split.tsv` splits each comparison's spread over the calibration tasks into run-to-run noise and the effect differing from task to task, your question of 2026-12-03.
- **Not decided here:** whether the calibration's first round counts as those 20 tasks' main trials, or the main runs run them again. That is the main-runs ticket's. The command takes several measures folders, and stops on a second trial of a task in a variant.
- **Checked:** the 68 analysis tests, the measures' tests and the type check pass. The whole laptop suite passed (1,245) before the other session's trial-folder work in the same tree; its in-progress `measures/tests/test_measures_command.py` doesn't import now, and isn't this ticket's.
- **The two reviews' findings are fixed:**
  - the grader's lists of weak and strict returns are joined with spaces, so they were undercounted;
  - zeros were dropped from the ratio of totals;
  - re-prompts were compared as a ratio;
  - a test without a task left Holm's family;
  - the noise label was missing on the quality rule's difference;
  - the solved tasks per subgroup were missing, and so was the idle time net of queueing;
  - power was computed from the study's own spread after the fact;
  - variant names were written out where `variant_configs.py` has them (ADR 0003);
  - words the glossary avoids;
  - repeated code.

**2026-12-06, your answers on the rules set here** (each in `cluster/analysis/README.md`).
- **Kept as built:**
  - the contract range's ends pair like with like;
  - the share predictions are decided over all trials with a value, the shared tasks beside;
  - without retried tasks, a task leaves only the comparisons whose two variants include the retried one;
  - "slightly ↓" is a plain ↓;
  - this ticket is done, with box 3 the pilot's;
  - `noise-split.tsv` stays;
  - the interval, the sign-flip p, Wilcoxon, Holm within each check, the repository bootstrap, the side analysis, P1's manipulation check, the pooled acceptance rate, ungraded contracts left out and counted, re-prompts as counts, the detectable effects, the plot's axes, the frontier context after the first correct return to the trial's end, the note on the 28 newer tasks, and a trial without a stop reason counted as normal.
- **Changed:**
  - **No moderator:** fix size says nothing about the reasoning and research a task needs (the plan's dated note of 2026-12-06). `moderators.tsv` is gone, so there are 22 outputs.
  - **The interface subgroups** come in three groups and in two (spec or criteria, against none), side by side.

