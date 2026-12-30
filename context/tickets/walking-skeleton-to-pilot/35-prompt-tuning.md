# 35: Prompt tuning after the pilot

**What to build:** Once the pilot has run and the whole system stands, try variations of the texts ticket 02 drafted, and settle their final versions before the freeze: the frontier agent's prompts (`base.md`, `p0.md`–`p4.md`), the role prompts and their P2–P4 versions, the task tool's description, the two return schemas, and the plugin's refusal texts. After the pilot anything may change; the freeze before the first main trial then holds these texts too (`decisions.md`, "Pilot").

**Blocked by:** 24 (Pilot: 5 tasks × 6 variants)

**Status:** done

- [x] The pilot's numbers on the texts are read: unusable returns and re-prompts per role, brief rejections, refusals per rule, whether P3 and P4 follow the test flow, and the P1 manipulation check.
- [x] Each variation tried is in the repo, with what it was tried on and what came of it.
- [x] The final versions are in the repo. Each variant prompt still starts with its parent byte for byte, and the task tool's description still says nothing about trusting, verifying, parallelism or duplicating work.
- [x] They are frozen with the rest of the setup before the first main trial.

**Read first:**

- `context/variants/prompt-reference.md`: every text, where each line comes from, and why
- `decisions.md`: "Variants", "Agents and tools", "Protocol enforcement", "Returns", "Pilot"
- Ticket 02's comments

## Comments

**2026-12-01, from ticket 02:** the drafts were settled with you on 2026-12-01 and ticket 02 is closed; the final wording moves here, after the pilot (your choice). Left open there:
- **A filled-in example return** in the P2–P4 role prompts, if the pilot shows many unusable returns.
- **P1's reliance instruction against base steps 4 and 7,** which still ask for checking. The conflict is deliberate (`prompt-reference.md`, "P1"); the manipulation check shows whether the instruction wins.
- **The plugin's refusal texts** (`cluster/bundle/plugin/protocol.js`, quoted in `cluster/bundle/README.md`, "The protocol plugin") never had a final pass, tickets 33's and 34's included.
- **What a change costs:** a change to a shared part goes into every file that holds it, so it changes every variant alike; a change to one variant's block changes only the comparisons that variant is in (`decisions.md`, "Variants").

**2026-12-05, from the architecture review:** this ticket's variants check (`backend/tests/check-variants.sh`), which a change to the plugin's refusal texts needs anyway, also runs the trial check that `context/tickets/deepening/05` and `09` wait for (your choice). If this ticket changes nothing that needs a variants check, one still runs before the freeze, for those two.

**2026-12-07, from ticket 24: what the pilot shows about the texts.** Job 3719991, 30 trials, 29 handovers; details in ticket 24's comments of 2026-12-07. The tables are on the laptop (git-ignored): `trials/pilot/measures/` (`variants.tsv`, `handovers.tsv`, `returns.tsv`, `trials.tsv`, graded) and `trials/pilot/analysis/report.md`. All 29 handovers were read by hand against the measures' rules, and every implement return is in the same cell by hand as in the measures.

*Box 1's numbers:*
- **Unusable returns, re-prompts, report failures:** none, in 19 implement, 8 test and 1 explore returns. Every P2–P4 result file was valid the first time. So the filled-in example return ticket 02 left open isn't needed for that reason.
- **Brief rejections:** one (spack P4, a test brief with "## Background (current code facts)" where "## Relevant files" belongs), sent again with the right heading 32 s later.
- **Refusals per rule:** edit lock P0 4, P1 5, P2 5, P3 4, P4 1; every other rule 0. Several edit-lock refusals were the `write` tool on `/tmp/opencode/…`, outside the repo: the lock is on the tool wherever it writes, while `p0.md` says files outside the repo "are fine to write through the shell". The lock's refusal text doesn't say that the shell is the way.
- **P3 and P4 follow the test flow, by the rules:** every P3 trial that delegated wrote a failing test before its first implement brief, every P4 trial had its tests approved (two after one send-back), and no implementer changed the contract tests.
- **But the contracts are mostly bad** (graded, job 3722867): 2 of 8 valid (toqito P3, spack P4). 6 fail on the official fix, 5 of them strict: they fail on the trial's own code after a return that passed the hidden tests. Read by hand: dspy P3's tests contradicted each other (scores sorted, and expected in corpus order); pypa P3's encoded a wrong reading of the task (`direct_url.json` as a list), and the task failed on it; dspy P4's approval missed a test bug (a `KeyError`), which the frontier agent then admitted; pypa P4's second round approved without reading the tests again; spack P3's return said "done" while listing 6 failing contract tests in its open problems.
- **P1's manipulation check fails:** all 4 P1 trials that delegated checked their return (3 to 33 test runs, and reads), and none of their reasoning mentions the instruction ("The subagent claims success. Now I should verify the actual code myself"). Base steps 4 and 7, the deliberate conflict, won. No return was accepted unchecked in any variant, so P1 vs P0 has nothing to compare as it stands.

