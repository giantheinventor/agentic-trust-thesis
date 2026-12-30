# 06: Geometric means per variant for Table 5.1

**Blocked by:** None.

**Status:** done (2026-12-20)

The thesis's Table 5.1 (`.soft/draft-thesis-1/chapters/results.md`, Section 5.2) gives each variant's resolution rate and both agents' mean tokens per trial. The tokens come from `token-means.tsv`, which averages over the 1,001 trials of a variant (arithmetic means). The comparisons beside the table use geometric means: each task's geometric mean over its repetitions, then the geometric mean of the tasks' ratios. So the table and the text disagree. V3 over V2 is 2.78 / 2.60 = ×1.07 in the table but ×1.13 in the test. The user decided on 2026-12-20 that Table 5.1 gives geometric means, so that dividing two of its rows gives the tested ratio.

- [x] **A level per variant for each agent's total tokens.** For each variant, take each task's geometric mean over its repetitions exactly as the comparisons do (`compare.task_average` with `positive=True`, which leaves out a trial with 0 or no count). Then take the geometric mean of these task values over the tasks. Do this for the main agent in B and V0–V4, and for the subagents in V0–V4. On the same tasks, the ratio of two variants' levels equals the geometric mean of the tasks' ratios.
- [x] **Table 5.1's table view:** a new table, `overview.tsv`, with one row per variant. It holds the resolution rate (resolved over trials, as in `counts.tsv`), the number of tasks, the main agent's level and the subagents' level. Add its entry to `report.md` and to the analysis README.
- [x] **Unchanged:** `token-means.tsv` and Figure 5.2 (`token-means.svg`) keep their arithmetic means. That figure stacks the kinds, and geometric means of the kinds don't add up to the geometric mean of the total.
- [x] **Check:** for each of the nine tests (`tests.tsv`, check `main`) and the main agent's four comparisons against B (`quality.tsv`), the ratio of the two variants' levels equals the comparison's estimate to rounding. If a comparison leaves out a task that one level includes, `overview.tsv` or the report says which. A laptop test on `made.py`'s study checks the same equality.
- [x] **Run:** write the analysis of main to main-11 again into `trials/analysis-main-to-main-11`. Every other table stays byte for byte the same.

## Comments

**2026-12-20, from the review of the Results chapter's list of results:** the decision and the thesis's side of it are in `.soft/draft-thesis-1/edits/5-results.md` and `edits/4-methodology.md` under that date. Chapter 4 gets one sentence defining the level.

**2026-12-20, implementation (20bc601):**
- **What the analysis now writes:** `overview.tsv`, one row per variant: its trials, the resolved ones, the resolution rate, and for each agent its level and the number of tasks the level is over. The code is `cluster/analysis/overview.py`; `report.md` shows the table under "Resolution rate and token levels per variant", and the analysis README explains it under "Each variant at a glance".
- **Table 5.1 from it** (main to main-11, 91 tasks in every level):

  | Variant | Resolution rate | Main agent (million tokens) | Subagents (million tokens) |
  |---|---:|---:|---:|
  | B | 60.8% | 1.814 | — |
  | V0 | 61.4% | 1.397 | 0.676 |
  | V1 | 61.3% | 1.392 | 0.728 |
  | V2 | 60.7% | 1.363 | 1.341 |
  | V3 | 60.9% | 1.542 | 1.556 |
  | V4 | 61.8% | 1.496 | 3.356 |

- **The table needs three decimals.** With two, as Table 5.1 has now, 6 of the 13 divisions come out one percentage point off the text: V1 vs V0 (−1% for the text's 0%) and V2 vs V0 for the main agent, V4 vs B, and V1 vs V0, V2 vs V0 (+97% for +98%) and V4 vs V3 for the subagents. With three, all 13 give the text's whole per cent.
- **Check:** the ratio of two levels equals each of the nine tests' estimates and of the main agent's four against B, to a relative difference of at most 2·10⁻¹⁵. V3 over V2 is 1.542 / 1.363 = 1.13. Every comparison is over all 91 tasks, so the report names none; where a comparison leaves out a task one level has, the report names the comparison and the task, above the table.
- **Run:** `trials/analysis-main-to-main-11` is written again. Every file that was there before is the same byte for byte, `token-means.tsv` and the six figures among them, except `outputs.tsv`, `columns.tsv` and `report.md`: they list the outputs, so they gained the new table's lines, and lost none.
- **Choices of mine, for you to overrule:**
  - The resolution rate is over the trials whose outcome is known. An unrunnable trial and a finished one without a grade have no part, as in the quality rule; a time-out or cap hit that was never graded is not resolved. `counts.tsv`'s `trials` has all of them, so the two would differ for a variant with such a trial. The study has none: both are 1,001.
  - Two task counts, `frontier_tasks` and `subagent_tasks`, instead of one: with few repetitions the subagents' level can be over fewer tasks (a task whose every trial had no handover).
- **Also changed, from the review:** `compare.task_values()` gives each of a variant's tasks with its value, and the cost–quality plot's points take theirs from it; a table can carry notes for `report.md`, which the shares' meanings now use instead of a special case. Neither changes an output.
- **For the thesis's side:**
  - Section 5.3's "109% increase in mean subagent tokens per trial from V0 to V2 (Table 5.1)" is the ratio of the means over trials (3.15 / 1.50). Table 5.1 will no longer hold those; they stay in `token-means.tsv`. The table's own rows give the tested +98%.
  - "Level" has no entry in `GLOSSARY.md`.
- **Tests:** 1,531 laptop tests pass, 11 of them new.
