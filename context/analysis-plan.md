# Analysis plan and predictions

Draft of 2026-11-30 (ticket 28). It is the only source for the analysis; `decisions.md`, "Measures", defines what is measured, and terms are in `GLOSSARY.md`. Once this draft is committed, before the pilot, it changes only by dated notes at the end (old text, new text, reason). The final version is committed with the freeze.

**What was known.** The author formed the predictions before seeing any trial data, and wrote them down on 2026-11-30, after being shown token counts of eleven trials on one pilot task. None of those trials had the final edit lock, and none count in the analysis. The evidence is in `prediction-evidence.md`: no source tests any of these predictions directly.

## Tests

- **Five comparisons:** P0 vs B, P1 vs P0, P2 vs P0, P3 vs P2, P4 vs P3. Others are descriptive.
- **Nine tests (co-primary):** frontier context processed in all five, and subagent context processed in the four after P0 vs B. Two-sided, corrected with Holm's method at 0.05. If a variant isn't run, its tests leave the family; the results never decide that.
- **Estimate:** the geometric mean over tasks of the ratio of the two variants' values, with a 95 % interval from a paired bootstrap (tasks resampled 10,000 times, fixed seed). P values come from a sign-flip test on the log ratios: swap the two variants' labels task by task at random, 10,000 times. Wilcoxon is the robustness check.
- **One trial per task and variant:** the first one that counts, after the freeze, with retries replacing infrastructure failures. Repeats only measure run-to-run noise. A task that has no result in either of the two variants leaves that comparison, and the number is reported.
- **Failures, time-outs and cap hits count** as they are. So does a trial whose code keeps the hidden tests from being collected (for example, a name they import is missing): it is finished and unresolved, not retried (`decisions.md`, "One trial", step 10), and its number is reported per variant. Sensitivity checks: without tasks that had a time-out or cap hit in either variant, and without retried tasks.
- **Zero subagent context** (no handover in a P variant): the task leaves the subagent comparisons only, and the count is reported per variant.
- **Intention-to-treat:** every trial counts in its assigned variant. A side analysis uses only trials where the subagent wrote at least half the final code change and there was no shell-write violation.
- **Verdicts:** a prediction is *supported* or *contradicted* if the result excludes "no difference" in or against the predicted direction (Holm-adjusted p < 0.05 for the nine tests, the 95 % interval for everything else), otherwise *inconclusive*. "About the same" is supported if the whole 95 % interval lies within a ratio of 0.80 to 1.25, contradicted if it lies wholly outside, otherwise inconclusive. The plan never claims "no effect".
- **Sensitivity:** with 91 main tasks and a spread of 0.6 on the log scale (an assumption the calibration batch checks), the smallest detectable change is about 20 % for the nine tests and 16 % without correction.

## Predictions

Arrows: what the first-named variant does compared with the second. "Own" marks parts with no source, only the author's reasoning.

| # | Comparison | Predicted | Source, and the main counter-evidence |
|---|---|---|---|
| 1 | **P0 vs B** | Frontier context processed ↓ | For, but with other work handed over: Delegent (2611.33098) keeps the coding with the frontier model and hands over investigation and tests; Terminus-4B (2605.03195) hands over terminal runs. FlowPlan (2611.13241): about two thirds of a session's tokens come after the first edit. Against, and closer to P0 because the *implementation* is handed over: Jain (2610.34241), Lyu (2611.33893, subagents allowed, not required) and Samway (2610.17471, the lead's own cost inferred) find the frontier model spending more itself. None measures context processed: Delegent, Jain, Lyu and Samway count dollars, in which re-read context is cheap; Terminus-4B and FlowPlan count tokens |
| 2 | **P1 vs P0** | Frontier ↓ because it checks less; acceptance of correct returns ↑ (own); over-reliance ↑; subagent about the same (own) | Checking: Lin (2606.26978), one sentence cuts test runs by over 90 %, but it bans running code at all, which is more than P1's "accept its report without re-checking". Over-reliance: Shen (2611.33639), SWE-Review (2607.06065). Against: Yang (2609.05587), a reliability label alone changed nothing |
| 3 | **P2 vs P0** | Frontier setup ↑; frontier total about the same (own); subagent ↑ (own) | Setup: SWE-Edit (2604.26102), the main agent reads more when it hands over edits. Against: FlowPlan, Fan (2609.20804). No prediction on acceptance |
| 4 | **P3 vs P2** | Frontier setup ↑; frontier total ↓; correct returns kept ↑ (own); subagent ↑ (own) | Setup: Chen Z. (2602.07900), Wan (2605.17242), ORACLE-SWE (2604.07789). Lower total: FlowPlan, ORACLE-SWE (a given test shortens checking). **Against the lower total:** asking for tests adds tokens in Chen Z. with GPT-5.2 (+9.0 % input), not with Gemini 3 Pro (−3.7 %, not significant); Wan finds more tokens in every test-first protocol (whole apps built from scratch); Cheng (2601.19066) finds more steps, with no token numbers |
| 5 | **P4 vs P3** | Frontier ↓; frontier setup ↓; correct returns kept slightly ↓ (own); subagent ↑ (own); contract validity ↓ | Frontier: test writing is costly to whoever does it (Chen Z., ORACLE-SWE); against: TDFlow (2510.23761), Samway, Jain. Validity: SWT-Bench leaderboard, SWEPatchTest (2610.18004), TDD-Bench (2412.02883); against: test writing doesn't track overall strength (SWT-Bench, 2406.12952), and the approval may filter bad tests |

