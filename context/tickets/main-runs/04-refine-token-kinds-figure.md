# 04: Refine the token kinds figure for the thesis

**Blocked by:** None.

**Status:** wontfix

The requirements have been incorporated into [ticket 05](05-results-figures-in-analysis.md), which tracks the work for all Results figures together.

- [x] Remove the explanatory sentence beneath the panels of `token-means.svg`.
- [x] Rename the panel "New tokens only" to "Excluding cached input".
- [ ] Regenerate the figure and replace the thesis copy when the final results are assembled.

## Comments

**2026-12-18, Results proofreading:** The caption in the thesis already explains M and S. Remove the sentence beginning "Each pair of bars" from `cluster/analysis/figures.py` (`token_means_svg`). Change the second panel's title to "Excluding cached input". The user will make these figure changes.

**2026-12-19, implementation (94da31e):** Both figure changes are done in `token_means_svg`. The second panel is titled "Excluding cached input". The line beneath the panels is gone with both its sentences: "Each pair of bars …" and "Means over trials; the comparisons are task by task." The figure's title already says means per trial. Without the line, the figure is 384 px high instead of 418. report.md's label for the figure and `cluster/analysis/README.md` name M and S, for anyone who reads the outputs without the thesis. 1,512 laptop tests pass. Left: the third box, once the final results are assembled. In ticket 05, Figure 5.2's bullet now holds, except for the common style across Figures 5.1–5.5.
