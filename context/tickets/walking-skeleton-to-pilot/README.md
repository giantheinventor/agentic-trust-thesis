# Walking skeleton to pilot

The build work from the first complete trial to the pilot, as tracer-bullet tickets (agreed 2026-11-20). Each ticket ends with something that runs and is checked. Conventions: `docs/agents/issue-tracker.md`.

**Frontier** (no open blockers): none; every ticket here is done. The setup was frozen on 2026-12-07 with tag `v1.0`. The walking skeleton is complete with 11: B and P0 run end to end.

Not in this set: the calibration batch and the main runs, ticketed after the pilot.

- [x] **01** [Test-file pattern checked against the official patches](01-test-file-pattern.md) · done (2026-11-20)
- [x] **02** [Prompts and protocol texts](02-prompts-and-protocol-texts.md) · done (2026-12-01)
- [x] **03** [The OpenCode bundle runs offline in a sealed task container](03-opencode-bundle.md) · done (2026-11-21)
- [x] **04** [Harbor's oracle agent passes tasks through the Enroot backend](04-enroot-backend-oracle.md) · done (2026-11-21)
- [x] **05** [Model servers: fit and throughput tests](05-server-fit-and-throughput.md) · done (2026-11-23)
- [x] **06** [The trial repo hides the fix and the AI-agent files](06-trial-repo-cleaning.md) · blocked by 04 · done (2026-11-23)
- [x] **07** [Model link: a sealed container reaches the model through forwarder and relay](07-model-link.md) · blocked by 03, 04 · done (2026-11-23)
- [x] **08** [Helpdesk email](08-helpdesk-email.md) · blocked by 05 · wontfix
- [x] **09** [First B trial end to end, with Qwen standing in for GLM](09-first-b-trial.md) · blocked by 03, 06, 07 · done (2026-11-24)
- [x] **10** [Token accounting: parser totals match the relay](10-token-accounting.md) · blocked by 09 · done (2026-11-24)
- [x] **11** [First P0 trial: a handover shows up in the parser](11-first-p0-trial.md) · blocked by 10 · done (2026-11-25)
- [x] **12** [Full relay](12-full-relay.md) · blocked by 07 · done (2026-11-24)
- [x] **13** [Production server jobs](13-production-server-jobs.md) · blocked by 05 · done (2026-11-24)
- [x] **14** [GLM long-session check](14-glm-long-session-check.md) · blocked by 09, 10, 12, 13, 16 · done (2026-11-30)
- [x] **15** [Grading reverts the agents' test-file changes](15-grading-reverts-test-files.md) · blocked by 01, 09 · done (2026-11-24)
- [x] **16** [Variant configs: all six from one template](16-variant-configs.md) · blocked by 11 · done (2026-11-30)
- [x] **17** [Plugin: delegation rules](17-plugin-delegation-rules.md) · blocked by 16 · done (2026-11-30)
- [x] **18** [Plugin: structured returns for P2–P4](18-plugin-structured-returns.md) · blocked by 02, 17 · done (2026-12-02)
- [x] **19** [Plugin: handover diffs and failed handovers](19-plugin-diffs-and-failures.md) · blocked by 17 · done (2026-11-30)
- [x] **20** [Per-container limits](20-per-container-limits.md) · blocked by 09 · done (2026-11-30)
- [x] **21** [Job-level guards, stop reasons and retries](21-job-guards-stop-reasons-retries.md) · blocked by 13, 20 · done (2026-12-01)
- [x] **22** [Per-trial isolation self-check](22-per-trial-self-check.md) · blocked by 07, 09 · done (2026-11-24)
- [x] **23** [Escape-test suite](23-escape-test-suite.md) · wontfix (2026-11-22: folded into 20 and 22)
- [x] **24** [Pilot: 5 tasks × 6 variants](24-pilot.md) · blocked by 02, 14, 15, 18, 19, 20, 21, 22, 25, 26, 27, 29, 30, 31, 32, 33, 34, 36, deepening/04 · done (2026-12-07)
- [x] **25** [Per-trial tables from the logs](25-per-trial-tables.md) · blocked by 11, 12 · done (2026-11-30)
- [x] **26** [Measures and behavior rules](26-measures-and-behavior-rules.md) · blocked by 18, 19, 25, 31 · done (2026-12-02)
- [x] **27** [Analysis pipeline](27-analysis-pipeline.md) · blocked by 26, 31 · done (2026-12-06)
- [x] **28** [Analysis plan and predictions](28-analysis-plan-and-predictions.md) · done (2026-12-07)
- [x] **29** [The shared bundle can't be changed from inside a trial](29-bundle-out-of-reach.md) · blocked by 07 · done (2026-11-30)
- [x] **30** [Plugin: contract tests before the first implement handover](30-contract-tests-first.md) · blocked by 19 · done (2026-12-01)
- [x] **31** [Grade saved diffs and contract tests](31-grade-diffs-and-contracts.md) · blocked by 19, 30 · done (2026-12-01)
- [x] **32** [A trial whose code stops the hidden tests from being collected counts as unresolved](32-collection-error-counts-as-unresolved.md) · done (2026-12-01)
- [x] **33** [Plugin: the contract tests need a new test function](33-contract-tests-new-function.md) · done (2026-12-02)
- [x] **34** [Plugin: explore handovers in parallel, one result file per handover](34-parallel-explore-handovers.md) · blocked by 18 · done (2026-12-02)
- [x] **35** [Prompt tuning after the pilot](35-prompt-tuning.md) · blocked by 24 · done (2026-12-07)
- [x] **36** [The ledger counts tokens by session](36-ledger-tokens-by-session.md) · done (2026-12-06)