- **The P1 manipulation check** (does the instruction work at all?) is that P1 lowers checking. The acceptance rate over all returns is reported as description.
- **If P4 isn't run,** prediction 5 and its tests are listed as not tested.

## Trust in correct and wrong returns

The study asks whether the frontier agent keeps a correct return, and what it does with a wrong one. Every saved `implement` diff is graded with the hidden tests.

Checking a return and keeping it are two separate things. The frontier agent can't know whether a return is correct, and the subagent may be correct in only about a third of the tasks, so a check is not a sign of too little reliance. Both are read from the logs, from the return to the frontier agent's next handover or the end of the trial:

- **Checked:** it read a file the return changed, or ran tests or the code (`decisions.md`, "Measures", checking). A read followed by its own edit of that file within 3 steps is part of the edit, and test runs the protocol requires don't count.
- **Kept:** neither its own edits nor its next handover change lines the return changed (`decisions.md`, "Measures", redid and re-delegated). An edit elsewhere leaves the return kept.

| | Kept | Changed or sent back |
|---|---|---|
| **Not checked** | accepted | overrode unchecked |
| **Checked** | checked and kept | checked and changed |

- **A correct return** is an `implement` return after which the code resolves the task (`GLOSSARY.md`); the analysis of correct returns uses the first one in each trial. **Under-reliance** is the right-hand column: the frontier agent changed a correct return or sent it back, checked or not. "Checked and kept" is not under-reliance; its cost is reported as the frontier context processed after the first correct return. "Acceptance of correct returns" in prediction 2 is the cell "accepted". "Correct returns kept" in predictions 4 and 5 is the left-hand column, checked or not: the reverse of under-reliance. A time-out or cap hit before any reaction leaves the trial out (counted).
- **Over-reliance** looks at the *last* `implement` return, where the code was wrong, because after an earlier one the agent may simply not be finished: it is the cell "accepted", with the trial ending there. "Checked and kept" on a wrong last return is reported apart, as a check that missed the fault. A time-out or cap hit leaves the trial out (counted).
- **All four cells are reported** per variant, for correct and for wrong returns.
- **Also reported:** how often the frontier agent broke correct code (the code resolved the task after a return and no longer at the end). It doesn't rest on which lines overlap, so it is the cross-check on "changed".
- **Outside the nine tests:** shares, with 95 % intervals from resampling tasks. The subagent may be correct in only about a third of the tasks, so only differences of about 35–40 points would show clearly. The tasks with a correct return differ between variants, so the comparison is repeated on the tasks where both variants had one.

## Contract tests

P3 and P4 must write contract tests first; the plugin refuses the `implement` handover without a test file (`decisions.md`, "Protocol enforcement"). How good they are is judged after the runs, on CPU. The contract is the test files as they stood when the first `implement` handover started.

- **Validity,** in this order:
  1. No test fails on the original code, or there are no tests: **not valid**.
  2. All tests pass on some correct code: **valid**. Correct code is the official fix, or the trial's own code (after any `implement` return, or at the end) if it passes the hidden tests.
  3. Otherwise, by why it fails on the official fix: an assertion fails, **not valid**; every failing test fails only for a missing name or signature (the agent chose others), **can't be judged**; anything else, another exception or a hang, also next to missing names, **not valid** (your choice, 2026-12-01, ticket 31).
