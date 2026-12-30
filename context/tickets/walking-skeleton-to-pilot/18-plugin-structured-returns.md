# 18: Plugin: structured returns for P2–P4

**What to build:** The plugin's checks on briefs and returns:
- **Brief check (P2–P4):** a brief with a template section missing or empty is rejected. It starts no subagent, the frontier agent gets an error and resends, and the rejection is logged.
- **Result file (P2–P4):** before each handover the old `/handover/result.json` is deleted. After it, the file is read, checked against the return JSON Schema (Ajv, bundled), copied to `/logs`, and the frontier agent receives the checked JSON.
- **Unusable returns** get up to 3 re-prompts. In P0/P1, all tools are off for that turn, with the fixed message. In P2–P4, the re-prompt includes the checker's error. After the third re-prompt the handover is a report failure, and the frontier agent gets the fixed message plus the subagent's last text.
- **TEST** whether writing can be limited to the result file during a re-prompt. If not, code changes made during a re-prompt are flagged.

**Blocked by:** 02, 17 (Prompts and protocol texts; Plugin: delegation rules)

**Status:** done (2026-12-02)

- [x] In a P2 trial with valid briefs and returns, the frontier agent receives the checked JSON, and a copy is in `/logs`.
- [x] Constructed cases: a brief missing a section is rejected and starts no subagent; an invalid result file gets re-prompts with the checker's error; after the third, a report failure.
- [x] A P0/P1 empty return gets a re-prompt with tools off.
- [x] Rejections, re-prompts and report failures are logged per handover.

**Read first:**

- `decisions.md`: "Protocol enforcement", "Returns"

## Comments

