# 02: Prompts and protocol texts

**What to build:** The texts that define the variants, written by you:
- the shared base prompt; the delegating variants add the interface rule ("If the task defines an interface (names, signatures), copy it verbatim into every brief that touches it."), and B gets the base without the delegation parts;
- the protocol block of each of P0–P4: P1's reliance instruction; P2's brief template and return format; P3's test-first flow with frontier-written contract tests; P4's `test` subagent, test approval and separate `implement` subagent;
- the neutral description of the `task` tool;
- the brief template (Goal, Relevant files, Constraints, Done when);
- the return JSON Schema (status, files changed, commands run and their results, open problems).

Drafts are enough for the config and plugin tickets. The final versions are needed before the pilot and are frozen after it.

**Blocked by:** None (can start immediately)

**Status:** done (2026-12-01)

- [x] Drafts of all texts are in the repo, one file each.
- [x] The neutral task description says what the tool does, which roles exist, and that the frontier agent gets the subagent's return. It says nothing about trusting, verifying, parallelism or duplicating work.
- [x] The return JSON Schema accepts a hand-written good return and rejects a hand-written bad one (checked on the laptop).
- [x] Final versions: moved to ticket 35, after the pilot (your choice, 2026-12-01).

**Read first:**

- `decisions.md`: "Variants", "Agents and tools", "Protocol enforcement", "Returns"

## Comments

**2026-11-24, from ticket 15: the agents must use the exact names the hidden tests import.** Grading counts a trial as run only if pytest collects at least one test (your decision in ticket 15). If the hidden tests import a name the agent didn't add, pytest stops while collecting ("collected 0 items / 1 error"). The trial is then an infrastructure failure and is retried; after 2 retries the task drops out of that variant. So a wrong or missing name costs the task, not just the trial.

- **7 kept tasks end like that without the fix** (the oracle check's no-fix runs). Each one's task text names the symbol the hidden tests import, so a frontier agent working alone can know it:
  - `astronomy-commons__hats-648` (no interface): `skymap_coverage` in `hats.io.skymap`
  - `genericmappingtools__pygmt-4463` (acceptance criteria): `grdmask`
  - `graphistry__pygraphistry-1107_interface`: `graphistry.compute.gfql.frontends`
  - `pallets-eco__wtforms-892_interface`: `ButtonField`
  - `python-scim__scim2-models-139_interface`: `SCIMSerializer`
  - `stanfordnlp__dspy-9478_interface`: `EmbeddingsWithScores`
  - `vprusso__toqito-1484_interface`: `random_linearly_independent_vectors`
- **The risk is the handover:** a brief that drops or paraphrases the name. The interface rule covers tasks that define an interface, but two of the seven don't (`hats-648`, `pygmt-4463`), and their names are only in the issue text.
- **For the texts here:** the base prompt (all variants, B too) could say to use the names, module paths and signatures given in the task exactly. The interface rule could cover any name the task gives, not only a defined interface. Your call.

**2026-11-30, from ticket 17: two more drafts, and one line in `p4.md`.**
- **The neutral task description** is a draft now: `cluster/bundle/prompts/task.md`, which the plugin puts in place of OpenCode's in P0–P4. OpenCode appends its list of the roles after it. `context/variants/prompt-reference.md`, "The task tool's description", says what it keeps and what it leaves out of OpenCode's.
- **The plugin's refusal messages** are drafts too, in `cluster/bundle/plugin/protocol.js`; `cluster/bundle/README.md`, "The protocol plugin", quotes them.
- **Resuming is allowed now** (your choice, 2026-11-30), except that P4's `test` and `implement` never share a session. `p4.md`, step 2, still says to send tests back by starting "a new test subagent", written for the earlier rule. Sending them back to the same `test` subagent would work too. Whether step 2 should say so is your call.

**2026-12-01, from ticket 32:** a trial whose code keeps the hidden tests from being collected is no longer retried: it counts as finished and unresolved (your choice; `decisions.md`, "One trial", step 10). The agents still have to use the hidden tests' exact names, and a wrong one now costs the trial as a failure.

**2026-12-01, grilled with you; the drafts are updated.** Your choices, in `decisions.md` now:
- **Exact names.** The base prompt, in all six variants, ends its grading paragraph with "The hidden tests may use the names, module paths and signatures the issue gives, so use them exactly." The interface rule is widened to "If the task gives names (functions, classes, module paths) or signatures, copy them verbatim into every brief that touches them." That covers the two of the 7 tasks the old rule missed (`hats-648`, `pygmt-4463`).
- **Returns, one format per kind of role.** `implement` and `test`: `status`, `summary`, `files_changed`, `commands`, `open_problems`. `explore`: `status`, `findings`, `relevant_files`, `open_problems`. The four parts of the old plan left `explore` nowhere to put what it found. The schemas are `cluster/bundle/prompts/return.schema.json` and `explore-return.schema.json`. Each role's prompt in P2–P4 pastes its schema in whole and says a return that doesn't match is rejected and has to be written again; no example. `p2.md` tells the frontier agent what each return holds; `p4.md` adds that a `test` return has the parts of an `implement` one.
- **One result file per handover:** the prompt keeps `/handover/result.json`, and the plugin renames each call to `/handover/<call id>-result.json` (ticket 34).
- **P4, step 2:** "To send them back, give a test subagent a brief that says what to change." New or resumed is the agent's choice, as everywhere else.
- **Contract tests first needs a new test function,** not any change to a test file (ticket 33). `p3.md` and `p4.md` say so in step 3.
- **Several `explore` handovers may run at once;** any other works alone. `p0.md` says so (ticket 34).
- **The lock paragraph** adds "Files outside the repository, such as a script in /tmp, are fine to write through the shell", for base step 2's reproduction script.
- **Settled already, so no change:** P4's verdict is read from the next handover (ticket 19); the task's Python environment is on for every command (`decisions.md`, "One trial", step 4).
- **Glossary:** "Return" covers the result file, and "Role" is new.

What's in the repo:
- `base.md` and `p0.md`–`p4.md` rewritten; each still starts with its parent byte for byte (checked).
- New: `explore-result-file.md`, `implement-result-file.md`, `implement-no-test-files-result-file.md`, `test-result-file.md`, `result-file-end.md`, and the two schemas. Ticket 18 wires them into the P2–P4 configs.
- **Box 3:** 15 hand-written returns in `cluster/bundle/tests/returns.json`, run against both schemas with Ajv 8.20 in strict mode, installed for the check only: all 15 accepted or rejected as each case says. Ticket 18 makes them a test with the Ajv it bundles.

Left for box 4: the final wording pass before the pilot, the plugin's refusal texts included.

**2026-12-01, closed.** The final versions move to ticket 35, after the pilot, once the whole system stands, where variations of the texts can be tried (your choice). The drafts here are what the pilot runs with.
