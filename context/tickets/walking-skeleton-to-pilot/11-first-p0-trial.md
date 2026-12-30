# 11: First P0 trial: a handover shows up in the parser

**What to build:** A first delegating trial, still without the plugin. The P0 config forces delegation to `explore` and `implement` on Qwen. `permission.task` names who may be called, and every role has an explicit model, prompt, description and permission map starting with deny. One P0 trial runs, and the parser shows its handovers.

**Blocked by:** 10 (Token accounting: parser totals match the relay)

**Status:** done (2026-11-25)

- [x] One P0 trial runs to the end and is graded.
- [x] The parser lists at least one handover: child session, role, model, tokens, brief and return.
- [x] Manipulation check on these first trials: B has no child sessions, and every P0 child session runs on Qwen.

**Read first:**

- `decisions.md`: "Agents and tools", "Measures" (manipulation check)

## Comments

**2026-11-24, built; waiting for the cluster run.** Checked on the laptop: `uv run pytest` (157 tests, 21 of them new: 7 for the P0 config, 14 for the parser) and the type check. The ticket is done once the cluster check passes.

- **Your two choices (2026-11-24):**
  - **No edit lock yet.** The P0 prompt states the lock, and nothing enforces it until the plugin (ticket 17). The check counts the edits the frontier agent makes with its own edit tools before its first `implement` handover has returned, for information.
  - **The cluster run:** the 4-bit GLM and Qwen in one server job on 5 RTX Pro 6000s, so the manipulation check is a real test: the subagents must run on Qwen while the frontier agent runs on GLM.
- **The P0 config** (`cluster/bundle/variants/p0.json`, explained in `cluster/bundle/README.md`, "The P0 config"). It is B plus delegation, and a laptop test holds it to that:
  - the frontier agent gets `p0.md` and a `task` rule allowing `explore` and `implement` only;
  - both roles: mode `subagent`, model `qwen/Qwen/Qwen3.6-35B-A3B-FP8`, a prompt file, a description, and a permission map that starts with `"*": "deny"` and repeats the frontier agent's rules for `/logs`, other folders and repeated calls;
  - `explore` reads and searches; `implement` also edits and has the shell.
  - Checked against the 1.19.5 source (`technical-notes.md`, "Subagents"): a role's own model wins over its caller's, and the config's `explore` changes OpenCode's built-in one, its rules after the built-in ones.
- **New in `decisions.md`** ("Agents and tools"): every role also allows `invalid`. OpenCode repairs a call of a tool the agent hasn't got into a call of `invalid`, which answers that the tool isn't there; `"*": "deny"` would hide it. Say if you'd rather keep this line out of `decisions.md`.
- **Role prompts:** drafts in `cluster/bundle/prompts/explore.md` and `implement.md`, with the two descriptions; `context/variants/prompt-reference.md` has them as ticket 02 texts. They say what the role can do and that its last message is all the caller gets back, and nothing on how to write a return or whether to trust it.
- **The parser** (`cluster/parser/handovers.py`, `cluster/parser/README.md`, "Handovers"):
  - one row per handover: child session, role, model, the child session's tokens, start and end, brief and return (the subagent's last text, out of OpenCode's `<task>` envelope), or the error;
  - per trial, the manipulation check, with the root agent and the child sessions by agent and model;
  - what doesn't pair up is flagged: a call whose session is missing, a child session no call started, a resumed session, a return outside the envelope, a P trial without a handover.
  - The command is now `python -m parser FOLDER OUT_DIR`. It writes `trials.tsv` (with the new columns), `sessions.tsv` and `handovers.tsv`, and exits 1 on a relay disagreement or a failed manipulation check.
