# 17: Plugin: delegation rules

**What to build:** The first part of the protocol plugin: one file, offline, with no dependencies. It replaces the `task` tool's description with the neutral one. It rejects a second handover while one is running, and every attempt to resume an earlier subagent session (`task_id`). In the P variants it locks the frontier agent's `edit`, `write` and `apply_patch` until its first `implement` handover has returned; in P3, test files are exempt from the lock. Every rejection is logged with a clear message to the frontier agent.

**Blocked by:** 16 (Variant configs: all six from one template)

**Status:** done (2026-11-30)

- [x] In a P0 trial, the frontier agent's tool list shows the neutral description. The final tool list is dumped once per variant.
- [x] Constructed checks show: an edit before the first `implement` return is refused, and allowed after it; in P3 a test-file edit is allowed during the lock; a second simultaneous handover and a `task_id` resume are refused.
- [x] All refusals are in the logs.

**Read first:**

- `decisions.md`: "Agents and tools" (edit lock, neutral task description), "Protocol enforcement"
- `technical-notes.md`: "Plugin hooks"

## Comments

**2026-11-24, from ticket 11: remove the edit rule.** Until this plugin, `p0.json` (and ticket 16's P variants) refuses every edit of the frontier agent's own tools with `"edit": { "**": "deny" }`, because with the lock in the prompt only, the 4-bit GLM handed nothing over (job 3454152). That rule never lifts; take it out when the plugin's lock takes over, so the frontier agent gets its edit tools back after the first `implement` return, as `decisions.md` says (`cluster/bundle/README.md`, "The edit rule").

**2026-11-30, built; waiting for the cluster runs.** Checked on the laptop: `uv run pytest` (423 tests), the plugin's own tests under Node (`node --test bundle/tests/protocol.test.mjs`, 20) and the type check. The ticket is done once `backend/tests/check-plugin.sh` ends with `ALL OK` and one real P0 trial passes `check_trial.py`'s new lines (commands in `cluster/backend/README.md`, "On the cluster, the protocol plugin" and "… a real P0 trial with the plugin").

- **Your choices (2026-11-30):**
  - **Resuming is allowed**, in every variant and any role, in place of "rejects … every attempt to resume". Refusing every resume would make each follow-up a cold start and inflate the subagents' tokens in every P variant. **Only in P4, `test` and `implement` never share a session**, in either direction: P4's `implement` subagent is a separate one. The rule touches only the `test` role, which only P4 has. `task_id` stays in the tool's parameters. `decisions.md`, "Protocol enforcement", has it.
  - **The cluster check runs on a CPU node against a scripted model now, then one real P0 trial.** The scripted check needs no server job and has its own bundle copy and address files, so it can't disturb another job.
- **This ticket's calls:**
  - **B loads no plugin:** it has no task tool and no lock. `b.json` stays byte for byte as it was.
  - **Only a returned `implement` handover lifts the lock.** A failed one ("Subagent failed") returned nothing, so the lock holds. If every Qwen `implement` handover of a trial failed, the frontier agent would stay locked; ticket 19 handles failed handovers. You confirmed it (2026-11-30).
  - **A `task_id` naming the frontier agent's own session is refused.** OpenCode would resume any session it names (`tool/task.ts`), and a subagent would then run inside the frontier agent's waiting session.
  - **The configs' edit rule is gone** (the comment above): the frontier agent's rules let it edit anywhere but `/logs`, and the lock is the plugin's.
  - **The texts are ticket 02 drafts:** the neutral description, `bundle/prompts/task.md`, and the refusal messages in the plugin. Ticket 02 has a comment.
  - **The plugin's log** is `/logs/agent/protocol.jsonl`, `agent/protocol.jsonl` in a trial folder.
- **What's built:**
  - `cluster/bundle/plugin/protocol.js`: the plugin. `bundle/README.md`, "The protocol plugin", says what it does, through which hook, and quotes the refusals.
  - `bundle/variant_configs.py`: P0–P4 load it with their options: the description in all five, P3's test files exempt from the lock, P4's `test` and `implement` in separate sessions. `setup/build-bundle.sh` copies `plugin/` into the bundle.
  - `backend/tests/check-plugin.sh` and `check_plugin.py`: the cluster check. Per variant, one sealed container and OpenCode run as Harbor runs it, against `scripted_model.py`'s stand-in, which plays a scenario of tool calls. It checks each call's outcome in `opencode.db`, the plugin's log against what the agent got (box 3), the subagent sessions, and the tool list from the relay's prompt store (box 1, dumped to `tools-<variant>.json`). Box 2's cases are all in it: edits refused until the first `implement` return and through `explore` and `test` returns, then allowed; P3's test file open during the lock; two simultaneous handovers; resumes, refused into the frontier agent's own session and in P4 across `test` and `implement`.
  - `check_trial.py`, in a P variant: the plugin ran with the variant's options, its refusals match the agent's, the tool list is the neutral one, and no edit ran before the first `implement` return but on an exempt path (a check now, information before). B's lines are unchanged. `check-trial.sh` prints the tool list.
  - `backend/tests/tool_list.py`: the frontier agent's tool list from any trial's relay record.
- **Ticket 14 isn't touched:** `b.json` and `base.md` are as they were, the scripted check uses no server job, no share address file and not the share's bundle, and `check_trial.py` checks B as before. Ticket 14's chain has ended (jobs 3486251 and 3486253, both `ALL OK`). The real P0 trial needs a server job, so it waits only while another server job serves, ticket 14's included should it need more trials.
- **Found in the 1.19.5 source** (`technical-notes.md`, "Plugin hooks"):
  - a path plugin must default-export `{id, server}`, and gets its options from `[path, options]` in the config; a relative path counts from the config's folder;
  - a throw in `tool.execute.before` fails the call before the tool runs; for `task`, before the child session exists;
  - the tool calls of one answer run at once, so two task calls overlap;
  - `chat.params` names the agent of every model call, `compaction` included;
  - `opencode debug agent --tool` runs tools without the plugins' hooks, so ticket 16's config check doesn't see the lock.
- **The real OpenCode on the laptop:** running the macOS build of OpenCode 1.19.5 against the stand-in was blocked here (downloading and running a program needs your permission). The plugin is tested under Node, with its hooks called in OpenCode's order; the cluster check is the first run inside OpenCode.
- **The review** (standards and spec, two separate reviewers):
  - Fixed:
    - the ticket's status and this comment;
    - "trial" rather than "run" in the checks' names;
    - sources for three OpenCode facts;
    - one `plugin_options()` in the template;
    - the stand-in reuses the tests' `sse` and `text_of`;
    - the refusal start and rule names tied to the plugin's by a test;
    - a few names;
    - a refused resume into the frontier agent's own session, now played in OpenCode (the stand-in reads the session from the relay's record);
    - a check that refused calls start no subagent session;
    - the tool list a pass/fail check in real trials;
    - a failed handover ended as OpenCode records its error (`event` hook), not only at the caller's next step.
  - Kept:
    - the scripted model's own stream and server, which differ from `model_fakes`' stand-in;
    - `TrialLogs` reading `opencode.db` itself, since the check's runs have no `result.json`;
    - "task call" for a call that may never become a handover (a glossary gap, left for `GLOSSARY.md`);
    - `separate_sessions` as a list.

