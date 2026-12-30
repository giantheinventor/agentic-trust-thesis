# 05: Generate all Results figures from the analysis

**Blocked by:** None.

**Status:** done (2026-12-29)

Have the analysis generate the additional figures for Chapter 5 alongside its existing figures, using the current analysis results. Use one consistent visual style across Figures 5.1–5.5, including typography, colours, markers, interval lines, axes and legends. Use the thesis's variant labels B and V0–V4 and produce SVG files. The current draft figures in `.soft/draft-thesis-1/chapters/figures/` are visual references.

- [x] **Figure 5.2 — Tokens by kind (`token-means.svg`).** Use the mean token counts per trial in `token-means.tsv`. Show adjacent stacked bars for the main agent and the subagents for each variant, with cached input, uncached input, output and reasoning as the four categories. B has only the main-agent bar. Show all tokens in the first panel and the three non-cached kinds in the second panel. Rename “New tokens only” to “Excluding cached input” and remove the explanatory sentence beginning “Each pair of bars”.
- [x] **Figure 5.3 — Main agent's tokens by type of work (`work-shares.svg`).** One horizontal 100% stacked bar per variant, ordered B, V0–V4. Use `describe.tsv`, dividing each mean activity token count by the mean total main-agent token count. The segments represent exploring, checking subagent work, fixed prompt, editing, redoing subagent work, writing briefs, reading returns, contract tests and other work. Use a common 0–100% axis, a legend for all categories and percentage labels on sufficiently large segments. Contract tests cover writing in V3 and approval in V4. B's checks of its own work count as exploring.
- [x] **Figure 5.4 — Reliance errors (`reliance.svg`).** A horizontal dot-and-interval plot with three estimates per variant V0–V4 on a common percentage axis. From `trust.tsv`, show under-reliance (first correct return changed) and over-reliance (wrong last return kept and task unresolved). From `over-reliance-by-b.tsv`, also show over-reliance on tasks B resolved in at least half its trials. Give the three series distinct colours and markers, with their 95% intervals and columns on the right showing each percentage and the number of cases divided by eligible trials. Calculate the subset from the current repetitions.
- [x] **Figure 5.5 — Tokens after changed and kept returns (`cost-of-changing.svg`).** A horizontal dot-and-interval plot with two estimates per variant V0–V4 from `cost-of-changing.tsv`, one for the first correct return and one for the wrong last return. Show the within-task ratio of the main agent's tokens from the return to the end of the trial for changed versus kept returns, with its 95% interval. Use a logarithmic ratio axis with a reference line at 1. Show the estimated ratio and the number of tasks with both responses in columns on the right. Keep the two series distinguishable by colour and marker.

All figures should use the existing analysis estimates and intervals and regenerate with each `python -m analysis` run, including when further repetitions are added.

## Comments

This ticket incorporates the Figure 5.2 requirements from ticket 04 and the three additional figures introduced during Results proofreading.

**2026-12-19, implementation (80ebbdf):**
- **What the analysis now draws:** all five figures, in the shared look of `cluster/analysis/style.py`, on every `python -m analysis` run. Figures 5.3 and 5.4 get new table views, `work-shares.tsv` and `reliance.tsv`. Figure 5.5 draws `cost-of-changing.tsv`. `trust.tsv` gets a `cases` column.
- **Style choices, for you to confirm before this ticket is done:**
  - every figure is 720 px wide, so the text prints at the same size in all five;
  - no figure has a title of its own, since the captions carry them, so Figures 5.1 and 5.2 lost theirs and 5.1's third panel is now "Resolved tasks (points)";
  - the colours the token kinds already had, extended to eight. The drafts' muted colours failed a colour-blindness check: some of them are hard to tell apart even with full colour vision;
  - in every figure, the first correct return is a blue circle and the wrong last return an orange square;
  - grey intervals without caps, and a dashed line at no difference.
- **Check:** over main to main-8, every earlier table is the same, byte for byte, except `trust.tsv`'s new column. 1,520 laptop tests pass.
- **The final analysis:** main to main-11 (6,006 trials) is in `trials/analysis-main-to-main-11`. No verdict of the nine tests changed from main-8.
- **Captions in `results.md` to correct:**
  - Figure 5.2's says "the lower panel", but the two panels sit side by side;
  - Figure 5.4's subset now has 57 tasks, not 58.

**2026-12-29, closed.** The thesis uses all five figures, Figure 5.2 with the units in the panel titles instead of on the axes. Figures 5.3, 5.4 and 5.5 are now Figures F.1, F.2 and F.3.