**2026-12-01, from ticket 02: the texts and schemas are drafted, per role.**
- **Two schemas** (your choice): `bundle/prompts/return.schema.json` for `implement` and `test` (`status`, `summary`, `files_changed`, `commands`, `open_problems`), `bundle/prompts/explore-return.schema.json` for `explore` (`status`, `findings`, `relevant_files`, `open_problems`). Check each handover's file against its role's schema. Plain JSON Schema with no `$schema` line, so Ajv's default class (draft-07) reads both; checked with Ajv 8.20 in strict mode.
- **The hand-written returns** are in `bundle/tests/returns.json`: 15 cases, each with its schema and whether it must pass. Make them a test with the Ajv you bundle; all 15 came out right on the laptop with Ajv 8.20 (ticket 02's comment of 2026-12-01).
- **The role prompts in P2–P4** are new files that end "…as JSON that matches this schema:". Each role's config prompt is that file, then the role's schema, then `result-file-end.md`, as `{file:…}` references in one string (`{file:…}` escapes the text, as for `p2.md`'s quotes):
  - `explore`: `explore-result-file.md` + `explore-return.schema.json`;
  - `implement`: P2 `implement-result-file.md`, P3 and P4 `implement-no-test-files-result-file.md`, + `return.schema.json`;
  - `test` (P4): `test-result-file.md` + `return.schema.json`.

  P0 and P1 keep `explore.md` and `implement.md`. Once the configs use the new files, `implement-no-test-files.md` and `test.md` are unused: delete them. Check the resolved prompts with `opencode debug config`. `backend/tests/test_variant_configs.py` expects every role prompt to be one `{file:…md}` (line 149) and names the implement files per variant (line 247): both change with it.
- **Re-prompts:** Ajv's message for an extra field ("must NOT have additional properties") doesn't name it. Add the name from the error's `params.additionalProperty`, so the subagent knows what to take out.
- **Per-handover result files and parallel `explore`** are ticket 34, after this one. Build the result file for one handover at a time here.

**2026-12-01, built, cluster run pending.** The plugin is now four files in `cluster/bundle/plugin/`: `protocol.js`, `brief.js` (the brief check), `returns.js` (returns, re-prompts, report failures) and `ajv.js` (Ajv 8.20.0 in one file, made reproducibly by `cluster/bundle/ajv/build.sh`). `cluster/bundle/README.md`, "The protocol plugin", has every rule; `technical-notes.md`, "Plugin hooks", what OpenCode's source says about it.
- **The brief check** is option `brief_sections`, the result file `result_file`, the schemas `return_schemas` (per role). P0 and P1 have them empty; they only get the re-prompt for an empty return.
- **The configs** use the P2–P4 role prompts with the schema and `result-file-end.md`; `implement-no-test-files.md` and `test.md` are deleted.
- **The TEST: writing can be limited.** During a P2–P4 re-prompt the plugin refuses every call but `read`, `glob`, `grep` and writes of the result file, the shell included, so no code change needs flagging. The tools stay in the list, so the model server's cached prompt still fits.
- **P0 and P1's "all tools off"** is set on the re-prompt's own message, not with the prompt's `tools`: OpenCode keeps those as the session's permissions for good, and a resumed session would have no tools (read in the source; the cluster check resumes a re-prompted session).
- **Ticket calls, for you to confirm:**
  - **A report failure counts as a return.** It lifts the edit lock, and in P4 counts as the returned `test` handover and awaits its verdict. The reason: otherwise a frontier agent whose subagent keeps writing invalid files stays locked, in P2–P4 far more easily than in P0 and P1. The cost: in P4 a `test` subagent that never returned a valid file still opens the way to `implement`, once a test file has changed.
  - **A re-prompt whose model call fails counts as one of the three,** and what it said until then is no return.
  - **The report failure's last text** is the last text of the handover's own steps, not of the last message only: in P0 and P1 that one is empty by definition.
- **On the laptop:** 72 tests of the plugin under Node, all 15 hand-written returns with the bundled Ajv among them, and 861 Python tests; deliberately broken versions of the plugin each fail a test. The code review (standards, spec) found, among others, that a P0 re-prompt which failed midway handed over its partial text, and that the cluster check would have passed without the forbidden calls being tried; both fixed with a test. Open: a P0 or P1 re-prompt in which OpenCode compacts the session gets its tools offered again (calls are still refused), and a result file over 50 KB reaches the frontier agent whole.
- **Not run:** OpenCode itself. Nothing of this has run inside OpenCode yet; the plugin check (`backend/tests/check-plugin.sh`, `backend/README.md`, "On the cluster, the protocol plugin") has the constructed cases: P0 and P1 empty returns, P2 rejected briefs, an invalid file corrected in a re-prompt, a report failure, and resumes afterwards.

**2026-12-01, the plugin check passes (job 3491662), the real P2 trial is still to come.** `ALL OK` on the first try, all six variants, inside OpenCode 1.19.5 (`context/evidence/job-output/plugin-check-3491662.txt`; `cluster/backend/README.md`, "On the cluster, the protocol plugin", says what it shows).
- **Box 2:** P2's two bad briefs were rejected (`brief-template`) and started no subagent. An invalid result file got a re-prompt with the checker's error and was corrected; one that stayed missing or invalid became a report failure after three, with the subagent's last text ("I give up.").
- **Box 3:** in P0 and P1 the empty return's re-prompt offered no tools, by the relay's record of the requests, and its answer was the return. One that stayed empty became a report failure. The re-prompted session, resumed later, had its tools again.
- **Box 4:** every unusable return (`no-text` 5 in P0 and in P1; `no-file` 1 and `schema` 4 in P2), re-prompt, report failure and rejection is in the log under its handover's call id, as `opencode.db` has them.
- **The TEST:** in P2's re-prompt the write of a source file and the shell command were refused, a read was not, and the source file isn't in the handover's `after.diff`.
- **Box 1 stays open:** every valid return in P2, P3 and P4 was the saved copy's JSON, but the model was scripted, so it isn't a trial. The chain for real P2, P3 and P4 trials is in `cluster/backend/README.md`, "On the cluster, the returns in real trials". It also compares the resolved role prompts (`check_config.py`), as ticket 02's comment asks.
- **Not shown on the cluster:** a result file that isn't JSON, and a compaction during a re-prompt (on the laptop only the first).

**2026-12-01, the real trials pass (jobs 3491676–3491678); one finding is open.** `ALL OK` for P2, P3 and P4 on `spack__spack-52244`, reward 1.0 in all three (`context/evidence/job-output/variant-trials-3491678.txt`; `cluster/backend/README.md`, "On the cluster, the returns in real trials").
- **Box 1:** P2's one brief was accepted and its `implement` return was usable the first time; the text the frontier agent got is the saved copy's, with the role's fields and status. The same holds for P3's handover and P4's four. The resolved role prompts are the files' (ticket 02's comment).
- **Re-prompts with the real subagent:** P3 two (`no-file`, then `schema`), P4 one (`no-file`), all in `implement` or `test` handovers that then returned a valid file; no report failure, no rejected brief.
- **Open: the subagent also writes a result file inside the repo.** `result.json` in P2, `handover/result.json` in P3 and P4, by OpenCode's record of the files each step changed. `decisions.md` says the file never enters the code change. The check only lists this, so `ALL OK` doesn't cover it. Not known yet: which call wrote it, whether it caused the two `no-file` re-prompts, and whether it is in the saved diffs and the final code. The ticket stays in progress until the trial folders have been read.
- **Also open, not this ticket's code:** P4's `implement` steps changed the three contract-test files, and P3's `pytest.ini` and `pytest_plugin.py`. A `git stash` and `git stash pop` would show the same way and leave nothing behind; `implement` ran exactly that in the P4 trial of job 3486021. The trial folders tell.
- **A report failure counts as a return** (your answer, 2026-12-01): a single unusable return gets a re-prompt; after the third re-prompt it counts as a return. That is as built: the first return plus up to 3 re-prompts. The other two ticket calls above are still for you to confirm.
- **Ticket 02's files** are committed (`fba7f0f`). A fresh checkout of it passes 861 Python and 72 Node tests, and the job's bundle holds the same plugin, prompt and variant files.

**2026-12-01, the trial folders read (`trials/variants/3491678/`, not in git): the result file went into the repo because the subagent put `/testbed` in front of its path.** This answers the two open points above.
- **Every subagent session did it first.** P2's `implement` wrote `/testbed/result.json` and copied it to `/handover/` with its shell; P3's and P4's `implement` wrote `/testbed/handover/result.json`, and both `no-file` re-prompts come from that. P4's `test` tried that path too, three times, was refused by its permission rules, and then used `/testbed/../handover/result.json`. Nothing in the subagents' reasoning mentions a choice: after 50 to 240 steps in `/testbed`, they write the path as one in the repo. P3's `schema` re-prompt is separate: the file had the schema's own `type`, `properties` and `required`.
- **The file is in the saved diffs:** in `implement`'s `after.diff`, and in later ones until the frontier agent deletes it, which it did in all three trials (a shell call with `rm`). The final code is clean in all three.
- **Why it matters.** The stray file can only come up in P2–P4. In P4 that `rm` is the only change the frontier agent made to what `implement` returned (the later `test` handover changed test files only), so by "kept, or changed" (`analysis-plan.md`) the return would count as changed. The file would also count as code the subagent wrote.
- **Contract tests: not edited by `implement`.** P4's three test files are the same in its `before.diff` and `after.diff`; `git stash` and `git stash pop`, run twice, made them show. P3's contract file is unchanged too.
- **P3's `pytest.ini` and `pytest_plugin.py` are real changes.** Its contract test file lacked an import (`ev`), which `implement` may not fix there, so it supplied it through a pytest plugin. It also changed `database.py`, `package_base.py`, `asp.py` and `reuse.py`. The frontier agent reverted all of these. The test-file patterns cover neither file; for ticket 26 and the pilot to look at, not this ticket.
- **Proposed fix, for you to decide:** (1) the four P2–P4 role prompts and the re-prompt say that the path is outside the repository and not below `/testbed`; (2) after each subagent turn, before the diffs are saved, the plugin moves a result file it finds at `/testbed/result.json` or `/testbed/handover/result.json` to the handover's folder in `/logs` and logs it, if it is new in this handover, untracked, and JSON with a `status`. It doesn't become the return; a missing `/handover/result.json` still gets its re-prompt. (3) `check_trial.py` fails if a saved diff still has one.

**2026-12-01, part 1 of the fix built (your choice): the prompts say where the path is.** The four P2–P4 role prompts end: "…as JSON that matches the schema below. The file is outside the repository: its path starts with /handover, not with /testbed. The schema:", and the P2–P4 re-prompt has the same sentence. It names no wrong path in full, so the model has none to copy. Whether it is enough is only seen in a real trial. Parts 2 and 3 are for you to decide.

**2026-12-02, parts 2 and 3 of the fix built (your choice), cluster run pending.** `bundle/README.md`, "A result file in the repo", has every rule. The code is `moveMisplaced` in `returns.js`, called where every `implement` and `test` handover ends (`watchEnd` in `protocol.js`), failed and unseen ends included.
- **Two details differ from the proposal.**
  - "Not tracked by git" became "not at its place when the plugin started": the plugin notes what stands at the two places at its start and at each handover's start, and leaves that alone. This also protects files git ignores, and needs no git lookup. A file the subagent staged with `git add` is moved and taken out of the index again.
  - The file is moved once the handover is over, not after each turn, so the subagent can still read it during a re-prompt.
- **Part 3** is `check_no_result_file_in_the_repo` (`check_plugin.py`), in the plugin check and in every real-trial check. On the trial folders of job 3491678 it fails in all three.
- **The plugin check** has two new P2 handovers, `r4` and `r5`, one per place, because real subagents may not repeat the mistake now that the prompts say more.
- **Reviews (standards, spec) and their fixes:**
  - My first version looked up the start state in git before the `after.diff`. A failed handover's `after.diff` could then come after the frontier agent's next call; that is gone with the git lookup.
  - Also fixed: the check of failed handovers counted a moved file as missing; a staged file stayed staged; a link from `/handover` into the repo could have moved the return itself; the check missed paths with a space or git's quotes; the docs' lists of checks and log lines were incomplete.
- **Laptop checks:** 92 plugin tests and 1039 Python tests pass, and the type check is clean. Deliberately broken versions of the new code: of 28, 24 failed a test. Of the 4 others, 2 now do with new tests (a link to another folder of the repo; OpenCode started below the repo's root). The last 2 change nothing: a guard for P0 and P1, which have no result file, and a check that a later one repeats.
- **Limits:** see "Not covered" in `bundle/README.md`. OpenCode's own record of the files each step changed (`changed_files` in the parser's tables) still names the file, since the subagent's step did write it; ticket 26 has a comment.

**2026-12-02, the fix runs on the cluster; ticket 18 is done.** With the bundle of commit `8af006d`.
- **The plugin check passes** (job 3492445, `ALL OK`; `context/evidence/job-output/plugin-check-3492445.txt`). In P2, `r4` wrote its file only at `/testbed/handover/result.json`: it got its `no-file` re-prompt, wrote the right one and returned. `r5` wrote one at `/testbed/result.json` beside the right one and returned without a re-prompt. Each stray file was moved out of the repo before its `after.diff`, and none of P2's 16 saved diffs has a `result.json`.
- **The real trials** (jobs 3492446–3492448; `variant-trials-3492448.txt`; reward 1.0 in all three): no subagent wrote a result file into the repo this time. `no-result-file-in-the-repo` passes in P2, P3 and P4 with nothing moved, so the prompts' sentence was enough on its own; the move hasn't been needed in a real trial yet. All 10 returns (P2 1, P3 1, P4 8) were usable the first time: no re-prompt, where job 3491678 had three, two of them for the file in the repo.
- **P4 reached this check's time limit** (3000 s from `task.toml`; the study raises it to 9000 s): 8 handovers (7 `test`, 1 `implement`) and 3 approval rounds in 50 minutes. The end cut the frontier agent off mid-work, and three checks of other tickets fail on that: `relay-agrees` (its last relay request, n 684, has no step in `opencode.db`), `p4-diffs` and `diffs-read-by-the-parser` (a shell call with its `before.diff` only). They don't allow yet for a trial stopped at its time limit. Not this ticket's code; for you to decide where it goes.
- **Your confirmations (2026-12-02)** of the two open ticket calls: a re-prompt whose model call fails counts as one of the three, and what it said until then is no return; the report failure's last text is the last text of the handover's own steps.