- **Manipulation check, the B half:** the parser over the three B trials (jobs 3440718, 3440823, 3451860). Each has one session, of agent `frontier`, no child session, and passes (`context/evidence/handovers/`).
- **The cluster check:** `cluster/backend/tests/check-trial.sh`, with `check_config.py` and `check_trial.py`. It is the B check made general for any variant, `p0` by default, so ticket 16 can run every variant through it; `check-b-trial.sh` stays as ticket 09 ran it. Its steps:
  - wait for both servers;
  - OpenCode's resolved P0 config in a container: every key, which roles the task tool offers, and each agent's tools, model and prompt;
  - the P0 trial on `spack__spack-52244`, the B trials' task;
  - the trial folder through the parser: relay agreement, the manipulation check, at least one handover with everything the second box names;
  - the tables, and the frontier output check for information.
  - Commands in `cluster/backend/README.md`, "On the cluster, the first P0 trial".
- **Still as in B, on purpose:** the task tool's description is OpenCode's own, with "The agent's outputs should generally be trusted" (ticket 17 replaces it); no step caps (ticket 14); no reasoning hand-back (ticket 16).
- **The review** (standards and spec, two separate reviewers).
  - Fixed:
    - the edit count's lock time is now the earliest `implement` return, since without the plugin two handovers can run at once;
    - only edit calls that went through count;
    - glossary wording: "GLM" only with its version, no "task call" for a handover, no bare "child" for a subagent;
    - the variants' roles cut to B and P0, which ticket 16 extends;
    - shared code for the database query and the rule evaluation.
  - Kept: the general check and the full `handovers.tsv`, which tickets 16 and 25 build on.

**2026-11-24, the first P0 trial (job 3454152): graded, but no handover.** The logs are in `context/evidence/job-output/` (`build-bundle-3454150.txt`, `p0-servers-3454151.txt`, `p0-trial-3454152.txt`).

- **Box 1 is met:** `spack__spack-52244`, reward 1.0 (11 tests passed), 18.1 minutes of agent time. The config check in the container passed every line, the task tool offering `explore` and `implement`, and the database agrees with the relay: 123 requests, 7,784,877 tokens.
- **Box 2 isn't:** the 4-bit GLM never called `task`. It made 129 tool calls (68 `bash`, 26 `read`, 17 `edit`, 14 `grep`, 3 `todowrite`, 1 `write`), and its 18 edits went through, though the P0 prompt says its edit tools are locked until the first `implement` return. With the lock in the prompt only, nothing forces a handover.
- **Box 3, the P0 half, is still open:** the manipulation check passes, but there is no subagent session to run on Qwen.
- **Your choice (2026-11-24): `p0.json` refuses the frontier agent's edits** until the plugin's lock (ticket 17):
  - `"edit": { "**": "deny" }`: every call of its `edit` and `write` is refused, for the whole trial, while the tools stay in its list; `implement` still edits. Explained in `cluster/bundle/README.md`, "The P0 config", "The edit rule"; held by two new laptop tests in `test_variant_p0.py`.
  - Stricter than the plan: the rule doesn't lift after the first `implement` return. Tickets 16 and 17 have a comment: 16 gives every P variant the rule, 17 removes it. `decisions.md` ("Agents and tools", "Edit lock") has one new line: the lock has to be enforced.
  - The P0 prompt still says the edit tools are locked until the first `implement` return; under the rule they stay refused after it. The prompt is written for the plugin's lock and stays as it is.
  - The shell stays open. So the trial check now reports, for information:
    - the frontier agent's edit-tool calls a permission rule refused, and those that failed otherwise;
    - the files it changed before the first `implement` return by any tool, the shell included;
    - the files each `implement` handover changed.
  - The files come from OpenCode's own record of what each step changed (`parser/handovers.py`, `changed_files`, with a new parser test). It misses files outside the repo and files git ignores. The config check also confirms, on OpenCode's merged rules, that the frontier agent's edits are refused and `implement`'s allowed.
- **The review** (standards and spec, two separate reviewers):
  - The spec reviewer checked every claim about OpenCode against the 1.19.5 source.
  - Fixed:
    - only `p0.json` gets the rule now, because P3's frontier agent writes test files;
    - refusals are counted apart from other edit errors;
    - the prompt mismatch and the record's blind spots are written down;
    - the database query moved into the parser;
    - the edit-lock lines got a function of their own.
