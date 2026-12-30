# Agentic Trust

A bachelor's thesis experiment: a strong frontier coding agent delegates work to a small subagent under different handover protocols, and the study measures how each protocol changes the tokens each agent uses and how the agents behave.

## Language

### Study design

**Variant**:
One of the six experimental conditions every task runs under: the baseline variant B and the delegating variants P0–P4.
_Avoid_: arm, condition, configuration

**Baseline variant**:
The variant in which the frontier agent works alone, without a subagent.
_Avoid_: frontier-only run, control

**Protocol**:
The rules that govern handovers in one delegating variant: what the brief contains, what the return contains, and how the frontier agent treats the return.
_Avoid_: handover style, delegation scheme

**Reliance instruction**:
The protocol rule in P1 that tells the frontier agent the subagents are reliable: it may check their work, but should change it only where it finds something wrong (since ticket 35; before, its returns were to be accepted without re-checking).
_Avoid_: trust prompt, trust instruction

**Trial**:
One attempt by one variant at one task, from the agent's start to grading.
_Avoid_: run, rollout, episode

**Retry**:
A trial started again from scratch after an infrastructure failure. The failed attempt doesn't count as a measurement; its tokens are still recorded.
_Avoid_: rerun

**Trial folder**:
Everything one attempt at a trial leaves behind: its outcome, both agents' logs, the record of every model request, and what the protocol's enforcement logged and saved. A retried trial has one per attempt.
_Avoid_: trial dir, run folder, job folder (a job folder holds trial folders)

**Repeat**:
An additional trial of the same variant on the same task, kept as a second measurement.
_Avoid_: rerun, replicate

**Calibration batch**:
Repeats of all six variants on the first 20 tasks, run right after the freeze to measure run-to-run noise.
_Avoid_: baseline rerun, placebo test

### Agents

**Frontier model**:
The stronger model of the pair: one exact released version, its precision included, used in every trial of the study. A 4-bit and an 8-bit version of the same model are two different frontier models.
_Avoid_: GLM (without the version), the big model

**Frontier agent**:
The agent of the frontier model. It owns the task and, in delegating variants, hands work to subagents.
_Avoid_: orchestrator, main agent, primary

**Subagent**:
An agent of the smaller model that works on one handover in a fixed role.
_Avoid_: worker, child, helper

**Role**:
The fixed job a subagent does in a handover (explore, implement or test), set by its prompt, its tools and its return format.
_Avoid_: agent type, subagent type

### Delegation

**Handover**:
One delegation from the frontier agent to a subagent: the brief, the subagent's work on it, and the return.
_Avoid_: task call, subtask

**Brief**:
The message the frontier agent sends to start a handover.
_Avoid_: subagent prompt, instruction

**Return**:
What a subagent hands back to the frontier agent at the end of a handover: its last message in P0 and P1, its result file in P2–P4.
_Avoid_: report, result, answer

**Unusable return**:
A return that is empty or, in P2–P4, does not match the return format.
_Avoid_: invalid report, failed return

**Re-prompt**:
A message that asks a subagent to rewrite an unusable return without doing further work.
_Avoid_: retry, continue

**Report failure**:
A handover whose return is still unusable after the last re-prompt.
_Avoid_: subagent failure

**Contract test**:
A test written before the implementation in P3 or P4 that defines when the implementation is done. Implementers may not change it.
_Avoid_: acceptance test, spec test

**Test approval**:
The P4 step in which the frontier agent accepts the test subagent's contract tests or sends them back for changes.
_Avoid_: test review, review loop

**Approval round**:
One cycle of test approval: the frontier agent's verdict and, if it rejects the tests, the test subagent's revision.
_Avoid_: review round

### Results

**Outcome**:
Whether a trial resolved its task, as judged by the task's hidden tests.
_Avoid_: result, success

**Setup**:
Everything the frontier agent does up to and including its first implement brief, such as exploring, writing P3's contract tests or approving P4's.
_Avoid_: exploration, preparation

**Acceptance rate**:
The share of implement returns the frontier agent accepts: before its next implement handover or the end of the trial, it neither checks the return nor changes lines the return changed, and that next implement handover doesn't change them either. Test runs the protocol requires don't count as checking.
_Avoid_: trust, acceptance

**Contract validity**:
The share of trials whose contract tests, as they stood when the first implement handover started, do their job: at least one fails on the original code, and all pass on some correct code, the official fix or the trial's own code once it resolves the task. A trial without contract tests doesn't count as valid; one that only names the official fix differently can't be judged.
_Avoid_: test quality, test correctness

**Weak contract**:
Contract tests that pass on code that does not resolve the task.
_Avoid_: bad contract

**Accepted but wrong**:
A trial in which the frontier agent neither changed nor checked the code after the last implementation handover, and the task was not resolved.
_Avoid_: blind acceptance

**Correct return**:
An implement return after which the code resolves the task, as judged by the hidden tests.
_Avoid_: right answer, successful return

**Under-reliance**:
Of the trials with a correct return, the share in which the frontier agent doesn't keep the first one: it changes the lines the return changed, or its next implement handover does. Checking a correct return and keeping it is not under-reliance. Trials ended by a time-out or cap hit before any reaction don't count.
_Avoid_: distrust, undertrust

**Over-reliance**:
Of the trials whose code was wrong when the last implement handover returned, the share in which the frontier agent then ended the trial without checking the return or changing lines it changed. Trials ended by a time-out or cap hit don't count.
_Avoid_: overtrust, blind trust

**Stop reason**:
Why a trial ended: finished, time-out, cap hit or infrastructure.
_Avoid_: end cause, cause label, outcome

**Stuck request**:
A model request whose answer was cut off at the length limit without a tool call, or whose reasoning repeats a short phrase 8 or more times back to back. More than 2% stuck frontier requests rule a frontier model out.
_Avoid_: looping, degenerate output

**Frontier context processed**:
All tokens the frontier agent's model processes in a trial: input, cached input, output and reasoning.
_Avoid_: frontier tokens, token efficiency

**Type of work**:
What one model call of an agent spends its tokens on, by what the call does, wherever in the trial it comes: for the frontier agent briefing, reading returns, contract tests, redo, editing, checking, exploring; for a subagent writing the return, implementing, testing, exploring.
_Avoid_: phase

**Compute cost**:
The estimated computation behind a trial, from each model's active parameters and the tokens it actually computed, summed over both agents.
_Avoid_: cost, price, real cost