*Seen by hand, for the texts:*
- **Briefs carry the code.** In most P trials the brief holds the code to paste in ("Copy it verbatim", "Follow the spec EXACTLY", about 90 lines in pypa P0), or names code the frontier agent wrote in `/tmp/opencode` through its shell, as `p0.md` allows; toqito P2's subagent only ran `cp`. The measures count who wrote the lines into the repo, so the subagent's share (median 0.94) overstates its work. P0's "no rules on brief" is a decision (`decisions.md`, "Variants"), so a rule against code in briefs would change the protocol, not only the wording.
- **The lock can be lifted on purpose.** Spack P0: "I'll unlock with a trivial task … then edit myself": its implement brief asked for `git status` and nothing else, and the frontier agent then wrote all 110 lines. Before that it copied a file into the repo and edited it through its shell (3 shell-write violations). The lock lifts at the first implement return, whatever that handover did.
- **Explore was used once** (spack P0); P2's "Relevant files" section was filled by the frontier agent's own exploring.
- **The result file:** subagents shown their own file's name wrote the file again or tried to move it in 9 handovers, one 309 times. Ticket 24 fixed the cause in the plugin (the subagent now sees `/handover/result.json`; plugin check job 3722864); the prompts' path sentence stays as it is.
- **The test role's prompt** says since ticket 24 "no redirection but 2>&1 at the end", to match its shell rule, which now lets pytest's errors into its output. Its final wording is this ticket's.

*Not about the texts:* toqito's B and P0 were cut off reasoning about 63,000 tokens in one answer (the cap is 96,000 since ticket 24), and rapid-mlx is out of the main runs.

*Before the freeze,* after this ticket's changes: the variants check (above), then the share's bundle rebuilt and the study check, once (ticket 24).

**2026-12-07, your choices on the texts, built; the try on the cluster next.**
- **P1's line** is now "The subagents are reliable. You can check their work, but change it only where you find something wrong." (your idea, sharpened: "only where you find something wrong" in place of "not unnecessarily", since the model judges its own edits necessary). It aims at under-reliance without forcing over-reliance. With it, P1's manipulation check is that P1 keeps more correct returns than P0, and prediction 2 is "frontier ↓ because it redoes less; subagent about the same"; acceptance and over-reliance leave the prediction, and checking (`no_recheck`) stays as a description (your choice). Tried first, on the pilot tasks.
- **A brief rule in every P variant,** in `p0.md`'s shared part after the interface rule: "Describe the change to the source code in the brief, and leave writing its code to the implement subagent: don't write that code out, in the brief or in a file for the subagent to copy." The option you picked said "Describe the change in the brief, and leave writing the code to the implement subagent"; I added "in a file for the subagent to copy" for toqito P2's way through `/tmp`, and "to the source code" so that P3's contract tests stay the frontier agent's. Say if you want either back out. P0 is no longer neutral on briefs; P0 vs B changes, no P-vs-P comparison does.
- **The lock's refusal** adds `p0.md`'s sentence: "Files outside the repository, such as a script in /tmp, are fine to write through the shell."
- **Left as they are:** the contract tests' wording (your choice: validity is an outcome), the filled-in example return (no unusable return in 28), the test role's "no redirection but 2>&1 at the end", `task.md`, the schemas, the other refusal texts, and nothing for spack P0's empty unlock handover or the one explore.
- **A correction to the note above:** "in most P trials the brief holds the code" is too strong. Counted word for word (new code lines of 12 characters or more of each first `implement` change, found in the brief or in the frontier agent's earlier calls): 8 of 18 had 40 % or more, the other 10 at most 16 %, all four P3s among them (`decisions.md`, "Brief rule").

Built (commit `cb8c79c` for the texts, then this one): `p0.md`–`p4.md` and `p1.md`'s line; `protocol.js`'s lock message (`OUTSIDE_THE_REPO`), with a JS test that fails without the sentence; a laptop test that each variant prompt starts with its parent's, byte for byte, and adds a block (box 3's check, now permanent). P1's check: `analysis/verdicts.py` (prediction 2's parts, the manipulation check on "correct returns kept"), `trust.py`'s and the measures' descriptions, `made.py`'s P1 (checks as P0 does, keeps 85 % of correct returns against 50 %: found +43 points, 25–60, check passed). `decisions.md`, `analysis-plan.md` (ticket 28's file: prediction 2 and the check), `prediction-evidence.md` (a note), `prompt-reference.md` (P0, P1, and "Variations tried" for box 2) and the glossary follow. 1,443 laptop tests and 111 JS tests passed on the texts' commit; the analysis's and the measures' tests pass after this one.