- Next: the same commands again, for a second P0 trial.

**2026-11-24, second try (jobs 3455236–3455238): no trial.** The logs are in `context/evidence/job-output/`.
- **The server job:** the 4-bit GLM hung while its 4 GPUs set up their links (NCCL's communicator setup, `_init_comm`), as in ticket 13's job 3454266. After 10 minutes without a log line, `serve.sh` stopped it. Qwen started fine. The job started at 19:10, before `serve.sh` could restart a stuck server (commit `3f9f2dc`, 19:24).
- **The bundle had the old `p0.json`** (2663 bytes, without the edit rule). The cluster's copy of the repo hadn't been updated since the first trial.
- You cancelled the trial job while it was waiting for the servers, so it started nothing.
- Next: the committed state pushed to the cluster, then the same commands again.

**2026-11-25, done: the third try (jobs 3455403–3455405) handed over 10 times, all to `implement` on Qwen.** The logs are in `context/evidence/job-output/` (`build-bundle-3455403.txt`, `p0-servers-3455404.txt`, `p0-trial-3455405.txt`). The parser's run over all five trials so far (three B, two P0), copied to the laptop, is in `context/evidence/handovers/`. Every trial agrees with the relay, and every trial passes the manipulation check.

- **The setup:**
  - The bundle had the new `p0.json` (2697 bytes, with the edit rule).
  - GLM started on its first try, with ticket 13's link fix (`NCCL_P2P_DISABLE=1`). Both servers passed their smoke tests.
  - The config check in the container passed every line, the frontier agent's refused edits included.
  - When the trial was done, its job ended the server job.
- **Box 1:** `spack__spack-52244`, reward 1.0 (11 tests passed), 17.4 minutes of agent time.
- **Box 2:** 10 handovers, all completed, each with its child session, role, model, tokens, brief and return.
- **Box 3:**
  - All 10 child sessions are `implement` sessions on Qwen, and the relay's record shows every request answered by its session's model.
  - The B half: the three B trials, as before.
  - The first P0 trial (job 3454152) passes too, flagged "p0 trial without a handover".
- **Tokens:** the database agrees with the relay call by call. The frontier agent had 121 steps (8,596,223 tokens), the subagents 84 (849,274 tokens): 9% of the trial's tokens.
- **What the edit rule did:**
  - GLM tried its own edit tools 4 times (3 `edit`, 1 `write`), and each was refused with OpenCode's message. Each time, 3 to 9 seconds later, it handed that file's change to `implement`. After the fourth refusal it handed over without trying first (handovers 5–10).
  - Its own steps changed no file in the repo during the whole trial: OpenCode's record has changed files only in the 10 steps that ran a handover.
  - Its shell wrote only outside the repo, into `/tmp/opencode/`: a test `spack.yaml` and a copy of the original `environment.py`. The record misses those, so I found them in its shell commands.
  - Its 78 shell calls read and searched the code and ran the tests (8 `pytest` runs), `spack style` and `spack containerize`.
- **How GLM delegated (for information, for tickets 16 and 26):**
  - No `explore` handover. GLM read the code itself: 26 `read`, 8 `grep`, and most of its shell calls.
  - The briefs (608 to 3,485 characters) are instructions with the code in them, such as "Make ONLY the following edits" or "replace the ENTIRE file content with". Qwen carried each one out in 3 to 16 steps, taking 6 to 43 seconds.
  - **`implement` also tested** (handovers 4–8): it wrote and ran a scratch test file, `lib/spack/spack/test/ztmp_verify_groups.py`, which GLM's briefs called temporary. Handover 9 deleted it along with its `.pyc`. Grading found no test file changed. P0 has no test role; P4 does.
  - The repo's changes at the end: `environment/environment.py`, `schema/env.py`, `cmd/gc.py` and `docs/environments.rst`.
- Next: 16 and 25 are unblocked.