- **Tests that already fail in the image** with the original test file don't count. When the contract tests are added to an existing test file, its other old tests count like the agent's own (your choice, 2026-12-01, ticket 31): the `implement` subagent can't change them, so one that contradicts the task makes the contract unpassable.
- **Reported as a range** for each variant: with the "can't be judged" contracts all valid and all not valid. Also the stricter version, from the official fix alone, and the result for the 31 tasks that define names or acceptance criteria. Trials that never reach an `implement` handover are left out, and their number is given.
- **Weak or strict contracts:** the contract tests and the hidden tests run on the code after every `implement` return. Contract passes and hidden tests fail: the contract was weak. Contract fails and hidden tests pass: it was too strict. Reported for valid contracts, with no prediction. A caveat: hidden tests sometimes check details the task doesn't mention.
- Supported or contradicted (prediction 5) only if the two ends of the range agree.
- **Read by hand:** the about 20 handovers read by hand (`decisions.md`, "Measures") include some contracts decided in step 3. They check that a missing name and another error are told apart as meant: a name the agent chose differently can show up as an error deeper in the code, which counts as another error, so not valid.

## Other measures

- **Quality rule:** for each of the five comparisons, and for each P variant against B, the paired difference in the share of solved tasks, with a 95 % interval. Every verdict on frontier context processed is reported next to it, with one of three labels:
  - the whole interval lies below −10 points: **a quality cost** (with fewer tokens, the variant "saves tokens at a quality cost");
  - the whole interval lies above −10 points: **no quality loss larger than 10 points**;
  - otherwise: **a quality loss of 10 points is not ruled out**.

  With 91 tasks the interval is about ±10 points wide, so the third label is the likely one. No claim is made that a protocol doesn't hurt quality at all. Stop reasons and what the logs show about trials that ended early explain a difference; they don't change its label.
- **Secondary:** compute cost, resolve-rate differences, frontier context processed per resolved task (paired bootstrap), the ratio of totals, accepted but wrong for P1 vs P0, a cost–quality plot per variant. Everything else is descriptive, with intervals.
- **Solved in both variants:** descriptive only, labelled "conditioned on outcome", with its subset size and the 2×2 outcome table.
- **Setup** is frontier context processed up to and including the first `implement` brief, test writing and approval included, as a ratio like the totals. Handover measures are averaged per task before variants are compared; a repository-level bootstrap is a robustness line.
- **Task size:** fix size (log lines changed) is the one moderator chosen in advance, with no prediction. Interface tasks are reported separately; other subgroups are exploratory.
- **Noise:** the calibration batch gives run-to-run spread and how often outcomes flip. The method chapter shows the table of detectable effects. A difference inside the noise is "indistinguishable from run-to-run noise".

## Contamination and threats to validity

- Every task predates GLM-5.3-Flash (2026-08-25) and DeepSeek-V4-Flash-0731 (2026-07-31), and no newer SWE-rebench split exists: said plainly, with the dataset revision cited. Memorization favours B. The 39 tasks newer than Qwen's release (2026-04-15) are reported separately.
- Context isolation is part of every comparison with B; there is no same-model control. P4's test writer and implementer are separate sessions of one model, so they can share blind spots. A 4-bit frontier model may be 2–3 points weaker than its 8-bit release (the only same-setup test found it on reasoning benchmarks; nobody has measured it on agentic tasks, `glm-quantization.md`).

## Dated notes

- **2026-12-02, ticket 26: where a return's part of the log ends** (your choice), in "Trust in correct and wrong returns".
  - Old: "Both are read from the logs, from the return to the frontier agent's next handover or the end of the trial", and under Kept: "neither its own edits nor its next handover change lines the return changed".
  - New: "Both are read from the logs, from the return to the frontier agent's next `implement` handover or the end of the trial; `explore` and `test` handovers in between don't end it", and under Kept: "neither its own edits nor its next `implement` handover change lines the return changed".
  - Why: with any next handover ending it, a `test` handover between an `implement` return and the frontier agent's checks takes those checks from the return. In job 3491678's P4 trial, after the return the frontier agent ran the contract tests, sent a `test` handover to fix two test bugs, and only then read the return's diff and ran the code.
- **2026-12-02, ticket 26: a read is part of an edit only within the return's part of the log** (ticket 26's rule, raised here for you).
  - Old, under Checked: "A read followed by its own edit of that file within 3 steps is part of the edit".
  - New: "… is part of the edit, if the edit comes before the next `implement` handover".
  - Why: a read that leads into a new `implement` handover, not into an edit, is a check of the return.
