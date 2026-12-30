# 10: Token accounting: parser totals match the relay

**What to build:** A first parser for `opencode.db`, the measures' source of truth. It reads the session tree (`parent_id`), the agent and model of each session, and sums the `step-finish` tokens (input, cached input, output, reasoning) per session and per agent. Its totals agree with the relay's record of the same trial; a mismatch is flagged.

**Blocked by:** 09 (First B trial end to end, with Qwen standing in for GLM)

**Status:** done (2026-11-24)

- [x] For every trial so far, the per-agent totals from the database match the relay's, or the difference is explained.
- [x] Reasoning tokens are counted.
- [x] The output is one row per trial and one per session, in a form the later parser tickets (25, 26) build on.
- [x] Tested on the laptop with the copied-out databases.

**Read first:**

- `decisions.md`: "Measures" (source of truth)
- `technical-notes.md`: "Tokens and logs"

## Comments

**2026-11-24, done: all three trials agree with the relay, call by call.** The parser is `cluster/parser/tokens.py`, explained in `cluster/parser/README.md`. Its run over the three B trials copied to the laptop (jobs 3440718, 3440823 and 3451860, all GLM) is in `context/evidence/token-accounting/`.

- **What it reads:**
  - From `opencode.db`: the session tree, each session's agent and model, and each model call's `step-finish` tokens.
  - From the relay's record: each request's session, the model that answered it, and vLLM's counts.
  - From `result.json`: the task and the reward.
- **The four counts:** input without the cached part, cached input, output without reasoning, and reasoning. Their sum is the context processed, which equals vLLM's prompt plus completion tokens. The relay's counts are split the same way (input = prompt − cached, output = completion − reasoning). I checked this mapping against OpenCode 1.19.5's source (`session/session.ts`, `getUsage`).
- **How the two sides are held against each other:** each step is paired with the relay request of the same session that has the same four counts. A trial disagrees when anything is left unpaired, or when a relay request with tokens belongs to no session in the database. It also disagrees when its database or relay record is missing, or the database holds no session. Leftover calls are named in the trial's `flags`, by part id or request number.
- **Flagged without making the trial disagree:**
  - a step stored without counts;
  - a request cut off before vLLM's last chunk;
  - a half-written line in the record;
  - a request answered by another model than its session's;
  - a second root session.
- **Compaction calls** are steps in the session they compact (in a message with agent `compaction`), so they count for that session's agent. Their requests carry the session id but no parent id. Neither B trial compacted.
- **The tables:**
  - `trials.tsv`, one row per trial: the four counts and their total for the frontier agent and for all subagent sessions, `relay_agrees` and `flags`;
  - `sessions.tsv`, one row per session: the same from both sides, with its agent, role and model.

  Each column is explained in `tokens.py` (`TrialRow`, `SessionRow`), for tickets 25 and 26.
- **The result, all three trials:**
  - one frontier session, the same one in the database and in the relay's record;
  - every call answered by the 4-bit GLM;
  - every step paired with a request: 166, 140 and 190 calls. Every call has a different set of four counts, so no call can pair with the wrong request, and the steps match the requests in order too;
  - nothing flagged, exit 0.
- **The totals (context processed):** 11,428,467, 7,925,954 and 13,744,020 tokens. Reasoning was 24,055, 22,451 and 29,185 tokens: 59 to 62% of the completion tokens (reasoning plus output).
- **Laptop tests:** 15 tests in `parser/tests/test_tokens.py`, on hand-made trial folders: a one-session trial, a subagent session, a compaction call, leftover calls on either side, requests of no session, missing counts, a half-written line, a missing database or record, an empty database, two root sessions, a request answered by the wrong model, and the command with its two tables. The whole suite (117 tests) and the type check pass.
- **The review:**
  - One bug, fixed: a trial with neither a database nor a relay record came out as agreeing.
  - Kept as it is: `check_relay_record.py`, `check_frontier_output.py` and `check_b_trial.py` each copy the database before opening it, as the parser does. They belong to tickets 12, 05 and 09.
- **Copying trials to the laptop:** the command is in `cluster/parser/README.md`. It copies only `result.json`, `model-link/` and the database, into `trials/`, which git ignores (94 MB for these three).