**2026-11-30, the plugin check passes (job 3486525):** `context/evidence/job-output/plugin-check-3486525.txt` ends with `ALL OK`. Waiting for the real P0 trial (box 1).

- **Box 2:** in OpenCode itself, with each variant's config and the scripted model, every call ended as its scenario says:
  - the frontier agent's `write` and `edit` were refused until the first `implement` return, through an `explore` return in P0–P2 and through `test` returns in P4, and ran after it;
  - in P3 the repo's test file was written during the lock, and a test file's name in `/tmp` was refused;
  - of two task calls in one answer, `implement` ran and `explore` was refused, in P0, P1 and P2;
  - resumes, the box's `task_id` case under your new rule: `explore` resumed and `implement` in that `explore` session both ran and continued that session; a `task_id` naming the frontier agent's own session was refused; in P4, `implement` in a `test` session and `test` in an `implement` session were refused, and `test` resumed its own.
  - Every refused task call started no subagent session, and the `implement` subagent's own write ran during the frontier agent's lock.
- **Box 3:** every refusal the frontier agent got is in the plugin's log, with its call and message, and the other way round: 5 each in P0–P2, 2 in P3, 4 in P4.
- **Box 1, part:** the tool list of each variant's first request, from the relay's prompt store, is in `checks/plugin/3486525/tools-<variant>.json`. P0–P4 sent the same 9 tools with the neutral description, each with its own roles listed after it; B sent 8 and no task tool. The real P0 trial (running) shows it in a trial.
- **The log's 3,709 warnings** come from `cp -a`, which couldn't keep the share's access lists (ACLs) in node RAM. Harmless; the copy now uses `cp -R`.

**2026-11-30, done: the real P0 trial passes (jobs 3486541–3486543).** The logs are in `context/evidence/job-output/` (`build-bundle-3486541.txt`, `p0-servers-3486542.txt`, `p0-trial-3486543.txt`). The trial job ends with `ALL OK`.

- **Box 1:** the P0 trial's frontier agent got the neutral description, with `explore` and `implement` listed after it, and not OpenCode's (`p0-tool-list`). Its 9 tools are in `checks/p0-trial/3486543/tools-p0.json`, the same as the plugin check's P0 run sent. With that check's list per variant (job 3486525), every variant's tool list is dumped.
- **The config check** passes with the plugin: `opencode debug config` gives back every key of `p0.json`, the plugin as the bundle's file with its options. The frontier agent's rules let it write anywhere but `/logs`.
- **The trial:** reward 1.0, 12.1 min of agent time.
  - The plugin loaded once, with P0's options and the description file's text.
  - GLM's one edit before handing over was refused by the lock, and in the plugin's log.
  - Then one `implement` handover: 36 steps, 126 s, 2.67M tokens. It changed 4 files.
  - After the return, the frontier agent's 5 edit-tool calls all ran, as the lock allows. No edit ran before the return, and no file changed before it by any tool.
  - The parser agrees with the relay (117 requests), and the manipulation check passes. The reasoning went back every time (41 of 41, 35 of 35).
- **For information, for ticket 26:** the frontier agent edited the code itself after the subagent's return, which the plugin now allows. Under ticket 11's edit rule it couldn't.
