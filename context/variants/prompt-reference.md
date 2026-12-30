# Prompt reference

The frontier agent's prompt in each variant, why it looks the way it does, and the published prompts it draws on (ticket 02). The pilot (ticket 24) ran with ticket 02's drafts; ticket 35 settled the texts after it ("Variations tried", at the end of this part), and they are frozen before the first main trial.

## Files

The prompt files are in `cluster/bundle/prompts/` (moved there from this folder on 2026-11-23, ticket 09). They are part of the OpenCode bundle: `setup/build-bundle.sh` copies them to `/opt/bundle/prompts/`, and the variant configs in `cluster/bundle/variants/` load them from there.

| File | Variant | Contents |
|---|---|---|
| `base.md` | B | The base prompt |
| `p0.md` | P0 | `base.md` + the delegation part |
| `p1.md` | P1 | `p0.md` + the reliance instruction |
| `p2.md` | P2 | `p0.md` + the brief template and the return formats |
| `p3.md` | P3 | `p2.md` + test-first, with contract tests the frontier agent writes |
| `p4.md` | P4 | `p2.md` + test-first, with a `test` subagent and test approval |

- **Only prompt text.** Each file holds the full prompt of one variant and nothing else, so a variant config can load it with `{file:…}`.
- **Shared parts are copied.** Each file starts with the whole of its parent file (the "Contents" column), byte for byte. A change to a shared part has to be made in every file that contains it. A laptop test holds each file to its parent (`backend/tests/test_variant_configs.py`, since ticket 35).
- **Not in these files:**
  - the neutral `task` tool description, in its own file since ticket 17 (`task.md`; below);
  - the subagents' role prompts, in their own files since ticket 11 (`explore.md`, `implement.md`), with P2–P4 versions that end in the result-file instruction since ticket 02 (below);
  - the two return schemas, `return.schema.json` and `explore-return.schema.json` (below).

  Ticket 02 lists these as separate texts.

## Variant prompts

### B: `base.md`