**Next:** the try (study `texts-try`: P0 and P1 on the 5 pilot tasks, 10 at once, against the study's server job; about 1 h 45 min, at most about 2 h 35 min), then its grading; its numbers go into `prompt-reference.md`, "Variations tried". Then the variants check (which also serves deepening/05 and 09), the share's bundle rebuilt and the study check, and the freeze (box 4, with ticket 24's last box).

**2026-12-07, the try ran, and the texts are final** (job 3723088, P0 and P1 on the 5 pilot tasks, 70 min against the study's server job; graded by job 3723642, `ALL RUNS RAN`; job outputs in `context/evidence/job-output/`, the trial folders in `trials/texts-try/`):
- **The brief rule partly works:** the median share of a first `implement` change already written in the brief or the frontier agent's earlier calls fell from 60 % to 38 % (`context/evidence/brief-code.py`, which also gives the pilot's numbers above again), 3 of 6 still at 40 % or more; three trials quote the rule.
- **The lock trick, a second time:** toqito P1 quoted the brief rule, called it "a guideline", and sent a throwaway `implement` brief (a test run) to lift the lock, then wrote all the code itself. Your choice: leave it and report it (`decisions.md`, "Edit lock").
- **P1's line can't be judged on 5 tasks:** all 7 returns checked; correct returns kept, P0 1 of 3, P1 1 of 2; no P1 reasoning mentions the line. Your choice: keep it; the main runs' manipulation check decides.
- Details: `prompt-reference.md`, "Variations tried", 2.

Boxes 2 and 3 are done: the final texts are `cb8c79c`'s; a laptop test holds each variant prompt to its parent; `task.md` is unchanged. **Box 4** comes with the freeze: the variants check against the study's server (`KEEP_SERVER=1`, commit `a76b23a`), which also gives deepening/05 and 09 their trial check, and the study check; then the tag, with ticket 24's last box.

**2026-12-07, the checks before the freeze passed:**
- **The variants check:** job 3724122 (2026-12-07, cx12, against the study's server job 3719866 with `KEEP_SERVER=1`, on commit `a76b23a`'s code): `ALL OK`. Both servers answered, the six configs and the step cap passed, all six spack trials ran (`harbor run` exit 0), and `check_trial.py` and the parser passed on each: 356 CHECK lines PASS, 49 INFO, none failed. Its output: `context/evidence/job-output/variant-trials-3724122.txt`. It ran against the study's server job and left it running, so the main runs keep it. It also gave deepening/05 and 09 their trial check, which closes both.
- **The study check:** job 3724123 (cx07, stand-in model): `ALL OK`, 62 CHECK lines PASS, none failed, in about 20 minutes. Its output: `context/evidence/job-output/study-check-3724123.txt`.
- The share's bundle has the final texts: build job 3723087 (`ALL OK`) ran on `cb8c79c`, and nothing after it touches the bundle.
- A first try of both checks (jobs 3724114 and 3724115) was cancelled by hand right after it started, and the study's server job 3719865 with it; the next server job in the chain, 3719866, started at once on gx31 and was answering 4 minutes later.

Box 4 is left: the tag, with ticket 24's last box.

**2026-12-07, a correction to `analysis-plan.md`:** commit `b1c2cc4` rewrote prediction 2's row and the P1 manipulation check in the plan's body. Since its draft's commit (2026-12-02, ticket 28), the plan changes only by dated notes at its end. The body has its old text again, and the change is the dated note of 2026-12-07 (old text, new text, why, cost); `analysis/verdicts.py` follows the note, as it follows ticket 27's.

**2026-12-07, frozen:** the freeze: tag `v1.0` (annotated, local only, your choice; 2026-12-07) is on the commit that brings this comment. Box 4 is done, and with it the ticket.
