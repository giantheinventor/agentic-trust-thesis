# 36: The ledger counts tokens by session

**What to build:** `run/ledger.py` (`_tokens`) splits an attempt's tokens between the frontier agent and the subagents by session.
- **The new rule:** a session is a subagent's when any of its requests in the relay's record carries a parent-session header. Every request of that session, compactions included, counts for the subagent.
- **Today:** a request counts as a subagent's only if it carries the header itself. Compaction requests never carry it, even in a subagent's session (`technical-notes.md`, "Request headers"). So `attempts.tsv` counts a subagent's compactions as the frontier agent's tokens.
- **Why the session is enough:** every request, compactions included, carries its own session's id. The parser splits by `opencode.db`'s session tree and gets it right already.

**Blocked by:** None (can start immediately)

**Status:** done (2026-12-06)

- [x] A compaction request in a subagent's session counts for the subagent, one in the frontier agent's session for the frontier agent (laptop test).
- [x] For every trial in `trials/`, the ledger's frontier and subagent totals equal the parser's relay-side counts (`parser/tokens.py`) summed per agent. The comparison, with how many trials change, goes in this ticket's comments.
- [x] `uv run pytest` passes.
- [x] No cluster run of its own: the study check of deepening/04, which this ticket blocks, runs it.

**Read first:**

- `cluster/run/ledger.py` (`_tokens`), `cluster/run/README.md`
- `technical-notes.md`, "Request headers"
- `cluster/backend/tests/check_relay_record.py`, which already allows for compactions without the header

## Comments

**2026-12-02, from the architecture review** (your choice). Found while listing every reader of the relay's record (deepening/01). It's fixed before the pilot because `attempts.tsv` is written during it.

**2026-12-06, built.** `_tokens` first collects the sessions with any request that names a parent session, a request cut off before its token counts included, then counts every answered request of those sessions for the subagent and every other one for the frontier agent. A request without a session header counts by its own parent header, as before; the relay always sends both. Laptop tests (`run/tests/test_ledger.py`): a compaction request without the header in each agent's session (before the change the subagent's 3,300 tokens were the frontier agent's: frontier 7,810, subagent 220; now 4,510 and 3,520), a subagent's session known only by a request without counts, and a request without a session. The record-only tests share one helper now.

The comparison, on the 33 trial folders below `trials/` with a relay record (B, P0–P4 and the long-session trials, jobs 3440718 to 3492448): the ledger's frontier and subagent totals equal the parser's relay-side counts summed per agent (`SessionRow.relay_tokens`, grouped by `opencode.db`'s session tree) in all 33, and so do the four counts behind them. **No trial changes**: none of the 33 has a compaction (no compaction part in any `opencode.db`, and no request in a subagent's session without the parent header), so the old rule already gave the same split. Where the two can differ: a request whose session isn't in `opencode.db`, or that has none, counts for an agent in the ledger, while the parser leaves it out of both (`relay_unattributed`); there are 0 such requests in the 33. The rule matters once a subagent's context fills up, which the pilot's longer tasks may do.

**2026-12-06, the cluster run this ticket counted on:** deepening/04's study check, job 3690386 (`ALL OK`). The ledger wrote one row per attempt in every part, and the 5 attempts interrupted by the server outage kept their tokens (110 each). The stand-in trials have no compaction, so the rule itself rests on the laptop tests.