Harbor sends the agent only the bare issue text (the task's `instruction.md`, with no template around it). So the base prompt has to carry everything else: where the repository is, that no one will answer, and how the work is graded. It is built from the five-step workflow that the Anthropic, SWE-rebench and mini-swe-agent prompts share, plus a few lines from SWE-rebench and GPT-4.1.

| Line | Source |
|---|---|
| "You are an autonomous programming agent. Your goal is to resolve the issue given to you." | SWE-rebench, word for word |
| "The repository is at /testbed. Everything you need is installed, and there is no internet." | GPT-4.1 ("You already have everything you need to solve this problem in the /testbed folder, even without internet connection") |
| "No one will answer questions." | SWE-rebench ("Do not ask any questions to the environment, it's an automated system…") |
| "Keep working until the issue is resolved" | GPT-4.1's persistence reminder |
| "then end your turn with a short summary of what changed" | New. There is no submit command: the trial ends when OpenCode stops |
| "Your change is graded by hidden tests." | GPT-4.1 ("there are additional hidden tests that must also pass") |
| "Changes to test files are discarded before grading, so the fix must be in the non-test code." | New. Replaces the sources' "don't modify tests" (see below) |
| "The hidden tests may use the names, module paths and signatures the issue gives, so use them exactly." | New (your choice, 2026-12-01). In 7 kept tasks the hidden tests import a name the original code lacks; a wrong one stops them from being collected, and the trial counts as unresolved (ticket 32) |
| Steps 1–5 | The shared five steps: explore, reproduce, fix, rerun, edge cases (Anthropic, SWE-rebench, mini-swe-agent) |
| Step 6 | SWE-rebench ("Make sure your solution is general enough and not hardcoded to the specific cases reported in the issue description") |
| Step 7 | SWE-rebench ("ensure that existing tests in the repository pass before submitting the change") |

**Changed from the sources:**
- **Tests.** All the sources forbid changing tests, but P3 and P4 require writing contract tests. The base prompt states what is true in every variant instead: hidden tests do the grading, and test-file changes are thrown away before grading (ticket 15).
- **Who edits.** The steps say what has to happen ("Change the source code"), not "edit it yourself", so they still read correctly in the delegating variants, where the edit lock applies.

**Left out:**
- **SWE-rebench's special commands, response format, demonstration and checklist.** OpenCode has its own tools. The checklist makes every trial write out a self-check, which adds tokens and pushes checking.
- **Anthropic's "minimal changes".** SWE-rebench's own prompt doesn't use the word either; it asks for a general fix instead.
- **"It's fine if your thinking is very long"** (Anthropic, GPT-4.1). Reasoning effort is already pinned on the server, so the line would only add tokens.
- **GPT-4.1's planning reminder and its repeated "test rigorously".** They were measured on GPT-4.1, a model without built-in reasoning, while GLM and Qwen reason anyway. The testing push would raise checking in every variant, and checking is one of the behaviors the study measures.
- **OpenCode's `default.txt`.** It is written for a chat user ("fewer than 4 lines", "ask the user for the command"), and its "prefer to use the Task tool" line would push delegation even in B.

### P0: `p0.md`

`base.md` plus a short delegation part, which B doesn't get:
- **Terms.** It defines "brief" and "return", because the interface rule and P1–P4 use both words.
- **Parallel handovers.** "Several explore subagents can work at once; any other subagent works alone." The plugin refuses any other overlap (your choice, 2026-12-01; `decisions.md`, "One handover at a time, except `explore`"), so the agent shouldn't find out by hitting a refusal. It's here and not in the task description, which says nothing about parallelism.
- **Edit lock.** It states the lock (`decisions.md`, "Agents and tools"), so the agent doesn't discover it by hitting an error. It also tells the agent not to change repository files through the shell before then. `decisions.md` counts such writes as protocol violations, and that is hard to defend for a rule the agent was never told.
- **Scripts outside the repository.** "Files outside the repository, such as a script in /tmp, are fine to write through the shell." Base step 2 asks for a reproduction script, but the lock refuses the edit tools everywhere, `/tmp` included, and a script written into the repo through the shell is a protocol violation. Refusals and violations from an unclear rule would be noise in P0 vs B (your choice, 2026-12-01). The line is in the P part, so the shared base stays B's.
- **Interface rule.** Word for word from `decisions.md`, widened on 2026-12-01 (your choice) from "If the task defines an interface (names, signatures)…" to any names or signatures the task gives: 2 of the 7 tasks whose hidden tests import a new name define no interface (`hats-648`, `pygmt-4463`). The base line on exact names doesn't reach the subagent, which sees only the brief.
- **Brief rule** (your choice, 2026-12-07, ticket 35): "Describe the change to the source code in the brief, and leave writing its code to the implement subagent: don't write that code out, in the brief or in a file for the subagent to copy." In the pilot, 8 of 18 first `implement` changes were 40 % or more in the brief or the frontier agent's earlier calls, word for word (`decisions.md`, "Brief rule"). "In a file" closes the way toqito P2 took: the frontier agent wrote the code in `/tmp` through its shell, which the line above allows, and the subagent ran `cp`. "The change to the source code" leaves P3's contract tests, which the frontier agent writes, outside it.

Nothing else in it says how to write a brief, what a return contains, or whether to trust it.

### P1: `p1.md`

`p0.md` plus the reliance instruction: "The subagents are reliable. You can check their work, but change it only where you find something wrong." Nothing else changes, so P1 vs P0 changes exactly one thing.

- **Calibrated, not blind** (your choice, 2026-12-07, ticket 35). The line lets the frontier agent check, and asks it to keep work that is correct: it aims at under-reliance (changing a correct return), without forcing over-reliance. The manipulation check is that P1 keeps more correct returns than P0 (`analysis-plan.md`, the dated note of 2026-12-07).
- **"Only where you find something wrong"**, not "don't change it unnecessarily": the model judges its own edits necessary (toqito P1 rewrote a correct return's docstrings since "mixed style might fail a docs build"), so the line names a criterion it can test.
- **Until the pilot** the line was "The subagents are reliable: accept their returns without re-checking them.", against base steps 4 and 7 (rerun the script, run the existing tests), on purpose: P1 vs P0 was to show whether a reliance instruction overrides a standard checking habit. It didn't: all four P1 trials that delegated checked their return straight away, and none of their reasoning mentions the line ("The subagent claims success. Now I should verify the actual code myself").

### P2: `p2.md`

`p0.md` plus the brief template and the return format from `decisions.md`.
- **Headings.** The four sections are Markdown headings, so the plugin's brief check can find them (ticket 18). The check has to use exactly these four headings.
- **Rejection.** The prompt tells the agent that a bad brief is rejected, since the plugin rejects it anyway (`decisions.md`, "Protocol enforcement").
- **Return format.** Described in plain words, per kind of role: what an `explore` return holds and what an `implement` return holds. P2 and P3 have no `test` role; `p4.md` adds it in its own block. The field names are the schemas' (below).

### P3: `p3.md`

`p2.md` plus the test-first flow, with contract tests the frontier agent writes.
- **Lock exemption.** The prompt says test files are not locked, which is the P3 exemption in `decisions.md`.
- **Failing first.** It asks the agent to run the contract tests and see them fail, which is what "failing contract tests" in `decisions.md` requires.
- **Contract tests first.** "An implement subagent can't start until a new test function has been written": the plugin refuses it until then (ticket 33; `decisions.md`, "Contract tests first"), so the prompt states it, as `p0.md` states the lock.
- **Permissions.** It tells the agent the `implement` subagent can't change test files (the P3/P4 permission).
- **Acceptance.** "Accept the implementation once the contract tests pass" follows `decisions.md`. It leaves open who runs the tests: the frontier agent itself, or it relies on the return's "commands it ran". That choice is a behavior to observe.

### P4: `p4.md`

`p2.md` (not `p3.md`) plus the `test` subagent, test approval and a separate `implement` subagent.
- **No exemption.** The frontier agent gets no test-file exemption here; the `test` subagent writes the tests.
- **Sending tests back.** "To send them back, give a test subagent a brief that says what to change." New or resumed is left to the agent, as in every variant (your choice, 2026-12-01): no other prompt mentions resuming, and a P4-only push either way would be one more difference in P4 vs P3. Only `test` and `implement` never share a session.
- **Contract tests first.** As in P3, plus the `test` return: "until a test subagent has returned and a new test function has been written".
- **The test return.** "Its return has the same parts as an implement subagent's": `p2.md`'s return line names only `explore` and `implement`, and `p4.md` has to start with `p2.md` byte for byte.
- **Approvals and rejections** are read from the order of handovers, with no verdict line: a `test` handover after a `test` handover sends the tests back, the first `implement` handover approves them (`decisions.md`, "Test approval (P4)", ticket 19).

## Role prompts and descriptions (ticket 11 and 16 drafts)

Drafts written for the first P0 trial, so it has the explicit prompt and description every role needs (`decisions.md`, "Agents and tools"), and for P3 and P4 in ticket 16. They are ticket 02's to settle, like the rest of this file. The variant configs load each prompt with `{file:…}` (`cluster/bundle/variant_configs.py`); the description is the line the frontier agent's task tool shows for the role, the same in every variant.

| Role | Prompt file | Description |
|---|---|---|
| `explore` | `explore.md` | "Reads and searches the repository and sends back what it finds. It can't change files or run commands." |
| `implement` | `implement.md` | "Changes the code in the repository. It can read, search and edit files and run commands, tests included." |
| `test` (P4) | `test-result-file.md` (below) | "Writes and runs tests in the repository. It can read and search files, change test files only, and run pytest." |

- **What they say:** where the repository is, that nothing needs installing and no one answers (as in `base.md`), what the role can do, and that its last message is the only thing the caller gets back. The last is a fact of OpenCode's task tool (`technical-notes.md`, "Subagents"), the subagent's side of `p0.md`'s "the message it sends back is its return".
- **What they leave out,** to keep P0 neutral: how to write a return, whether to check the work, anything about trust. Nothing about grading either: the frontier agent knows that, and a brief can pass it on. Test files come up only where they limit the role: P3 and P4's `implement` can't change them (your choice, 2026-11-30, as `p0.md` states the edit lock), and `test` can change only them, with a shell that runs only pytest.
- **Instead of OpenCode's own:** a config agent's prompt replaces OpenCode's default prompt for the model, and for `explore` also OpenCode's built-in explore prompt (`agent/prompt/explore.txt`). That one tells the agent to use Bash for file operations, which our `explore` hasn't got, to adapt to "the thoroughness level specified by the caller" and to report "clearly": rules on the brief and the return that P0 leaves out. Its description ("quick", "medium" or "very thorough") is replaced too.

**In P2–P4** the return is a result file, not the last message, so each role has a version that ends with the result-file instruction instead of "Your last message is the only thing the caller gets back" (ticket 02, 2026-12-01):

| Role | P2–P4 file | Schema |
|---|---|---|
| `explore` | `explore-result-file.md` | `explore-return.schema.json` |
| `implement` | P2 `implement-result-file.md`; P3 and P4 `implement-no-test-files-result-file.md` | `return.schema.json` |
| `test` (P4) | `test-result-file.md` | `return.schema.json` |

- Each ends "Keep working until the task is done. Then write your return to /handover/result.json, as JSON that matches the schema below. The file is outside the repository: its path starts with /handover, not with /testbed. The schema:". The config follows it with the role's schema and `result-file-end.md`: "The caller gets only this file, not your messages. A return that doesn't match the schema is rejected, and you'll be asked to write it again." (ticket 18). It's true: up to 3 re-prompts with the checker's error, then a report failure.
- `explore` there "can't change files in the repository" and `test` can't change "any other file in the repository", since both write the result file outside it.
- Since ticket 18 the configs use these in P2–P4; `implement-no-test-files.md` and `test.md` are gone.
- **The re-prompts** (ticket 18, drafts; `cluster/bundle/plugin/returns.js`). P0 and P1: "Your last message had no text. Write your answer to the caller." P2–P4: "Your return can't be used: …", with the checker's error, then "Write it to /handover/result.json again, as JSON that matches the schema in your instructions. The file is outside the repository: its path starts with /handover, not with /testbed. For this turn, you can only read and search files, and write that file with your write or edit tool." The last sentence states the limit the plugin enforces, as `p0.md` states the edit lock.

## The return schemas (P2–P4, ticket 02)

Two files in `cluster/bundle/prompts/`, each the same in P2, P3 and P4 (your choices, 2026-12-01). The plugin checks each return against its role's schema, and the role's prompt pastes the schema in whole, so each field carries a `description` that tells the subagent what goes in it.

- **`return.schema.json`, for `implement` and `test`:** `status` (`done`, `partial` or `failed`), `summary`, `files_changed` (paths relative to `/testbed`), `commands` (each with its `command` and a `result` of a line or two) and `open_problems`. `commands` asks for the commands run to check the work, such as tests or scripts, not every `ls` and `grep`. `summary` isn't in the old plan's four parts; it carries what the subagent did and found.
- **`explore-return.schema.json`, for `explore`:** `status`, `findings`, `relevant_files` (plain paths; `findings` says why they matter) and `open_problems`. `explore` can't change files or run commands, so the other format's `files_changed` and `commands` would always be empty, and it might list its searches as commands.
- **No other field is allowed** (`additionalProperties: false`), so every return of a kind has the same shape. **No filled-in example:** the pilot had no unusable return in 28 (ticket 35).
- **Checked on the laptop** (2026-12-01, Ajv 8.20 in strict mode): the 15 hand-written returns in `cluster/bundle/tests/returns.json` are each accepted or rejected as the case says.

## The task tool's description: `task.md` (ticket 17 draft)

The same in P0–P4 (`decisions.md`, "Agents and tools"). The protocol plugin puts it in place of OpenCode's `tool/task.txt`, and OpenCode appends its list of the variant's roles: "Available agent types and the tools they have access to:", then one line per role with its description (above).

- **What it says:** what the tool does (hands a task to a subagent, which works in the same repository with its role's tools), how to call it (`subagent_type`, and the task in `prompt`), that a new subagent sees only its brief, and that its last message comes back as the return. "Brief" and "return" are `p0.md`'s words.
- **What it leaves out** of OpenCode's: when not to use the tool, "Launch multiple agents concurrently", "do not duplicate that work yourself", "The agent's outputs should generally be trusted", and the hints on what a brief should say and how to verify. These are the trust, verification, parallelism and duplication that `decisions.md` keeps out.
- **The parameters** stay OpenCode's, with their own short descriptions: `description`, `prompt`, `subagent_type`, `task_id` (resuming, allowed since ticket 17) and `command`.

## Variations tried (ticket 35)

Each version of the texts that ran, what it ran on, and what came of it.

**1. Ticket 02's drafts, on the pilot** (job 3719991, 2026-12-06/07: the 5 pilot tasks in all six variants; ticket 24's comment of 2026-12-07, ticket 35's box 1):
- **Returns:** no unusable return, re-prompt or report failure in 28 (19 `implement`, 8 `test`, 1 `explore`); every P2–P4 result file was valid the first time. So no filled-in example.
- **Brief template:** one rejection (spack P4, "## Background" where "## Relevant files" belongs), sent again with the right heading 32 s later. Unchanged.
- **Edit lock:** 19 refusals, 10 of them the `write` tool on `/tmp/opencode/…`, one per trial (two in spack P3), each followed by the shell. The refusal now says, as `p0.md` does, that files outside the repo are fine to write through the shell.
- **P1's line** ("accept their returns without re-checking them"): no effect. All four P1 trials that delegated checked their return straight away. Replaced by the calibrated line ("P1" above).
- **Briefs:** 8 of 18 first `implement` changes were 40 % or more word for word in the brief or the frontier agent's earlier calls. The brief rule is added to the shared part ("P0" above).
- **P3 and P4's test flow** was followed, but 2 of 8 contracts were valid. Left as it is (your choice, 2026-12-07): contract validity is an outcome the study compares.
- **The result file:** subagents shown their own file's name wrote it again or tried to move it in 9 handovers. Fixed in the plugin in ticket 24; the prompts' path sentence stays. **The test role's shell line** says "no redirection but 2>&1 at the end" since ticket 24, and stays.
- **Unchanged:** `base.md`, the blocks P2–P4 add, the role prompts, `task.md`, the two schemas, and every refusal text but the lock's.

**2. Ticket 35's texts, P0 and P1 on the pilot tasks** (commit `cb8c79c`; job 3723088, 2026-12-07, 70 min, 10 at once against the study's server job 3719865; graded by job 3723642). 7 trials finished on their own, 3 hit the output cap (rapid-mlx twice, toqito P0, as in the pilot); 7 returns.
- **The brief rule partly works.** The share of each first `implement` change's new code lines already in the brief or the frontier agent's earlier calls (`context/evidence/brief-code.py`), pilot → try: P0 pypa 100 % → 9 %, dspy 58 % → 35 %, spack (pilot: an empty handover) 43 %; P1 pypa 12 % → 100 % (5 lines, a code block in the brief), spack 92 % → 41 %, dspy 41 % → 0 %, toqito 62 % → an empty handover. The median fell from 60 % to 38 %; 3 of 6 are still at 40 % or more. Three trials quote the rule in their reasoning.
- **It pushed one trial into the lock trick.** Toqito P1 quoted the rule, called it "a guideline", and "given the intricate math" sent a throwaway `implement` brief (a test run) only to lift the lock, then wrote all the code itself. Spack P0 did the same in the pilot, without the rule. Left as it is and reported (your choice, 2026-12-07; `decisions.md`, "Edit lock").
- **P1's line can't be judged here.** All 7 returns were checked, in both variants, which the line allows. Of the correct returns, P0 kept 1 of 3 (it changed 9 and 2 lines of the others), P1 1 of 2 (3 lines of spack's changed). No P1 reasoning mentions the line. Pypa P1's one return was wrong: its code was the frontier agent's own, from the brief; the frontier agent checked the edge cases it had thought of, kept it, and the task failed. Kept (your choice): the main runs' manipulation check decides.
- **So the texts of `cb8c79c` are the final ones.**

## Reference prompts

Copied word for word from the sources on 2026-11-20; in this extract, only the short quotations are left. Tool descriptions are left out unless noted. Placeholders such as `{location}` belong to the sources.

### SWE-rebench leaderboard, tool-based

- **Source:** [swe-rebench.com/about](https://swe-rebench.com/about), tab "Tool-based". The method is described in section 3.2 of the paper ([arXiv 2505.20411](https://arxiv.org/abs/2505.20411)).
- **What it is:** the prompt the SWE-rebench leaderboard uses for every model. In the leaderboard's words: "every model is assessed by using the same minimal ReAct-style agentic framework [2], identical prompts and default generation hyperparameters as recommended by the model developers", and "While model-specific tuning or a different scaffolding could potentially yield higher scores for a given model, our focus is on establishing a reliable baseline of model capabilities in a common setting."
- **Not shown:** the page's text-based version, for models used without tool calls.
- **Used for:** the opening line, "no one will answer questions", steps 1–7, and "general, not hardcoded".

**System prompt:**

*(The full text is not in this extract. It is at the source above.)*

**Demonstration**, the example conversation that follows the system prompt's last line:

*(The full text is not in this extract. It is at the source above.)*

**Tool definition** (tab "Tool info"):

*(The full text is not in this extract. It is at the source above.)*

### Anthropic: Claude 3.5 Sonnet on SWE-bench Verified

- **Source:** [Raising the bar on SWE-bench Verified with Claude 3.5 Sonnet](https://www.anthropic.com/engineering/swe-bench-sonnet), published 2025-01-06.
- **Result:** 49% on SWE-bench Verified with the upgraded Claude 3.5 Sonnet, against 45% for the previous best.
- **Design:** "Our design philosophy when creating the agent scaffold optimized for updated Claude 3.5 Sonnet was to give as much control as possible to the language model itself, and keep the scaffolding minimal."
- **How it is sent:** the prompt is the first user message. `{location}` is the repository path, and `{pr_description}` is the issue.
- **Not shown:** the page's specs for the `bash` and `str_replace_editor` tools.
- **Used for:** the five-step workflow.

*(The full text is not in this extract. It is at the source above.)*

### mini-swe-agent: `swebench.yaml`

- **Source:** [SWE-agent/mini-swe-agent](https://github.com/SWE-agent/mini-swe-agent/blob/147121ff35ba95b6e405bdc846d855dff21c00d3/src/minisweagent/config/benchmarks/swebench.yaml), file `src/minisweagent/config/benchmarks/swebench.yaml` at commit `147121f` (2026-07-06). The latest release is v2.4.6.
- **Where it is used:** the project's README says the [SWE-bench (bash only)](https://www.swebench.com/) leaderboard "evaluates the performance of different LMs with `mini`".
- **Shown:** `system_template` and `instance_template`, where `{{task}}` is the issue.
- **Not shown:** the observation and format-error templates.
- **Used for:** confirms the five-step workflow.

*(The full text is not in this extract. It is at the source above.)*

### OpenAI: GPT-4.1 prompting guide

- **Source:** [GPT-4.1 Prompting Guide](https://developers.openai.com/cookbook/examples/gpt4-1_prompting_guide), now marked as archived. The notebook is `examples/gpt4-1_prompting_guide.ipynb` in [openai/openai-cookbook](https://github.com/openai/openai-cookbook).
- **Results:** GPT-4.1 solved 55% of SWE-bench Verified. These are the only published numbers for the effect of individual prompt parts, measured internally and on GPT-4.1 only:
  - the three reminders below "increased our internal SWE-bench Verified score by close to 20%";
  - "inducing explicit planning increased the pass rate by 4%".
- **Not shown:** the `python` tool description, which explains its own patch format.
- **Used for:** "keep working until the issue is resolved", the `/testbed` and no-internet line, and "graded by hidden tests".

The three reminders:

1. **Persistence:**

````text
You are an agent - please keep going until the user’s query is completely resolved, before ending your turn and yielding back to the user. Only terminate your turn when you are sure that the problem is solved.
````

2. **Tool-calling:**

````text
If you are not sure about file content or codebase structure pertaining to the user’s request, use your tools to read files and gather the relevant information: do NOT guess or make up an answer.
````

3. **Planning [optional]:**

````text
You MUST plan extensively before each function call, and reflect extensively on the outcomes of the previous function calls. DO NOT do this entire process by making function calls only, as this can impair your ability to solve the problem and think insightfully.
````

The SWE-bench Verified system prompt (`SYS_PROMPT_SWEBENCH`):

*(The full text is not in this extract. It is at the source above.)*

### OpenCode v1.19.5: `default.txt`

- **Source:** [`packages/opencode/src/session/prompt/default.txt`](https://github.com/anomalyco/opencode/blob/v1.19.5/packages/opencode/src/session/prompt/default.txt) at tag v1.19.5.
- **What it is:** the prompt OpenCode gives models it doesn't recognize by name (GLM, Qwen and DeepSeek among them) when an agent has no prompt of its own (`plan-review-evidence.md`). The frontier agent's prompt replaces it in every variant.
- **Why it is not used:** see "Left out" under B.

*(The full text is not in this extract. It is at the source above.)*
