# Deepening

Refactors from the architecture review of 2026-12-02: places where one concept is spread over many modules get one module with a small interface, so that a change lands in one place and tests run through that interface. Each candidate of the review is talked through first (constraints, the module's shape, which tests stay, which cluster checks prove it), then ticketed here. Conventions: `docs/agents/issue-tracker.md`.

**Frontier** (no open blockers): nothing left to build. The plugin check passed in job 3722456 (2026-12-07), after the pilot, so 07 is done. 05 and 09 are done too: their trial check passed in ticket 35's variants check (job 3724122, 2026-12-07). Every ticket here is done.

Every candidate has been talked through (2026-12-06). Two were dropped, with the reasons in ADRs so that later reviews don't suggest them again: the handover ledger (`docs/adr/0004`) and the shared sealed box (`docs/adr/0005`).

## Candidate 2: one trial-folder module

- [x] **01** [The trial-folder module](01-trial-folder-module.md) · blocked by walking-skeleton-to-pilot/26 · done (2026-12-06)
- [x] **02** [The parser reads through the trial-folder module](02-parser-on-trial-folder.md) · blocked by 01 · done (2026-12-06)
- [x] **03** [Regrading and the measures read through the trial-folder module](03-regrade-and-measures-on-trial-folder.md) · blocked by 02 · done (2026-12-06)
- [x] **04** [The study job and the backend on the trial-folder module](04-study-job-and-backend-on-trial-folder.md) · blocked by 02, 11, walking-skeleton-to-pilot/36 · done (2026-12-06)
- [x] **05** [The plugin and trial checks read through the trial-folder module](05-checks-on-trial-folder.md) · blocked by 02 · done (2026-12-07)

04 blocks the pilot (walking-skeleton-to-pilot/24): the study job's code runs in every trial, so the pilot should run it as the main runs will (your choice, 2026-12-02).

## Candidate 4: the per-variant facts in one place

Shrunk from "one protocol record per variant" (your choice, 2026-12-03): the facts already live in one file, `bundle/variant_configs.py`, one table per rule. What's left is the places that don't ask it.

- [x] **06** [The plugin's laptop tests take each variant's options from the generated configs](06-plugin-tests-on-generated-configs.md) · done (2026-12-07)
- [x] **07** [The measures and the plugin check ask `variant_configs.py`, not variant names](07-variant-facts-by-name.md) · done (2026-12-07)

Neither blocks the pilot: neither changes code that runs in a trial. 06 comes before 08, which changes the same JS test file.

## Candidates 1 and 3: the plugin log as one contract between JS and Python

The handover ledger (candidate 1) was dropped, and the plugin keeps its rules in its hooks (your choice, 2026-12-05; `docs/adr/0004-plugin-rules-stay-in-its-hooks.md`). What's left is the names and the log lines that JS and Python both spell out, and the plugin's code doesn't change.

- [x] **08** [The plugin log's lines are listed once, and the tests on both sides are checked against the list](08-plugin-log-list.md) · blocked by 03, 05, 06 · done (2026-12-07)
- [x] **09** [The Python readers take the plugin's names from one place](09-plugin-names-in-one-place.md) · blocked by 07, 08 · done (2026-12-07)
- [x] **10** [Regrading leaves out the same folders as the plugin](10-regrade-skips-plugin-folders.md) · done (2026-12-06)

None blocks the pilot: none changes code that runs in a trial. The cluster checks (your choice, 2026-12-05):
- **The plugin check runs once,** when 05, 07 and 09 are all done, before the pilot.
- **The trial check for 05 and 09 runs with the next variants check,** which ticket 35 brings, or before the freeze at the latest.
- **08 and 10 need no cluster run.**

## Candidate 5: grading outside a trial

The shared sealed-box module for regrading and the oracle check was dropped (your choice, 2026-12-06; `docs/adr/0005-grading-outside-a-trial-keeps-its-own-box.md`). The oracle check won't run again, regrading's box already has two adapters, and the copies agree in value. What's left is one leak: regrading takes the conda switch-on from the backend's container module and cuts off its last line by its text.

- [x] **11** [The conda switch-on in a module of its own](11-conda-switch-on-in-one-place.md) · done (2026-12-06)

11 blocks 04, and through it the pilot. It needs no cluster run of its own: its texts stay the same bytes, 04's study check runs the backend's start after it, and the pilot's regrading runs regrading's.
