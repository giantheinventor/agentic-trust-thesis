# 12: Full relay

**What to build:** The relay records everything the measures and stop reasons need. Per request: the status, whether the stream ended, the finish reason, the usage from the final chunk, the session headers and vLLM's per-request metrics (queue time and generation time). It also keeps what the offline cached/uncached split and the brief and return lengths need (ticket 26). It adds a per-trial `cache_salt`, so trials don't share cached prompts. It flags stuck requests: the same short phrase 8 or more times in the reasoning, or an answer cut off without a tool call (vLLM issue #56868). And it notices when a model server is down.

**Blocked by:** 07 (Model link: a sealed container reaches the model through forwarder and relay)

**Status:** done

- [x] Each request's record has the fields above.
- [x] Tests against a fake server cover a normal answer, an answer cut off at the length limit, a broken stream, a server that's down and a stuck pattern.
- [x] The `cache_salt` differs between trials and reaches the server.
- [x] Checked on the laptop against fakes, then on a real trial.

**Read first:**

- `decisions.md`: "What a container can reach" (the relay), "Choosing the frontier model" item 2, "Measures" (frontier idle time net of server queueing)

## Comments

**2026-11-23, built and checked on the laptop.**

- **Decisions:**
  - The stuck rule's "short phrase" is a piece of 2 to 100 characters repeated 8+ times back to back, with whitespace runs counted as one space. A run of one character doesn't count (`decisions.md`, "Choosing the frontier model").
  - Test seams: the relay process against the stand-in vLLM server, the stuck rule as a plain function, a cluster job against the real Qwen server, and a record check over a real trial.
- **Research (`technical-notes.md`):**
  - OpenCode 1.19.5 sends the session id in `x-session-affinity`, and the parent's in `x-parent-session-id`. The ids match `opencode.db`.
  - vLLM 0.34.0 puts its per-request timings on the stream's last chunk. It never sends the `cache_salt` back, so the cluster check proves the salt through the prompt cache.
  - vllm#56868 is still open.
- **What the relay does now (`cluster/backend/README.md`, "The model link"):**
  - the record's new fields: session, `cache_salt`, finish reason, tool calls, vLLM's `metrics`, `server_error`, `stuck`, `server_down`;
  - the prompt store, `prompts.jsonl` and `pieces.jsonl`;
  - chat bodies that aren't a JSON object are refused (400).
- **Review findings, fixed:**
  - a request holding half of a character (a lone `\ud83d` escape) crashed the handler;
  - a request cut off by the trial's end had no stuck flag;
  - an error answer was stored as an empty answer.
- **Review finding, measured and kept:** the stuck check runs in a thread. On 600,000 characters of reasoning, the event loop never waited more than 1 ms.
- **Within the rule:** a markdown table row with 8+ identical `|---` cells counts as stuck. That's rare in reasoning.
- **Still to do:**
  - the cluster job (`tests/check-relay.sh`), which shows that the salt reaches vLLM;
  - `tests/check_relay_record.py` over the next B trial (ticket 09). Then the last two boxes.

**2026-11-23, the record checked on a real trial.** `tests/check_relay_record.py` passed over ticket 09's B trial in job 3440823 (spack__spack-52244 on GLM, reward 1.0):

- 140 chat requests, all answered to the end; one session, the one in `opencode.db`;
- one `cache_salt` for all 140;
- every request stuck-checked: none stuck, and no server found down;
- finish reasons 139 `tool_calls`, 1 `stop`, each with the token counts and vLLM's timings: queue 0.2 s and generation 384.8 s in all, of 13.8 min agent time;
- the prompt store: 140 prompts, 426 pieces, none missing, 602 KB.

The prompt cache still works within a trial with the salt set: 7.64M of the 7.89M prompt tokens were cached (the job's `tokens-in-the-relay-record`). Still to do: the cluster job `tests/check-relay.sh`, which shows that another relay's salt finds nothing cached. Then the last box.

**2026-11-24, checked on the cluster: done.** `tests/check-relay.sh` passed in job 3441559, against Qwen in job 3441558 (`context/evidence/job-output/relay-check-3441559.txt`):

- the `cache_salt` reaches the server. The same 19,916-token prompt went through relay A twice and relay B once: 0 tokens cached the first time through A, then 19,584; through B, with another salt, 0. vLLM's `created_cache_tokens` shows that B wrote its own 19,584 tokens of cache (18 blocks of 1,088);
- each relay draws its own salt, and the real trial above had one salt for all its requests;
- the record of a real streamed agent turn has every field: finish reason `tool_calls`, 1 tool call, the token counts, vLLM's queue, generation and first-token times, and OpenCode's session headers. The prompt store has the tool call put back together;
- an answer cut off at 16 tokens is flagged stuck. A relay with no address file answers 503 and records `server_down`;
- the key is in none of the relays' files, and no relay was left running.