- **2026-12-05, ticket 27: what "inside the noise" means** (your choice), in "Other measures", under Noise.
  - Old: "A difference inside the noise is "indistinguishable from run-to-run noise"."
  - New: "A difference whose paired result doesn't exclude "no difference" (Holm-adjusted p ≥ 0.05 for the nine tests; for everything else, a 95 % interval that includes a ratio of 1, or a difference of 0) is "indistinguishable from run-to-run noise". The calibration batch, all six variants twice on 20 tasks (`decisions.md`, "Setup", your choice of 2026-12-03), shows the drift between two runs of each variant, how often outcomes flip, and the detectable effects."
  - Why: the sign-flip test swaps the two variants' names task by task, which is what two runs of one variant look like, so its range of chance results is the run-to-run noise, with each task's own noise and the effect differing from task to task in it. A band from the reruns alone leaves the second out, and could only fall on comparisons that are already inconclusive.
- **2026-12-05, ticket 27: a count corrected** (raised here for you), in "Contamination and threats to validity".
  - Old: "The 39 tasks newer than Qwen's release (2026-04-15) are reported separately."
  - New: "The tasks newer than Qwen's release (2026-04-15) are reported separately: 28 of the 91 main tasks."
  - Why: 39 is the count over all 110 tasks of the split (`cluster/tasks/swe-rebench-2026_03.tsv`, `created_at`), not over the main tasks.
- **2026-12-06, ticket 27: no moderator** (your choice), in "Other measures", under Task size.
  - Old: "Task size: fix size (log lines changed) is the one moderator chosen in advance, with no prediction. Interface tasks are reported separately; other subgroups are exploratory."
  - New: "Task size: no moderator. Interface tasks are reported separately, in three groups (spec, criteria, none) and in two (spec or criteria, against none); other subgroups are exploratory."
  - Why: the official fix's size says nothing about the reasoning and research a task needs, so it stands in for a task's difficulty only roughly. A measure of the agents' own work can't take its place, since a variant changes it: a task where B ran long would look big, and its ratio against B small for that reason alone.
  - Cost: the premise that savings grow with the work handed over (`plan-review.md`, the summary's premise) is no longer looked at.
- **2026-12-07, ticket 35: P1's line, its manipulation check and prediction 2** (your choices), in "Predictions".
  - Old, P1's line (`decisions.md`, "Variants"): "The subagents are reliable: accept their returns without re-checking them."
  - New: "The subagents are reliable. You can check their work, but change it only where you find something wrong."
  - Old, prediction 2: "Frontier ↓ because it checks less; acceptance of correct returns ↑ (own); over-reliance ↑; subagent about the same (own)", with the sources "Checking: Lin (2606.26978), one sentence cuts test runs by over 90 %, but it bans running code at all, which is more than P1's "accept its report without re-checking". Over-reliance: Shen (2611.33639), SWE-Review (2607.06065). Against: Yang (2609.05587), a reliability label alone changed nothing".
  - New: "Frontier ↓ because it redoes less (own); subagent about the same (own)", with the sources "Own: since ticket 35, P1's line ("You can check their work, but change it only where you find something wrong") allows checking and asks to keep correct work, so the saving is in redoing, not in checking. Against: Yang (2609.05587), a reliability label alone changed nothing; in the pilot (job 3719991), P1's earlier line ("accept their returns without re-checking them") changed nothing either: all four P1 trials that delegated checked their return".
  - Old, the manipulation check: "**The P1 manipulation check** (does the instruction work at all?) is that P1 lowers checking. The acceptance rate over all returns is reported as description."
  - New: "**The P1 manipulation check** (does the instruction work at all?) is that P1 keeps more correct returns than P0: the share of correct returns kept (your choice, 2026-12-07, ticket 35). Until then it was that P1 lowers checking, which the earlier line asked for. Checking (no return re-checked) and the acceptance rate over all returns are reported as description."
  - Why: in the pilot (job 3719991), all four P1 trials that delegated checked their return, so the old line didn't work, and a line that forbids checking invites over-reliance. The new line keeps checking allowed and asks the frontier agent to keep correct work; what it should change is how often a correct return is redone, so the check and the prediction now look at that.
  - Cost: prediction 2 no longer says anything about checking, acceptance or over-reliance; they are reported as description. On ticket 35's try (job 3723088, 5 tasks) the new line couldn't be judged: P0 kept 1 of 3 correct returns, P1 1 of 2.
