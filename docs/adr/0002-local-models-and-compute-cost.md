# Both models self-hosted, and cost measured as compute

The approved summary allowed an API frontier model. The budget is zero, so both models run on the university cluster: GLM-5.3-Flash as the frontier agent's model (DeepSeek-V4-Flash as the fallback) and Qwen3.6-35B-A3B as the subagent's.

**Why compute, not money.** At market prices this pair has no clear gap: on most providers Qwen's output tokens cost about twice GLM-5.3-Flash's. In compute the gap is real: 18B against 3B active parameters.

**What that means for the claims.**
- Cost is reported as estimated compute, not money.
- API savings are discussed only through a break-even ratio: the subagent-to-frontier cost ratio at which a protocol costs the same as the baseline variant.
- The study makes no claim that a protocol saves money at today's API prices.
