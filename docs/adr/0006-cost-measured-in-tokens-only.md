# Cost measured in tokens only

Decided 2026-12-15. The study measures the agents' cost in tokens only. The compute cost of `0002` (2 × active parameters × computed tokens, summed over both agents) is dropped from the analysis and the thesis.

**Why.** On 2026-12-15 the papers in the thesis's literature that use tokens were checked for how they report the cost of their own work (`.soft/literature/token-cost-check.md`). Agent studies give token counts, dollars at list prices, or both. Of the 42 agent and benchmark studies, 25 report token counts. Only 2 turn tokens into FLOPs (4 agent studies in all, counting two that were read with the architecture papers), and none turns them into energy.

**What that means.**
- Cost is the tokens of each agent: context processed and its breakdown into uncached input, cached input, output and reasoning (`context/decisions.md`, "Measures").
- The main agent's and the subagents' tokens are shown side by side and never added raw. The results give no single number for the cost of both agents together.
- No compute, no GPU time and no money. The break-even ratio of `0002` left the thesis on 2026-12-14.
- The frozen analysis code still writes the compute cost (`ratios.tsv`) and the break-even ratio (`break-even.tsv`). The results don't use them.
- Both models stay self-hosted (`0002`).
