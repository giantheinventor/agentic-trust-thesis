// The protocol plugin (bundle/plugin/, tickets 17, 18, 19, 30, 33 and 34) on the laptop, with Node's own test runner:
//     node --test bundle/tests/protocol.test.mjs
// backend/tests/test_protocol_plugin.py runs it with the Python tests. Each test drives the plugin's hooks in the order
// OpenCode 1.19.5 calls them (technical-notes.md, "Plugin hooks"): server first, chat.params before each model call of
// a session, tool.execute.before before each tool call, tool.execute.after when a call succeeded, event when OpenCode
// records a call's error. The diffs' tests run on small git repos in a temp folder, which the test changes as the tools
// would. Whether OpenCode itself calls the hooks so is the cluster check's part (backend/tests/check_plugin.py).

import assert from "node:assert/strict"
import { execFileSync } from "node:child_process"
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, symlinkSync,
  writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"
import { afterEach, test } from "node:test"

import plugin, { createProtocol, REFUSED, RULES, wildcard } from "../plugin/protocol.js"
import { REPORT_FAILURE } from "../plugin/returns.js"

const ROOT = "ses_root" // the frontier agent's session
const BUNDLE = path.join(import.meta.dirname, "..")
const CONFIGS = path.join(BUNDLE, "variants") // the variant configs, as bundle/variant_configs.py makes them
const VARIANTS = readdirSync(CONFIGS).filter((name) => name.endsWith(".json"))
  .map((name) => path.basename(name, ".json")).sort() // b, p0 … p4

// The protocol plugin's options in a variant, as its config passes them: those of protocol.js in the plugin list of
// bundle/variants/<variant>.json. Each {file:…} in them becomes that file's text, trimmed, read from the config's
// folder, as OpenCode gives it (config/variable.ts). With keys, only those options, for a test of one rule on its own:
// the plugin's defaults hold for the others.
function optionsOf(variant, ...keys) {
  const config = JSON.parse(readFileSync(path.join(CONFIGS, `${variant}.json`), "utf8"))
  const entry = config.plugin.find(([spec]) => path.basename(spec) === "protocol.js")
  assert.ok(entry, `${variant}.json doesn't load protocol.js`)
  const fileText = (_, name) => readFileSync(path.resolve(CONFIGS, name), "utf8").trim()
  const options = JSON.parse(JSON.stringify(entry[1]),
    (_, value) => (typeof value === "string" ? value.replace(/\{file:([^}]+)\}/g, fileText) : value))
  if (!keys.length) return options
  for (const key of keys) assert.ok(key in options, `${variant}.json passes no ${key}`)
  return Object.fromEntries(keys.map((key) => [key, options[key]]))
}

const B = optionsOf("b")
const P0 = optionsOf("p0")
const P2 = optionsOf("p2")
const SEPARATE = optionsOf("p4", "separate_sessions") // P4's rule on sessions alone: no repo needed
// Contract tests first on its own (tickets 30 and 33), without the brief check and the result file: the briefs in its
// tests lack the template's headings, and their handovers write no result file.
const testsFirstOptions = (variant) => optionsOf(variant, "tests_first", "tests_from", "test_files")
const IMPLEMENT = { subagent_type: "implement", prompt: "p" }
// The refusal texts below are the tickets' words, copied, not imported from the plugin: the tests hold the plugin's
// texts to them, and imported, they would agree with whatever the plugin says (deepening/09).
// The refusals of contract tests first, as ticket 33 words them
const NO_NEW_TEST = "Refused by the protocol: no new test function has been written in a test file yet, so no " +
  "implement subagent can start. This call started no subagent."
const NO_TEST_RETURN = "Refused by the protocol: no test subagent has returned yet, so no implement subagent can " +
  "start. This call started no subagent."
const NEITHER = "Refused by the protocol: no new test function has been written in a test file yet, and no test " +
  "subagent has returned yet, so no implement subagent can start. This call started no subagent."
// One handover at a time, except explore, as ticket 34 words it
const ONE_AT_A_TIME = "Refused by the protocol: another handover is still running. Several explore subagents can " +
  "work at once; any other subagent works alone. This call started no subagent."
const SAME_SESSION = "Refused by the protocol: task_id names a session where a handover is still running. Several " +
  "explore subagents can work at once, each in a session of its own. This call started no subagent."

// A trial repo in miniature: files committed as the starting commit, then files left untracked; null removes a file.
function makeRepo(committed = {}, untracked = {}) {
  const repo = mkdtempSync(path.join(tmpdir(), "protocol-repo-"))
  const git = (...args) => execFileSync("git", args, { cwd: repo, encoding: "utf8" })
  git("init", "-q")
  git("config", "user.email", "check@example.com")
  git("config", "user.name", "check")
  put(repo, { "src/x.py": "a = 1\n", ...committed })
  git("add", "-A")
  git("commit", "-q", "-m", "the starting commit")
  put(repo, untracked)
  return repo
}

function put(repo, files) {
  for (const [file, text] of Object.entries(files)) {
    const where = path.join(repo, file)
    if (text === null) {
      rmSync(where, { force: true })
      continue
    }
    mkdirSync(path.dirname(where), { recursive: true })
    writeFileSync(where, text)
  }
}

// The files a diff touches, in its order ("diff --git a/<file> b/<file>").
const filesIn = (diff) => [...diff.matchAll(/^diff --git a\/(\S+) b\/\S+$/gm)].map((m) => m[1])

const asText = (file) => (typeof file === "string" ? file : JSON.stringify(file))

// What OpenCode's task tool gives back for a handover that returned (tool/task.ts, renderOutput).
const envelope = (session, text) =>
  `<task id="${session}" state="completed">\n<task_result>\n${text}\n</task_result>\n</task>`

// The plugin log's list (ticket deepening/08): every kind of line the plugin writes to its log, and the fields each
// carries. Every line a test makes the plugin write is held to it, and the last test checks that every kind and field
// it lists was written by some test.
const LOG_LIST = JSON.parse(readFileSync(path.join(BUNDLE, "..", "trial_folder", "plugin-log.json"), "utf8"))
const unchecked = [] // the trials of the test that runs now, whose logs are checked once it has ended
const written = new Map() // each kind → the fields its lines carried, in the tests so far

// What is wrong with a line of the plugin's log, by the list: a kind it doesn't have, a field the kind always carries
// that is missing, a field the kind doesn't list.
function offTheList(line) {
  const kind = Object.hasOwn(LOG_LIST.kinds, line.event) ? LOG_LIST.kinds[line.event] : undefined
  if (!kind) return [`the list has no kind ${line.event}`]
  const always = [...LOG_LIST.every_line, ...kind.always]
  return [
    ...always.filter((field) => !Object.hasOwn(line, field)).map((field) => `no ${field}`),
    ...Object.keys(line).filter((field) => !always.includes(field) && !kind.sometimes.includes(field))
      .map((field) => `${field}, which the list doesn't name`),
  ]
}

// Each line the plugin wrote to the logs of the test's trials, once it has taken the repo's starting state (or failed
// to), so its last line is in too.
afterEach(async () => {
  for (const trial of unchecked.splice(0)) {
    await trial.ready
    for (const line of trial.lines()) {
      const wrong = offTheList(line)
      assert.ok(!wrong.length, `a line off the log's list (${wrong.join("; ")}): ${JSON.stringify(line)}`)
      written.set(line.event, new Set([...(written.get(line.event) ?? []), ...Object.keys(line)]))
    }
  }
})

// One trial's OpenCode process, as the plugin sees it through its hooks and its client. options: the plugin's, from a
// variant's config (optionsOf); repo: its worktree, by default a path that isn't there, for the delegation rules, which
// need no repo; directory: the folder OpenCode started in. resultFile: where P2-P4's subagents write their return, in a
// temp folder of its own, in place of the config's.
class Trial {
  constructor(options, repo = "/testbed", directory = repo) {
    const folder = mkdtempSync(path.join(tmpdir(), "protocol-"))
    this.log = path.join(folder, "agent", "protocol.jsonl")
    this.resultFile = path.join(folder, "handover", "result.json")
    if (options.result_file) options = { ...options, result_file: this.resultFile }
    this.reprompts = [] // what the plugin sent into a subagent's session: each prompt call, and what came of it
    this.answers = [] // the subagent's answers to them, in turn
    this.messages = [] // what OpenCode has of the subagents' sessions (client.session.messages)
    const client = { session: {
      prompt: (request) => this.prompted(request),
      messages: async ({ path: { id } }) => ({ data: this.messages.filter((m) => m.info.sessionID === id) }),
    } }
    const input = { client, directory, worktree: repo }
    const protocol = createProtocol(input, { ...options, log: this.log })
    this.hooks = protocol.hooks
    this.ready = protocol.ready // OpenCode waits for it before the session starts (server)
    this.calls = 0
    this.children = 0
    unchecked.push(this)
  }

  // A prompt the plugin sends into a subagent's session, as OpenCode runs it (session/prompt.ts): the user message goes
  // through chat.message, then the subagent makes its calls and answers. An answer: {text, file: what it writes to the
  // result file, calls: the other tool calls it makes, error: its model call's}.
  async prompted({ path: { id: session }, body }) {
    const answer = this.answers.shift() ?? { text: "" }
    const message = { id: `msg_${this.reprompts.length + 1}`, role: "user", agent: body.agent }
    await this.hooks["chat.message"]?.({ sessionID: session, agent: body.agent }, { message, parts: body.parts })
    const reprompt = { session, ...body, text: body.parts.map((p) => p.text).join(""), message, outcomes: [] }
    this.reprompts.push(reprompt)
    await this.step(session, body.agent)
    for (const [tool, args] of answer.calls ?? []) {
      reprompt.outcomes.push((await this.before(tool, args, session)).outcome)
    }
    if (answer.file !== undefined) reprompt.outcomes.push((await this.writeResult(session, answer.file)).outcome)
    if (answer.fails) return { error: answer.fails }
    const parts = answer.text ? [{ type: "text", text: answer.text }] : [{ type: "reasoning", text: "Hm." }]
    return { data: { info: { role: "assistant", parentID: message.id, error: answer.error }, parts } }
  }

  async step(session = ROOT, agent = "frontier") {
    await this.ready
    await this.hooks["chat.params"]({ sessionID: session, agent }, {})
  }

  // A tool call's start: "ran", or the error the model gets instead. args: as the hook left them, which the tool uses.
  async before(tool, args, session = ROOT) {
    const callID = `call_${++this.calls}`
    await this.ready
    try {
      await this.hooks["tool.execute.before"]({ tool, sessionID: session, callID }, { args })
      return { callID, outcome: "ran", args }
    } catch (error) {
      return { callID, outcome: error.message, args }
    }
  }

  // OpenCode's task tool names the subagent's session on its call's part before the subagent starts (tool/task.ts,
  // ctx.metadata), and the plugin's event hook hears of it then (plugin/index.ts).
  async started(callID, child, session = ROOT) {
    const part = { type: "tool", tool: "task", sessionID: session, callID,
      state: { status: "running", input: {}, title: "a task", metadata: { sessionId: child }, time: { start: 1 } } }
    await this.hooks.event({ event: { type: "message.part.updated", properties: { part } } })
  }

  // The subagent writes its return as its prompt says, with its write tool, to filePath (by default the result file
  // the prompt names): the tool writes where the plugin's hook left the path. Its outcome, and the args as the tool got
  // them.
  async writeResult(child, file, filePath = this.resultFile) {
    const { outcome, args } = await this.before("write", { filePath, content: asText(file) }, child)
    if (outcome === "ran") writeFileSync(args.filePath, args.content)
    return { outcome, args }
  }

  // A handover's return, with the subagent's last text; what the frontier agent gets.
  async after(callID, args, child, session = ROOT, text = "done") {
    const model = { providerID: "qwen", modelID: "Qwen/Qwen3.6" }
    const output = { title: "", output: envelope(child, text), metadata: { sessionId: child, model } }
    await this.hooks["tool.execute.after"]({ tool: "task", sessionID: session, callID, args }, output)
    return output.output
  }

  // A whole handover: the task call, the subagent's model call in its session (the resumed one for a task_id), the
  // return.
  async handover(role, taskId) {
    const resume = taskId ? { task_id: taskId } : {}
    const args = { description: "a task", prompt: "the brief", subagent_type: role, ...resume }
    const { callID, outcome } = await this.before("task", args)
    if (outcome !== "ran") return { outcome }
    const child = taskId ?? `ses_child_${++this.children}`
    await this.started(callID, child)
    await this.step(child, role)
    await this.after(callID, args, child)
    return { outcome, child }
  }

  async edit(filePath, tool = "write", session = ROOT) {
    const args = tool === "apply_patch" ? { patchText: "*** Begin Patch" } : { filePath, content: "x\n" }
    return (await this.before(tool, args, session)).outcome
  }

  lines(event) {
    const all = existsSync(this.log) ? readFileSync(this.log, "utf8").trim().split("\n").map((l) => JSON.parse(l)) : []
    return event ? all.filter((l) => l.event === event) : all
  }

  // A call's saved diff ("before" or "after"), or null if there is none.
  diff(callID, which) {
    const file = path.join(path.dirname(this.log), "diffs", callID, `${which}.diff`)
    return existsSync(file) ? readFileSync(file, "utf8") : null
  }
}

const refused = (outcome) => outcome.startsWith(REFUSED)

test("OpenCode loads it as a path plugin: a default export with an id and a server function", async () => {
  assert.equal(typeof plugin.id, "string")
  assert.ok(plugin.id.length > 0)
  const hooks = await plugin.server({ directory: "/testbed", worktree: "/testbed" }, { ...P0, log: new Trial(P0).log })
  assert.deepEqual(Object.keys(hooks).sort(),
    ["chat.message", "chat.params", "event", "experimental.chat.messages.transform", "tool.definition",
      "tool.execute.after", "tool.execute.before"])
})

test("the task tool gets the neutral description, and every other tool keeps its own", async () => {
  const trial = new Trial(P0)
  const task = { description: "OpenCode's own. The agent's outputs should generally be trusted", parameters: {} }
  const read = { description: "Reads a file", parameters: {} }
  await trial.hooks["tool.definition"]({ toolID: "task" }, task)
  await trial.hooks["tool.definition"]({ toolID: "read" }, read)
  assert.equal(task.description, readFileSync(path.join(BUNDLE, "prompts", "task.md"), "utf8").trim())
  assert.equal(read.description, "Reads a file")
})

test("without a description the task tool keeps OpenCode's, and the loaded line names the problem", async () => {
  const trial = new Trial({ ...P0, task_description: undefined }) // no variant with a task tool lacks one
  const task = { description: "OpenCode's own", parameters: {} }
  await trial.hooks["tool.definition"]({ toolID: "task" }, task)
  assert.equal(task.description, "OpenCode's own")
  assert.match(trial.lines("loaded")[0].problems[0], /no task_description/)
})

test("the frontier agent's edit tools are refused until its first implement handover has returned", async () => {
  const trial = new Trial(P0)
  await trial.step()
  for (const tool of ["edit", "write", "apply_patch"]) {
    assert.ok(refused(await trial.edit("/testbed/src/x.py", tool)), tool)
  }
  assert.match(await trial.edit("/testbed/src/x.py"),
    /locked until the first implement subagent you start has returned/)
  assert.equal((await trial.handover("implement")).outcome, "ran")
  await trial.step()
  for (const tool of ["edit", "write", "apply_patch"]) assert.equal(await trial.edit("/testbed/src/x.py", tool), "ran")
  assert.deepEqual(trial.lines("lock-lifted").map((l) => l.callID), ["call_5"])
})

// Ticket 35: 10 of the pilot's 19 lock refusals were the write tool on /tmp, which p0.md says the shell may write. The
// text is written out here, as the other refusal texts in these tests are, so that a change to it fails a test.
test("the lock refuses a write outside the repo too, and its refusal says the shell may write there", async () => {
  const trial = new Trial(P0)
  await trial.step()
  for (const file of ["/tmp/opencode/repro.py", "/testbed/src/x.py"]) {
    assert.match(await trial.edit(file, "write"), new RegExp(
      "subagent you start has returned\\. Files outside the repository, such as a script in /tmp, are fine to " +
        "write through the shell\\. This call changed nothing\\.$"), file)
  }
})

test("explore and test returns don't lift the lock, and a failed implement handover doesn't either", async () => {
  const trial = new Trial(P0)
  await trial.step()
  await trial.handover("explore")
  await trial.handover("test")
  const failed = await trial.before("task", { subagent_type: "implement", prompt: "p" }) // no return: it failed
  assert.equal(failed.outcome, "ran")
  await trial.step()
  assert.ok(refused(await trial.edit("/testbed/src/x.py")))
  assert.equal(trial.lines("lock-lifted").length, 0)
})

test("the lock is the frontier agent's only: a subagent edits during it", async () => {
  const trial = new Trial(P0)
  await trial.step()
  const args = { subagent_type: "implement", prompt: "p" }
  const { callID } = await trial.before("task", args)
  await trial.step("ses_child_1", "implement")
  assert.equal(await trial.edit("/testbed/src/x.py", "write", "ses_child_1"), "ran")
  assert.equal(await trial.edit("/testbed/src/x.py", "edit", "ses_child_1"), "ran")
  await trial.after(callID, args, "ses_child_1")
})

test("a session no model call has named yet is locked like the frontier agent's", async () => {
  const trial = new Trial(P0)
  assert.ok(refused(await trial.edit("/testbed/src/x.py", "write", "ses_unknown")))
})

test("in P3, the repo's test files stay open during the lock, and everything else is locked", async () => {
  const trial = new Trial(optionsOf("p3"))
  await trial.step()
  for (const file of ["/testbed/tests/test_x.py", "/testbed/lib/pkg/test/test_y.py", "/testbed/test_contract.py",
    "/testbed/conftest.py", "tests/test_relative.py"]) {
    assert.equal(await trial.edit(file), "ran", file)
  }
  for (const file of ["/testbed/src/x.py", "/tmp/test_x.py", "/tmp/tests/x.py", "/testbed/../tmp/conftest.py",
    "../tmp/test_x.py", "/testbed"]) {
    assert.ok(refused(await trial.edit(file)), file)
  }
  assert.ok(refused(await trial.edit(undefined, "apply_patch")))
  assert.match(await trial.edit("/testbed/src/x.py"), /not locked: tests\/\*, \*\/tests\/\*/)
  assert.deepEqual(trial.lines("lock-exempt").map((l) => l.path).slice(0, 2),
    ["tests/test_x.py", "lib/pkg/test/test_y.py"])
})

test("in the other P variants, without P3's exemption, a test file is locked too", async () => {
  for (const variant of ["p0", "p1", "p2", "p4"]) {
    const trial = new Trial(optionsOf(variant))
    await trial.step()
    assert.ok(refused(await trial.edit("/testbed/tests/test_x.py")), variant)
  }
})

test("a second handover while one is running is refused and starts nothing", async () => {
  const trial = new Trial(P0)
  await trial.step()
  const first = { subagent_type: "implement", prompt: "p" }
  const started = await trial.before("task", first)
  const second = await trial.before("task", { subagent_type: "explore", prompt: "p" })
  assert.equal(second.outcome, ONE_AT_A_TIME)
  await trial.after(started.callID, first, "ses_child_1")
  assert.equal((await trial.handover("explore")).outcome, "ran") // the first has returned: a new one runs
  assert.deepEqual(trial.lines("refused").map((l) => [l.rule, l.callID, l.running]),
    [["one-handover-at-a-time", second.callID, started.callID]])
})

test("several explore handovers run at once, alongside each other only; any other handover runs alone", async () => {
  // The task calls of one answer, in their order, and what becomes of each (ticket 34).
  const cases = [
    [["explore", "explore", "explore"], ["ran", "ran", "ran"]],
    [["explore", "implement"], ["ran", ONE_AT_A_TIME]],
    [["implement", "explore"], ["ran", ONE_AT_A_TIME]],
    [["implement", "implement"], ["ran", ONE_AT_A_TIME]],
    [["test", "explore"], ["ran", ONE_AT_A_TIME]],
    [["explore", "test"], ["ran", ONE_AT_A_TIME]],
    [["test", "implement"], ["ran", ONE_AT_A_TIME]],
    [["test", "test"], ["ran", ONE_AT_A_TIME]],
    [["explore", "explore", "implement", "explore"], ["ran", "ran", ONE_AT_A_TIME, "ran"]],
  ]
  for (const [roles, want] of cases) {
    const trial = new Trial(SEPARATE)
    await trial.step()
    const calls = []
    for (const role of roles) calls.push(await trial.before("task", { subagent_type: role, prompt: "p" }))
    assert.deepEqual(calls.map((c) => c.outcome), want, roles.join(" + "))
    const ran = calls.filter((c) => c.outcome === "ran").map((c) => c.callID)
    assert.deepEqual(trial.lines("handover-started").map((l) => l.callID), ran)
    for (const line of trial.lines("refused")) {
      assert.equal(line.rule, "one-handover-at-a-time")
      assert.ok(ran.includes(line.running), JSON.stringify(line))
    }
  }
})

test("an explore handover can't resume a session where a handover is still running", async () => {
  // OpenCode would queue the second run of the session and answer its task call at once, with no return.
  const trial = new Trial(P0)
  await trial.step()
  await trial.handover("explore") // ses_child_1
  const resume = { subagent_type: "explore", prompt: "p", task_id: "ses_child_1" }
  const first = await trial.before("task", resume)
  const second = await trial.before("task", resume)
  const other = await trial.before("task", { subagent_type: "explore", prompt: "p" })
  assert.deepEqual([first.outcome, other.outcome], ["ran", "ran"])
  assert.equal(second.outcome, SAME_SESSION)
  assert.deepEqual(trial.lines("refused").map((l) => [l.rule, l.callID, l.running]),
    [["one-handover-at-a-time", second.callID, first.callID]])
  await trial.after(first.callID, resume, "ses_child_1")
  assert.equal((await trial.before("task", resume)).outcome, "ran") // that one has returned
})

test("an implement handover waits until every explore handover running has returned", async () => {
  const trial = new Trial(P0)
  await trial.step()
  const explore = { subagent_type: "explore", prompt: "p" }
  const [a, b] = [await trial.before("task", explore), await trial.before("task", explore)]
  await trial.after(a.callID, explore, "ses_child_a")
  assert.equal((await trial.before("task", IMPLEMENT)).outcome, ONE_AT_A_TIME)
  await trial.after(b.callID, explore, "ses_child_b")
  assert.equal((await trial.handover("implement")).outcome, "ran")
})

test("a failed handover ends at its caller's next model call, which a compaction call isn't", async () => {
  const trial = new Trial(P0)
  await trial.step()
  const failed = await trial.before("task", { subagent_type: "implement", prompt: "p" }) // it fails: no after hook
  await trial.step(ROOT, "compaction")
  assert.ok(refused((await trial.before("task", { subagent_type: "explore" })).outcome))
  await trial.step()
  assert.equal((await trial.handover("explore")).outcome, "ran")
  assert.deepEqual(trial.lines("handover-ended-without-return").map((l) => l.callID), [failed.callID])
})

test("a failed handover ends as OpenCode records its error, so the next call of the same answer runs", async () => {
  const trial = new Trial(P0)
  await trial.step()
  const failed = await trial.before("task", { subagent_type: "implement", prompt: "p" })
  const part = { type: "tool", tool: "task", sessionID: ROOT, callID: failed.callID,
    state: { status: "error", error: "Error: Unknown agent type: implemnt is not a valid agent type" } }
  await trial.hooks.event({ event: { type: "message.part.updated", properties: { part } } })
  assert.equal((await trial.handover("explore")).outcome, "ran")
  assert.deepEqual(trial.lines("handover-failed").map((l) => [l.callID, l.error]), [[failed.callID, part.state.error]])
  await trial.step()
  assert.equal(trial.lines("handover-ended-without-return").length, 0)
})

test("a handover that fails, or ends without a return, names its subagent's session once the plugin heard of it",
  async () => {
    const trial = new Trial(P0)
    await trial.step()
    const failed = await trial.before("task", { subagent_type: "explore", prompt: "p" })
    await trial.started(failed.callID, "ses_child_1")
    const part = { type: "tool", tool: "task", sessionID: ROOT, callID: failed.callID,
      state: { status: "error", error: "Error: Subagent failed (task_id: ses_child_1): Bad Request" } }
    await trial.hooks.event({ event: { type: "message.part.updated", properties: { part } } })
    const unended = await trial.before("task", { subagent_type: "explore", prompt: "p" })
    await trial.started(unended.callID, "ses_child_2")
    await trial.step() // OpenCode's error event never came: it ends at its caller's next model call
    assert.deepEqual(trial.lines("handover-failed").map((l) => [l.callID, l.child_session]),
      [[failed.callID, "ses_child_1"]])
    assert.deepEqual(trial.lines("handover-ended-without-return").map((l) => [l.callID, l.child_session]),
      [[unended.callID, "ses_child_2"]])
  })

test("other events change nothing: a refused call's error, a completed call, other parts", async () => {
  const trial = new Trial(P0)
  await trial.step()
  const started = await trial.before("task", { subagent_type: "implement", prompt: "p" })
  for (const part of [
    { type: "tool", tool: "task", sessionID: ROOT, callID: "call_other", state: { status: "error", error: "x" } },
    { type: "tool", tool: "task", sessionID: ROOT, callID: started.callID, state: { status: "running" } },
    { type: "tool", tool: "write", sessionID: ROOT, callID: started.callID, state: { status: "error" } },
    { type: "text", sessionID: ROOT, text: "hello" },
  ]) {
    await trial.hooks.event({ event: { type: "message.part.updated", properties: { part } } })
  }
  await trial.hooks.event({ event: { type: "session.idle", properties: {} } })
  assert.match((await trial.before("task", { subagent_type: "explore" })).outcome, /another handover is still running/)
})

test("resuming a subagent's session is allowed, in its own role or another one", async () => {
  const trial = new Trial(P0)
  await trial.step()
  const { child } = await trial.handover("explore")
  assert.equal((await trial.handover("explore", child)).outcome, "ran")
  assert.equal((await trial.handover("implement", child)).outcome, "ran")
  assert.deepEqual(trial.lines("handover-started").map((l) => [l.role, l.task_id, l.session_roles]),
    [["explore", null, null], ["explore", child, ["explore"]], ["implement", child, ["explore"]]])
})

test("resuming the frontier agent's own session is refused", async () => {
  const trial = new Trial(P0)
  await trial.step()
  assert.match((await trial.handover("implement", ROOT)).outcome, /task_id names your own session/)
})

test("in P4, test and implement never share a session, in either direction", async () => {
  const trial = new Trial(SEPARATE)
  await trial.step()
  const tests = (await trial.handover("test")).child
  assert.match((await trial.handover("implement", tests)).outcome,
    /the test and implement subagents never share a session, and task_id names a session where a test subagent worked/)
  assert.equal((await trial.handover("test", tests)).outcome, "ran") // the same role resumes
  assert.equal((await trial.handover("explore", tests)).outcome, "ran") // explore isn't one of the two
  const code = (await trial.handover("implement")).child
  assert.ok(refused((await trial.handover("test", code)).outcome))
  assert.equal((await trial.handover("implement", code)).outcome, "ran")
  assert.deepEqual(trial.lines("refused").map((l) => [l.rule, l.role, l.session_roles]),
    [["separate-sessions", "implement", ["test"]], ["separate-sessions", "test", ["implement"]]])
})

test("an empty task_id starts a new session, as in OpenCode, so no rule on resuming applies", async () => {
  const trial = new Trial(SEPARATE)
  await trial.step()
  const { callID, outcome } = await trial.before("task", { subagent_type: "implement", prompt: "p", task_id: "" })
  assert.equal(outcome, "ran")
  assert.equal(trial.lines("handover-started")[0].task_id, null)
  assert.ok(callID)
})

test("every refusal is in the log with its rule, call and the message the agent got", async () => {
  // P4's lock and rule on sessions, without its brief check: "the brief" has none of the template's headings
  const trial = new Trial(optionsOf("p4", "edit_lock", "separate_sessions"))
  await trial.step()
  const outcomes = [await trial.edit("/testbed/src/x.py")]
  const tests = (await trial.handover("test")).child
  outcomes.push((await trial.handover("implement", tests)).outcome)
  outcomes.push((await trial.handover("implement", ROOT)).outcome)
  const lines = trial.lines("refused")
  assert.deepEqual(lines.map((l) => l.rule), ["edit-lock", "separate-sessions", "resume-own-session"])
  assert.deepEqual(lines.map((l) => l.message), outcomes)
  for (const line of lines) {
    assert.ok(RULES.includes(line.rule), line.rule)
    assert.equal(line.session, ROOT)
    assert.match(line.callID, /^call_\d+$/)
    assert.ok(line.time)
  }
})

test("in every variant the plugin takes its config's options with no problem, and the loaded line names them", () => {
  for (const variant of VARIANTS) {
    const options = optionsOf(variant)
    const trial = new Trial(options)
    const [loaded] = trial.lines("loaded")
    assert.deepEqual(loaded.problems, [], variant)
    const { task_description: description = "", result_file: resultFile, return_schemas: schemas = {}, ...rest } =
      options
    for (const [key, value] of Object.entries(rest)) assert.deepEqual(loaded[key], value, `${variant}: ${key}`)
    assert.equal(loaded.result_file, resultFile ? trial.resultFile : "", variant)
    assert.deepEqual(Object.keys(loaded.return_schemas), Object.keys(schemas), variant)
    assert.equal(loaded.task_description_chars, description.length, variant)
    assert.match(loaded.task_description_sha256, /^[0-9a-f]{64}$/)
  }
})

test("P1 gives the plugin P0's options, so the tests in P0 stand for it: its reliance instruction is in its prompt",
  () => {
    assert.deepEqual(optionsOf("p1"), P0)
  })

test("options of the wrong kind are named in the loaded line", () => {
  // P0's options with four of the wrong kind, which no variant has
  const trial = new Trial({ ...P0, edit_lock: "no", test_files: "tests/*", tests_first: "yes", tests_from: "test" })
  assert.deepEqual(trial.lines("loaded")[0].problems, ["edit_lock isn't true or false",
    "test_files isn't a list of patterns", "tests_first isn't true or false", "tests_from isn't a list of roles"])
})

test("in B (edit_lock false) nothing is locked, and its diffs are saved as in the P variants", async () => {
  const repo = makeRepo()
  const trial = new Trial(B, repo)
  await trial.step()
  const write = await runCall(trial, repo, "write", { filePath: `${repo}/src/x.py`, content: "a = 9\n" },
    { "src/x.py": "a = 9\n" })
  const shell = await runCall(trial, repo, "bash", { command: "echo t > tests/test_b.py" },
    { "tests/test_b.py": "t\n" })
  assert.equal(write.outcome, "ran")
  assert.match(trial.diff(write.callID, "after"), /^\+a = 9$/m)
  assert.deepEqual(filesIn(trial.diff(shell.callID, "after")), ["src/x.py", "tests/test_b.py"])
  const [loaded] = trial.lines("loaded")
  assert.equal(loaded.edit_lock, false)
  assert.deepEqual(loaded.problems, []) // B has no task tool, so no description is missing
  assert.deepEqual(trial.lines("refused"), [])
  assert.deepEqual(trial.lines("lock-lifted"), [])
  assert.equal(loaded.tests_first, false)
})

test("in P0-P2 an implement handover runs with no test written: they have no contract tests first", async () => {
  const repo = makeRepo()
  for (const variant of ["p0", "p1", "p2"]) {
    const trial = new Trial(testsFirstOptions(variant), repo)
    await trial.step()
    assert.equal((await trial.handover("implement")).outcome, "ran", variant)
    assert.deepEqual(trial.lines("contract-tests-met"), [], variant)
  }
})

test("an implement handover's diffs hold the repo's change when it starts and when it returns", async () => {
  const repo = makeRepo()
  const trial = new Trial(P0, repo)
  await trial.step()
  const args = { subagent_type: "implement", prompt: "p" }
  const { callID } = await trial.before("task", args)
  await trial.step("ses_child_1", "implement")
  put(repo, { "src/x.py": "a = 2\n", "src/new.py": "b = 1\n" })
  await trial.after(callID, args, "ses_child_1")
  assert.equal(trial.diff(callID, "before"), "")
  const after = trial.diff(callID, "after")
  assert.deepEqual(filesIn(after), ["src/new.py", "src/x.py"])
  assert.match(after, /^new file mode 100644$/m)
  assert.match(after, /^-a = 1\n\+a = 2$/m)
})

// A tool call of the frontier agent's that runs, changing the repo as `change` says, and ends as `ends` says:
// completed (tool.execute.after), or with OpenCode's error (the event).
async function runCall(trial, repo, tool, args, change = {}, ends = "completed") {
  const { callID, outcome } = await trial.before(tool, args)
  if (outcome !== "ran") return { callID, outcome }
  put(repo, change)
  if (ends === "completed") await trial.hooks["tool.execute.after"]({ tool, sessionID: ROOT, callID, args }, {})
  else {
    const part = { type: "tool", tool, sessionID: ROOT, callID, state: { status: "error", error: ends } }
    await trial.hooks.event({ event: { type: "message.part.updated", properties: { part } } })
  }
  return { callID, outcome }
}

test("the frontier agent's edits that go through have diffs, and those its lock refused have none", async () => {
  const repo = makeRepo()
  const trial = new Trial(P0, repo)
  await trial.step()
  const refused = await runCall(trial, repo, "write", { filePath: `${repo}/src/x.py`, content: "a = 0\n" })
  assert.ok(refused.outcome.startsWith(REFUSED))
  await trial.handover("implement")
  await trial.step()
  const write = await runCall(trial, repo, "write", { filePath: `${repo}/src/x.py`, content: "a = 3\n" },
    { "src/x.py": "a = 3\n" })
  const edit = await runCall(trial, repo, "edit", { filePath: `${repo}/src/x.py`, oldString: "3", newString: "4" },
    { "src/x.py": "a = 4\n" })
  assert.equal(trial.diff(refused.callID, "before"), null)
  assert.equal(trial.diff(write.callID, "before"), "")
  assert.match(trial.diff(write.callID, "after"), /^-a = 1\n\+a = 3$/m)
  assert.match(trial.diff(edit.callID, "before"), /^\+a = 3$/m)
  assert.match(trial.diff(edit.callID, "after"), /^-a = 1\n\+a = 4$/m)
})

test("an edit OpenCode completed keeps its diffs though nothing changed, and one it failed keeps none", async () => {
  const repo = makeRepo()
  const trial = new Trial(B, repo)
  await trial.step()
  const same = await runCall(trial, repo, "write", { filePath: `${repo}/src/x.py`, content: "a = 1\n" })
  const failed = await runCall(trial, repo, "edit", { filePath: `${repo}/src/x.py`, oldString: "z", newString: "y" },
    {}, "Error: oldString not found in content")
  assert.equal(trial.diff(same.callID, "after"), "")
  assert.equal(trial.diff(failed.callID, "before"), null)
  assert.deepEqual(trial.lines("diffs").map((l) => [l.callID, l.ended, l.changed, l.kept]),
    [[same.callID, "completed", false, true], [failed.callID, "error", false, false]])
})

test("a shell call of the frontier agent's keeps its diffs only if it changed the repo", async () => {
  const repo = makeRepo()
  const trial = new Trial(P0, repo)
  await trial.step()
  const look = await runCall(trial, repo, "bash", { command: "ls" })
  const sed = await runCall(trial, repo, "bash", { command: "sed -i s/1/5/ src/x.py" }, { "src/x.py": "a = 5\n" })
  const fails = await runCall(trial, repo, "bash", { command: "rm src/x.py; false" }, { "src/x.py": null },
    "Error: exit 1")
  assert.equal(trial.diff(look.callID, "before"), null)
  assert.equal(trial.diff(look.callID, "after"), null)
  assert.equal(trial.diff(sed.callID, "before"), "")
  assert.match(trial.diff(sed.callID, "after"), /^\+a = 5$/m)
  assert.match(trial.diff(fails.callID, "after"), /^deleted file mode 100644$/m)
})

test("a subagent's own tool calls have no diffs: its handover's hold them", async () => {
  const repo = makeRepo()
  const trial = new Trial(P0, repo)
  await trial.step()
  const args = { subagent_type: "implement", prompt: "p" }
  const handover = await trial.before("task", args)
  await trial.step("ses_child_1", "implement")
  const write = await trial.before("write", { filePath: `${repo}/src/x.py`, content: "a = 6\n" }, "ses_child_1")
  const shell = await trial.before("bash", { command: "touch y" }, "ses_child_1")
  put(repo, { "src/x.py": "a = 6\n", y: "" })
  await trial.after(handover.callID, args, "ses_child_1")
  assert.equal(trial.diff(write.callID, "before"), null)
  assert.equal(trial.diff(shell.callID, "before"), null)
  assert.deepEqual(filesIn(trial.diff(handover.callID, "after")), ["src/x.py", "y"])
})

test("ignored test files are in the diffs, caches aren't, and one there at the start shows as changed", async () => {
  const ignore = "scratch/\n*.log\n__pycache__/\n.pytest_cache/\n"
  const repo = makeRepo({ ".gitignore": ignore }, { "scratch/tests/test_old.py": "old\n" })
  const trial = new Trial(P0, repo)
  await trial.step()
  put(repo, {
    "tests/test_contract.py": "def test_x(): pass\n",
    "scratch/tests/test_ignored.py": "def test_y(): pass\n",
    "scratch/tests/test_old.py": "new\n",
    "scratch/notes.py": "not a test file\n",
    "tests/__pycache__/test_contract.cpython-312.pyc": "cache",
    ".pytest_cache/v/cache/lastfailed": "{}",
    "tests/run.log": "a test file by its folder, ignored by its name\n",
  })
  await trial.handover("implement")
  const before = trial.diff(trial.lines("handover-started")[0].callID, "before")
  assert.deepEqual(filesIn(before),
    ["scratch/tests/test_ignored.py", "scratch/tests/test_old.py", "tests/run.log", "tests/test_contract.py"])
  assert.match(before, /^-old\n\+new$/m)
  const [ready] = trial.lines("diffs-ready")
  assert.equal(ready.ignored_test_files, 1)
  assert.equal(ready.base_is_start_commit, false)
})

test("ignored test files in third-party install folders are left out: a venv, site-packages, .tox", async () => {
  const repo = makeRepo({ ".gitignore": ".venv/\nlib/\n.tox/\nnode_modules/\nscratch/\n" })
  const trial = new Trial(P0, repo)
  await trial.step()
  put(repo, {
    ".venv/lib/python3.12/site-packages/pkg/tests/test_pkg.py": "theirs\n",
    "lib/python3.12/site-packages/other/tests/test_other.py": "theirs\n",
    ".tox/py312/tests/test_tox.py": "theirs\n",
    "node_modules/x/test/test_x.py": "theirs\n",
    "scratch/tests/test_mine.py": "the agent's\n",
  })
  await trial.handover("implement")
  const before = trial.diff(trial.lines("handover-started")[0].callID, "before")
  assert.deepEqual(filesIn(before), ["scratch/tests/test_mine.py"])
})

test("a saved diff applied to the repo as the plugin found it gives the repo as the diff saw it", async () => {
  const committed = { ".gitignore": "scratch/\n", "src/gone.py": "x\n", "data.bin": Buffer.from([0, 1, 2, 255]) }
  const atStart = { "scratch/tests/test_old.py": "old\n" }
  const repo = makeRepo(committed, atStart)
  const trial = new Trial(B, repo)
  await trial.step()
  const now = { "src/x.py": "a = 7\n", "src/gone.py": null, "data.bin": Buffer.from([3, 4]), "café.py": "é\n",
    "scratch/tests/test_new.py": "t\n", "scratch/tests/test_old.py": "older\n" }
  put(repo, now)
  const { callID } = await runCall(trial, repo, "write", { filePath: `${repo}/src/x.py`, content: "a = 7\n" })
  const copy = mkdtempSync(path.join(tmpdir(), "protocol-copy-"))
  execFileSync("git", ["clone", "-q", repo, copy])
  put(copy, atStart)
  writeFileSync(path.join(copy, "..", `${path.basename(copy)}.diff`), trial.diff(callID, "before"))
  execFileSync("git", ["apply", path.join(copy, "..", `${path.basename(copy)}.diff`)], { cwd: copy })
  for (const [file, content] of Object.entries(now)) {
    const there = path.join(copy, file)
    if (content === null) assert.ok(!existsSync(there), file)
    else assert.deepEqual(readFileSync(there), Buffer.from(content), file)
  }
})

test("the AI-agent files the backend hid don't show as deleted, and the agent's commits don't hide its change",
  async () => {
    const repo = makeRepo({ "AGENTS.md": "agent instructions\n" })
    const git = (...args) => execFileSync("git", args, { cwd: repo, encoding: "utf8" })
    git("update-index", "--skip-worktree", "AGENTS.md") // as backend/trial_repo.py hides it
    put(repo, { "AGENTS.md": null })
    const trial = new Trial(B, repo)
    await trial.step()
    put(repo, { "src/x.py": "a = 8\n" })
    git("commit", "-q", "-am", "the agent's own commit")
    put(repo, { "src/y.py": "b = 8\n" })
    const objects = git("count-objects")
    const { callID } = await runCall(trial, repo, "write", { filePath: `${repo}/src/y.py`, content: "b = 8\n" })
    assert.deepEqual(filesIn(trial.diff(callID, "after")), ["src/x.py", "src/y.py"])
    assert.equal(git("status", "--porcelain"), "?? src/y.py\n") // the agent's index is as it was
    assert.equal(git("count-objects"), objects) // and so is its object store
  })

test("a failed handover has both diffs, its after.diff taken as OpenCode records its error", async () => {
  const repo = makeRepo()
  const trial = new Trial(P0, repo)
  await trial.step()
  const args = { subagent_type: "implement", prompt: "p" }
  const { callID } = await trial.before("task", args)
  await trial.step("ses_child_1", "implement")
  put(repo, { "src/half.py": "half done\n" }) // the subagent's work, before its model call failed
  const error = "Subagent failed (task_id: ses_child_1): Bad Request: the scripted model failed on purpose"
  const part = { type: "tool", tool: "task", sessionID: ROOT, callID, state: { status: "error", error } }
  await trial.hooks.event({ event: { type: "message.part.updated", properties: { part } } })
  assert.equal(trial.diff(callID, "before"), "")
  assert.deepEqual(filesIn(trial.diff(callID, "after")), ["src/half.py"])
  assert.deepEqual(trial.lines("handover-failed").map((l) => [l.callID, l.role, l.error]),
    [[callID, "implement", error]])
  assert.deepEqual(trial.lines("diffs").map((l) => [l.callID, l.kind, l.role, l.ended, l.kept]),
    [[callID, "handover", "implement", "error", true]])
})

test("without OpenCode's error event, a failed handover's after.diff is taken at its caller's next model call",
  async () => {
    const repo = makeRepo()
    const trial = new Trial(P0, repo)
    await trial.step()
    const { callID } = await trial.before("task", { subagent_type: "test", prompt: "p" })
    put(repo, { "tests/test_half.py": "def test_half(): pass\n" })
    await trial.step(ROOT, "compaction") // not the caller's own model call
    assert.equal(trial.diff(callID, "after"), null)
    await trial.step()
    assert.deepEqual(filesIn(trial.diff(callID, "after")), ["tests/test_half.py"])
    assert.deepEqual(trial.lines("diffs").map((l) => l.ended), ["next-model-call"])
  })

test("explore handovers have no diffs: explore can't change the repo", async () => {
  const repo = makeRepo()
  const trial = new Trial(P0, repo)
  await trial.step()
  await trial.handover("explore")
  assert.equal(trial.lines("diffs").length, 0)
  assert.ok(!existsSync(path.join(path.dirname(trial.log), "diffs")))
})

test("without a git repo, every call runs as before, and the log says once why there are no diffs", async () => {
  const trial = new Trial(P0, mkdtempSync(path.join(tmpdir(), "protocol-no-repo-")))
  await trial.step()
  assert.equal((await trial.handover("implement")).outcome, "ran")
  await trial.step()
  assert.equal(await trial.edit("/testbed/src/x.py"), "ran")
  const [unavailable, ...more] = trial.lines("diffs-unavailable")
  assert.match(unavailable.error, /not a git repository/)
  assert.deepEqual(more, [])
  assert.deepEqual(trial.lines("diff-failed"), [])
})

test("a call whose id can't name a folder runs without diffs, and the log says so", async () => {
  const repo = makeRepo()
  const trial = new Trial(B, repo)
  await trial.step()
  await trial.ready
  await trial.hooks["tool.execute.before"]({ tool: "write", sessionID: ROOT, callID: "../escape" },
    { args: { filePath: `${repo}/src/x.py`, content: "x\n" } })
  assert.deepEqual(trial.lines("diff-failed").map((l) => [l.callID, l.error]),
    [["../escape", "the call's id can't name a folder: no diffs"]])
  assert.ok(!existsSync(path.join(path.dirname(trial.log), "escape")))
})

test("a diff that can't be saved is logged with which one it was, and the call runs all the same", async () => {
  const repo = makeRepo()
  const trial = new Trial(B, repo)
  await trial.step()
  mkdirSync(path.dirname(trial.log), { recursive: true })
  writeFileSync(path.join(path.dirname(trial.log), "diffs"), "a file where the folder should be")
  const { callID, outcome } = await runCall(trial, repo, "write", { filePath: `${repo}/src/x.py`, content: "a = 2\n" },
    { "src/x.py": "a = 2\n" })
  assert.equal(outcome, "ran")
  const failed = trial.lines("diff-failed")
  assert.deepEqual(failed.map((l) => [l.callID, l.which]), [[callID, "before"], [callID, "after"]])
  assert.match(failed[0].error, /EEXIST|ENOTDIR/) // the file where the folder should be
})

test("P4's approval rounds: each returned test handover gets its verdict from the next test or implement handover",
  async () => {
    const trial = new Trial(SEPARATE)
    await trial.step()
    const first = await trial.before("task", { subagent_type: "test", prompt: "write tests" })
    await trial.after(first.callID, { subagent_type: "test" }, "ses_tests")
    await trial.handover("explore") // no verdict
    const failed = await trial.before("task", { subagent_type: "test", prompt: "change them" }) // sent back
    await trial.step() // it failed: nothing came back to judge
    const again = await trial.before("task", { subagent_type: "test", prompt: "change them again" })
    await trial.after(again.callID, { subagent_type: "test" }, "ses_tests_2")
    const code = await trial.before("task", { subagent_type: "implement", prompt: "make them pass" }) // approved
    await trial.after(code.callID, { subagent_type: "implement" }, "ses_code")
    await trial.handover("test") // after the implementation: no approval round
    await trial.handover("implement")
    assert.deepEqual(trial.lines("approval-round").map((l) => [l.round, l.test_call, l.verdict, l.callID]),
      [[1, first.callID, "sent-back", failed.callID], [2, again.callID, "approved", code.callID]])
  })

test("calls of one answer run at once: each diffs line names the watched calls that ran meanwhile", async () => {
  const repo = makeRepo()
  const trial = new Trial(B, repo)
  await trial.step()
  const write = await trial.before("write", { filePath: `${repo}/src/x.py`, content: "a = 10\n" })
  const look = await trial.before("bash", { command: "ls" })
  put(repo, { "src/x.py": "a = 10\n" }) // the write's change, while ls runs too
  for (const { callID } of [write, look]) {
    await trial.hooks["tool.execute.after"]({ tool: "x", sessionID: ROOT, callID, args: {} }, {})
  }
  const later = await runCall(trial, repo, "bash", { command: "ls" })
  assert.deepEqual(trial.lines("diffs").map((l) => [l.callID, l.overlapping]),
    [[write.callID, [look.callID]], [look.callID, [write.callID]], [later.callID, []]])
})

test("in P3, an implement handover is refused until a test file has a new test function, and starts nothing",
  async () => {
    const old = "from os import path\n\n\ndef test_old():\n    assert path\n"
    const repo = makeRepo({ "tests/test_old.py": old })
    const trial = new Trial(testsFirstOptions("p3"), repo)
    await trial.step()
    const refusals = [await trial.before("task", IMPLEMENT)] // nothing changed
    for (const changed of [
      { "src/x.py": "def test_x(): pass\n" }, // no test file
      { "tests/test_old.py": `${old}# a comment: def test_new():\n` },
      { "tests/test_old.py": old.replace("assert path", "assert path.sep") },
      { "tests/test_old.py": old.replace("import path", "import path, sep") },
      { "tests/test_new.py": "# a new test file, with no test function yet\n" },
    ]) {
      put(repo, changed)
      refusals.push(await trial.before("task", IMPLEMENT))
    }
    put(repo, { "tests/test_old.py": `${old}\n\ndef test_new():\n    assert path.sep\n` })
    const met = await trial.before("task", IMPLEMENT)
    for (const { outcome } of refusals) assert.equal(outcome, NO_NEW_TEST)
    assert.equal(met.outcome, "ran")
    assert.deepEqual(trial.lines("handover-started").map((l) => l.callID), [met.callID])
    assert.equal(trial.diff(refusals[0].callID, "before"), null)
    assert.deepEqual(trial.lines("refused").map((l) => [l.rule, l.callID, l.message]),
      refusals.map((c) => ["contract-tests-first", c.callID, c.outcome]))
    assert.ok(RULES.includes("contract-tests-first"))
  })

test("a new test function counts whatever wrote it, in a new file, an existing one or one git ignores, and is logged",
  async () => {
    const old = "import pytest\n\n\nclass TestOld:\n    def test_old(self):\n        pass\n"
    const cases = [
      ["tests/test_old.py", `${old}\n    def test_method(self):\n        pass\n`, ["test_method"]],
      ["tests/test_old.py", `${old}\n\nasync def test_a(x):\n    pass\n\n\ndef  test_b (\n    y,\n):\n    pass\n`,
        ["test_a", "test_b"]],
      ["tests/test_new.py", "def test_x(): pass\n", ["test_x"]],
      ["tests/test_async.py", "async def test_x():\n    pass\n", ["test_x"]],
      ["tests/test_hash.py", "def test_x(x='#'): pass\n\n\ndef test_y(): pass\n", ["test_x", "test_y"]],
      ["tests/test_helper.py", "def make_test(x): pass\n\n\ndef test_x[T](x: T): pass\n", ["test_x"]],
      ["scratch/tests/test_ignored.py", "def test_x(): pass\n", ["test_x"]],
      [":(odd) ü[a]_test.py", "def test_x(): pass\n", ["test_x"]],
      ["tests/test_windows.py", "import os\r\n\r\n\r\ndef test_x():\r\n    pass\r\n", ["test_x"]],
    ]
    for (const [file, text, functions] of cases) {
      const repo = makeRepo({ "tests/test_old.py": old, ".gitignore": "scratch/\n" })
      const trial = new Trial(testsFirstOptions("p3"), repo)
      await trial.step()
      const shell = await runCall(trial, repo, "bash", { command: `cat > ${file}` }, { [file]: text })
      assert.equal(shell.outcome, "ran")
      const { callID, outcome } = await trial.before("task", IMPLEMENT)
      assert.equal(outcome, "ran", file)
      assert.deepEqual(trial.lines("contract-tests-met").map((l) => [l.callID, l.changed_test_files,
        l.new_test_functions]), [[callID, [file], { [file]: functions }]])
    }
  })

test("an old test function whose line was changed in place, but not its name or signature, is no new one",
  async () => {
    for (const [before, after] of [
      ["def test_old(): pass", "def test_old(): pass\n# a comment after a last line without a newline\n"],
      ["import os\r\ndef test_old(): pass\r\n", "import os\ndef test_old(): pass\n"],
      ["def test_old(): pass\n", "class TestOld:\n    def test_old(): pass\n"],
      ["def test_old(): pass\n", "def test_old( ): pass\n"],
      ["def test_old(): pass\n", "def test_old(): assert (lambda: 1)()\n"], // a one-line test's changed assertion
      ["def test_old():\n    pass\n", "def test_old():  # a comment\n    pass\n"],
      ["def test_old(\n    x,\n):\n    pass\n", "def test_old(  # a comment\n    x,\n):\n    pass\n"],
      ["def test_old(x=(1)) -> None: pass\n", "async  def test_old(x=(1)) -> None: assert x\n"],
      // A comment in a signature wrapped for it, or in one that was wrapped already, and one unwrapped
      ["def test_old(a, b):\n    pass\n", "def test_old(\n    a,  # why (a): this\n    b,\n):\n    pass\n"],
      ["def test_old(a,\n             b):\n    pass\n", "def test_old(a,  # why\n             b):\n    pass\n"],
      ["def test_old(\n    a,\n    b,\n) -> None:\n    pass\n", "def test_old(a, b) -> None:\n    pass\n"],
      ["def test_old(x='#'):\n    pass\n", "def test_old(x='#'):  # a comment\n    pass\n"],
      ["def test_old(a,\n             b):\n    pass\n", "def test_old(\n             a,\n             b):\n    pass\n"],
      ["def test_old(a, b): pass\n", "def test_old(\n    a,\n    b,\n): assert a\n"],
    ]) {
      const repo = makeRepo({ "tests/test_old.py": before })
      const trial = new Trial(testsFirstOptions("p3"), repo)
      await trial.step()
      put(repo, { "tests/test_old.py": after })
      assert.equal((await trial.before("task", IMPLEMENT)).outcome, NO_NEW_TEST, after)
    }
  })

test("a test function with a new name or signature is a new one, and so is one more of the same name", async () => {
  for (const [before, after, name] of [
    ["def test_old(): pass\n", "def test_older(): pass\n", "test_older"],
    ["def test_old(): pass\n", "def test_old(tmp_path): pass\n", "test_old"],
    ["def test_old(): pass\n", "def test_old() -> None: pass\n", "test_old"],
    ["class A:\n    def test_x(self): pass\n",
      "class A:\n    def test_x(self): pass\n\n\nclass B:\n    def test_x(self): pass\n", "test_x"],
    ["def test_x(): pass\n", "def test_x(): return\n\n\nclass B:\n    def test_x(): pass\n", "test_x"],
    // Another test of a name that was there: deleted in one place, written in another
    ["class A:\n    def test_x(self):\n        pass\n\n\nclass B:\n    b = 1\n",
      "class A:\n    a = 1\n\n\nclass B:\n    b = 1\n\n    def test_x(self):\n        assert self.b\n", "test_x"],
    ["def test_x(\n    a,\n): pass\n", "def test_x(\n    b,\n    a,\n): pass\n\n\ndef test_y(): pass\n", "test_y"],
    ["def test_x(a,\n           b): pass\n", "def test_x(c, a,\n           b): pass\n", "test_x"],
  ]) {
    const repo = makeRepo({ "tests/test_old.py": before })
    const trial = new Trial(testsFirstOptions("p3"), repo)
    await trial.step()
    put(repo, { "tests/test_old.py": after })
    assert.equal((await trial.before("task", IMPLEMENT)).outcome, "ran", after)
    assert.deepEqual(trial.lines("contract-tests-met").map((l) => l.new_test_functions),
      [{ "tests/test_old.py": [name] }])
  }
})

test("what only looks like a new test function is none", async () => {
  const old = "def helper():\n    pass\n\ndef test_old():\n    pass\n"
  for (const text of [
    old.replace("\ndef test_old", "\n\ndef test_old"), // an added blank line before it
    old.replace("def helper", "def make_test"),
    `${old}\n\nclass TestNew:\n    attribute = 1\n`,
    `${old}\n\ndefault = test_old()\n`,
    `${old}\n\ndef contest(x):\n    pass\n`,
  ]) {
    const repo = makeRepo({ "tests/test_old.py": old })
    const trial = new Trial(testsFirstOptions("p3"), repo)
    await trial.step()
    put(repo, { "tests/test_old.py": text })
    assert.equal((await trial.before("task", IMPLEMENT)).outcome, NO_NEW_TEST, text)
  }
})

test("the repo's attributes and git's settings can't hide a new test function", async () => {
  const old = "def test_old(): pass\n"
  const repo = makeRepo({ "tests/test_a.py": old, "tests/test_b.py": old,
    ".gitattributes": "tests/test_a.py -diff\ntests/test_b.py diff=own\n" })
  const git = (...args) => execFileSync("git", args, { cwd: repo })
  git("config", "color.diff", "always")
  git("config", "diff.external", "true")
  git("config", "diff.own.textconv", "true")
  git("config", "diff.context", "20")
  const trial = new Trial(testsFirstOptions("p3"), repo)
  await trial.step()
  const text = `${old}\n\ndef test_new(): pass\n`
  put(repo, { "tests/test_a.py": text, "tests/test_b.py": text })
  assert.equal((await trial.before("task", IMPLEMENT)).outcome, "ran")
  assert.deepEqual(trial.lines("contract-tests-met").map((l) => l.new_test_functions),
    [{ "tests/test_a.py": ["test_new"], "tests/test_b.py": ["test_new"] }])
})

test("once the contract tests were there for one implement handover, nothing more is refused", async () => {
  const repo = makeRepo()
  const trial = new Trial(testsFirstOptions("p3"), repo)
  await trial.step()
  put(repo, { "tests/test_contract.py": "def test_x(): pass\n" })
  const { callID } = await trial.before("task", IMPLEMENT) // it fails: no return
  await trial.step()
  put(repo, { "tests/test_contract.py": null })
  assert.equal((await trial.handover("implement")).outcome, "ran")
  assert.deepEqual(trial.lines("contract-tests-met").map((l) => [l.callID, l.new_test_functions]),
    [[callID, { "tests/test_contract.py": ["test_x"] }]])
})

test("in P4, an implement handover is refused also as long as no test handover has returned", async () => {
  const repo = makeRepo({ "tests/test_old.py": "def test_old(): pass\n" })
  const trial = new Trial(testsFirstOptions("p4"), repo)
  await trial.step()
  const outcomes = []
  const implement = async () => outcomes.push((await trial.before("task", IMPLEMENT)).outcome)
  await implement()
  put(repo, { "tests/test_old.py": "def test_old(): assert True\n" }) // a changed assertion: no new test function
  await implement()
  put(repo, { "tests/test_shell.py": "def test_shell(): pass\n" }) // written through the shell
  await implement()
  await trial.before("task", { subagent_type: "test", prompt: "write tests" }) // it fails: no return
  await trial.step()
  await implement()
  put(repo, { "tests/test_shell.py": null })
  await trial.handover("test") // returns, having written no test function
  await implement()
  put(repo, { "tests/test_old.py": "def test_old(): assert True\n\n\ndef test_new(): pass\n" })
  await implement()
  assert.deepEqual(outcomes, [NEITHER, NEITHER, NO_TEST_RETURN, NO_TEST_RETURN, NO_NEW_TEST, "ran"])
  const shell = { "tests/test_shell.py": ["test_shell"] }
  const both = ["tests/test_old.py", "tests/test_shell.py"]
  assert.deepEqual(trial.lines("refused").map((l) => [l.rule, l.changed_test_files, l.new_test_functions,
    l.not_returned]), [
    ["contract-tests-first", [], {}, ["test"]],
    ["contract-tests-first", ["tests/test_old.py"], {}, ["test"]],
    ["contract-tests-first", both, shell, ["test"]],
    ["contract-tests-first", both, shell, ["test"]],
    ["contract-tests-first", ["tests/test_old.py"], {}, []],
  ])
  assert.deepEqual(trial.lines("contract-tests-met").map((l) => [l.changed_test_files, l.new_test_functions]),
    [[["tests/test_old.py"], { "tests/test_old.py": ["test_new"] }]])
})

test("of two task calls in one answer, one runs while a contract check waits for git, the other is refused",
  async () => {
    const repo = makeRepo()
    const trial = new Trial(testsFirstOptions("p3"), repo)
    await trial.step()
    put(repo, { "tests/test_contract.py": "def test_x(): pass\n" })
    const [first, second] = await Promise.all([trial.before("task", IMPLEMENT), trial.before("task", IMPLEMENT)])
    assert.deepEqual([first.outcome, second.outcome].map((o) => (o === "ran" ? o : o.match(/another handover/)?.[0])),
      ["ran", "another handover"])
    assert.equal(trial.lines("handover-started").length, 1)
  })

test("an implement call refused for its contract tests holds up no other task call of the same answer", async () => {
  const repo = makeRepo()
  const trial = new Trial(testsFirstOptions("p3"), repo)
  await trial.step()
  const explore = { subagent_type: "explore", prompt: "p" }
  const [code, look] = await Promise.all([trial.before("task", IMPLEMENT), trial.before("task", explore)])
  assert.equal(code.outcome, NO_NEW_TEST)
  assert.equal(look.outcome, "ran")
  assert.deepEqual(trial.lines("refused").map((l) => l.rule), ["contract-tests-first"])
})

test("when git can't list the test files, the implement handover is refused, with git's error", async () => {
  const noRepo = new Trial(testsFirstOptions("p3"), mkdtempSync(path.join(tmpdir(), "protocol-no-repo-")))
  await noRepo.step()
  const repo = makeRepo()
  const gitGone = new Trial(testsFirstOptions("p4"), repo)
  await gitGone.step()
  await gitGone.handover("test")
  put(repo, { "tests/test_contract.py": "def test_x(): pass\n" })
  const git = path.join(repo, ".git")
  execFileSync("mv", [git, `${git}-away`]) // git fails for a while
  const gone = await gitGone.before("task", IMPLEMENT)
  execFileSync("mv", [`${git}-away`, git])
  const back = await gitGone.before("task", IMPLEMENT)
  assert.equal((await noRepo.before("task", IMPLEMENT)).outcome,
    "Refused by the protocol: the plugin couldn't list the test files in the repository (diffs are unavailable), so " +
      "no implement subagent can start. This call started no subagent.")
  assert.match(gone.outcome, /^Refused by the protocol: the plugin couldn't list the test files in .* \(git add ended/)
  assert.match(gone.outcome, /\), so no implement subagent can start\. This call started no subagent\.$/)
  assert.equal(back.outcome, "ran")
  assert.deepEqual(gitGone.lines("refused").map((l) => [l.rule, l.changed_test_files, l.new_test_functions]),
    [["contract-tests-first", null, null]])
  assert.match(gitGone.lines("refused")[0].error, /not a git repository/)
  assert.deepEqual(gitGone.lines("contract-tests-met").map((l) => l.changed_test_files), [["tests/test_contract.py"]])
})

test("a deleted test file, a cache and a third-party install's tests don't count", async () => {
  const tests = "def test_x(): pass\n"
  const repo = makeRepo({ "tests/test_old.py": tests, ".gitignore": "__pycache__/\n.venv/\n" })
  const trial = new Trial(testsFirstOptions("p3"), repo)
  await trial.step()
  put(repo, {
    "tests/test_old.py": null,
    "tests/__pycache__/test_old.py": tests,
    ".venv/lib/python3.12/site-packages/pkg/tests/test_pkg.py": tests,
    "lib/python3.12/site-packages/other/tests/test_other.py": tests, // not ignored
  })
  assert.equal((await trial.before("task", IMPLEMENT)).outcome, NO_NEW_TEST)
  assert.deepEqual(trial.lines("refused").map((l) => l.changed_test_files), [[]])
})

test("the matcher is OpenCode's: * crosses folders, the whole path must match", () => {
  assert.ok(wildcard("lib/a/tests/b.py", "*/tests/*"))
  assert.ok(!wildcard("tests_old/x.py", "tests/*"))
  assert.ok(wildcard("../tmp/test_x.py", "*/test_*.py"))
  assert.ok(wildcard("ls -la", "ls *") && wildcard("ls", "ls *"))
  assert.ok(!wildcard("a.py", "a?py.x"))
})

// A brief as P2-P4's template asks for it (prompts/p2.md)
const BRIEF = "## Goal\nFix it.\n\n## Relevant files\nsrc/x.py\n\n## Constraints\nNone.\n\n## Done when\nIt runs.\n"

async function brief(trial, prompt, role = "explore") {
  return trial.before("task", { description: "a task", prompt, subagent_type: role })
}

test("a brief with the four headings, each with text under it, starts its handover", async () => {
  const trial = new Trial(P2)
  await trial.step()
  assert.equal((await brief(trial, BRIEF)).outcome, "ran")
})

test("a brief that misses a heading or leaves one empty is rejected, and starts no subagent", async () => {
  const trial = new Trial(P2)
  await trial.step()
  const missing = await brief(trial, BRIEF.replace("## Constraints\nNone.\n\n", ""))
  const empty = await brief(trial, BRIEF.replace("It runs.", "  "))
  const both = await brief(trial, "## Goal\n\n## Relevant files\nsrc/x.py\n")
  const none = await brief(trial, "Fix it.")
  assert.ok([missing, empty, both, none].every((c) => refused(c.outcome)))
  assert.match(missing.outcome, /the brief misses the heading "## Constraints"\. /)
  assert.match(empty.outcome, /the brief has no text under "## Done when"\. /)
  assert.match(both.outcome,
    /the brief misses the headings "## Constraints" and "## Done when", and has no text under "## Goal"\. /)
  assert.match(none.outcome, /This call started no subagent\.$/)
  assert.deepEqual(trial.lines("handover-started"), [])
  assert.deepEqual(trial.lines("refused").map((l) => [l.rule, l.callID, l.missing, l.empty]), [
    ["brief-template", missing.callID, ["Constraints"], []],
    ["brief-template", empty.callID, [], ["Done when"]],
    ["brief-template", both.callID, ["Constraints", "Done when"], ["Goal"]],
    ["brief-template", none.callID, P2.brief_sections, []],
  ])
  assert.ok(RULES.includes("brief-template"))
})

test("the brief check is about form: how a heading is written doesn't matter, where its text is does", async () => {
  const trial = new Trial(P2)
  const rest = "\n## Relevant files\nx\n## Constraints\nx\n## Done when\nx\n"
  const cases = [
    ["# GOAL:\n- fix it\n\n### Relevant Files\nx\n### **Constraints**\nx\n### Done when ###\r\nx", "ran"],
    ["Some words first.\n\n## Goal\n\n### Background\nIt fails.\n" + rest, "ran"], // text under a lower heading
    ["## Goal\nx\n## Relevant files\n### src/a.py\n## Constraints\nx\n## Done when\nx", "ran"], // lower headings alone
    ["## Goal\n```\n# a comment\npytest\n```\n" + rest, "ran"],
    ["## Goal\n\n## Goal\nFix it.\n" + rest, "ran"], // twice: one of them has text
    ["## Goal\nFix it.\n## Goal\n\n" + rest, "ran"],
    ["## Goal\n\n" + rest, '"## Goal"'],
    ["## Goal\n\n## Background\nIt fails.\n" + rest, '"## Goal"'], // the text is another section's
    ["## Goal: fix it\n" + rest, 'misses the heading "## Goal"'],
    ["Goal\nFix it.\n" + rest, 'misses the heading "## Goal"'],
    ["## Goals\nFix it.\n" + rest, 'misses the heading "## Goal"'],
    [undefined, "misses the headings"],
  ]
  for (const [text, expected] of cases) {
    await trial.step() // a handover that ran without returning has ended
    const { outcome } = await brief(trial, text)
    if (expected === "ran") assert.equal(outcome, "ran", text)
    else assert.ok(refused(outcome) && outcome.includes(expected), `${text}: ${outcome}`)
  }
})

test("a resumed handover's brief is checked too, and without the option (P0, P1) no brief is", async () => {
  const p2 = new Trial(P2)
  await p2.step()
  const { callID, outcome } = await brief(p2, BRIEF)
  assert.equal(outcome, "ran")
  await p2.step()
  const args = { subagent_type: "explore", prompt: "And the tests?", task_id: "ses_child_1" }
  const resumed = await p2.before("task", args)
  assert.deepEqual(p2.lines("refused").map((l) => [l.rule, l.callID]), [["brief-template", resumed.callID]])
  assert.ok(callID)
  const p0 = new Trial(P0)
  await p0.step()
  assert.equal((await brief(p0, "Fix it.")).outcome, "ran")
})

const DONE_RETURN = { status: "done", summary: "Fixed it.", files_changed: ["src/x.py"],
  commands: [{ command: "pytest", result: "3 passed" }], open_problems: [] }
const FOUND_RETURN = { status: "done", findings: "It's in x.py.", relevant_files: ["src/x.py"], open_problems: [] }
// P4's returns alone, for the tests with a test handover: the test role's schema too, and no contract tests first to
// hold up implement.
const P4_RETURNS = optionsOf("p4", "result_file", "return_schemas")

// A handover whose subagent writes `file` to the result file (if given) with its write tool, or through its shell
// (shell: the path the prompt names, which no hook sees), and ends with `text`: its call id, and what the frontier
// agent gets.
async function work(trial, role, { file, text = "done", shell = false } = {}) {
  const args = { description: "a task", prompt: BRIEF, subagent_type: role }
  const { callID, outcome } = await trial.before("task", args)
  assert.equal(outcome, "ran")
  const child = `ses_child_${++trial.children}`
  await trial.started(callID, child)
  await trial.step(child, role)
  if (file !== undefined && shell) writeFileSync(trial.resultFile, asText(file))
  else if (file !== undefined) assert.equal((await trial.writeResult(child, file)).outcome, "ran")
  return { callID, child, output: await trial.after(callID, args, child, ROOT, text) }
}

// The handover's own result file (ticket 34): /handover/<call id>-result.json, here in the trial's temp folder.
const ownFile = (trial, callID) => path.join(path.dirname(trial.resultFile), `${callID}-result.json`)

const saved = (trial, callID, name) => {
  const file = path.join(path.dirname(trial.log), "returns", callID, name)
  return existsSync(file) ? readFileSync(file, "utf8") : null
}

test("in P2, the frontier agent gets the result file's JSON in OpenCode's envelope, and a copy is saved", async () => {
  const trial = new Trial(P2)
  await trial.step()
  const written = JSON.stringify(DONE_RETURN, null, 2)
  const code = await work(trial, "implement", { file: written + "\n", text: "I wrote the file." })
  const look = await work(trial, "explore", { file: FOUND_RETURN, text: "" }) // an empty last text is no problem
  assert.equal(code.output, envelope(code.child, written))
  assert.equal(look.output, envelope(look.child, JSON.stringify(FOUND_RETURN)))
  assert.equal(saved(trial, code.callID, "result.json"), written + "\n")
  assert.deepEqual(JSON.parse(saved(trial, look.callID, "result.json")), FOUND_RETURN)
})

test("an invalid result file gets a re-prompt with the checker's error; the corrected one is the return", async () => {
  const trial = new Trial(P2)
  await trial.step()
  trial.answers = [{ file: DONE_RETURN, text: "Corrected." }]
  const bad = { ...DONE_RETURN, status: "success", notes: "none", summary: undefined }
  const { callID, child, output } = await work(trial, "implement", { file: bad })
  assert.equal(output, envelope(child, JSON.stringify(DONE_RETURN)))
  const [reprompt, ...more] = trial.reprompts
  assert.deepEqual(more, [])
  assert.deepEqual([reprompt.session, reprompt.agent, reprompt.model],
    [child, "implement", { providerID: "qwen", modelID: "Qwen/Qwen3.6" }])
  assert.match(reprompt.text, /must have required property 'summary'/)
  assert.match(reprompt.text, /"notes"/) // Ajv's own message doesn't name the extra field
  assert.match(reprompt.text, /status must be equal to one of the allowed values: done, partial, failed/)
  assert.deepEqual(reprompt.outcomes, ["ran"])
  assert.deepEqual(JSON.parse(saved(trial, callID, "result.json")), DONE_RETURN)
  assert.equal(saved(trial, callID, "unusable-0.json"), JSON.stringify(bad))
})

test("after three re-prompts an unusable return is a report failure: the fixed message and the last text", async () => {
  const trial = new Trial(P2)
  await trial.step()
  trial.answers = [{ text: "One." }, { file: "{", text: "Two." }, { file: { status: "done" }, text: "Three." },
    { file: DONE_RETURN, text: "A fourth isn't asked for." }]
  const { callID, child, output } = await work(trial, "implement", { text: "I changed x.py." })
  assert.equal(REPORT_FAILURE, "The subagent did not return a valid report.")
  assert.equal(output, envelope(child, `${REPORT_FAILURE}\n\nIts last text:\n\nThree.`))
  assert.equal(trial.reprompts.length, 3)
  const [missing, stillMissing, notJson] = trial.reprompts.map((r) => r.text)
  assert.match(missing, /there is no file at \S+result\.json/)
  assert.equal(stillMissing, missing)
  const where = "The file is outside the repository: its path starts with " +
    `${path.dirname(trial.resultFile)}, not with /testbed.`
  for (const text of [missing, notJson]) assert.ok(text.includes(where), text)
  assert.match(notJson, /isn't valid JSON/)
  assert.equal(saved(trial, callID, "result.json"), null)
  assert.deepEqual(["unusable-0.json", "unusable-1.json", "unusable-2.json", "unusable-3.json"]
    .map((name) => saved(trial, callID, name)), [null, null, "{", '{"status":"done"}'])
})

test("a return the subagent wrote in its last re-prompt is a return, not a report failure", async () => {
  const trial = new Trial(P2)
  await trial.step()
  trial.answers = [{}, {}, { file: FOUND_RETURN }]
  const { child, output } = await work(trial, "explore")
  assert.equal(output, envelope(child, JSON.stringify(FOUND_RETURN)))
})

test("the last handover's result file, left by anyone, is never the next one's return", async () => {
  const trial = new Trial(P2)
  await trial.step()
  await work(trial, "explore", { file: FOUND_RETURN })
  trial.answers = [{ file: { ...FOUND_RETURN, findings: "It's in y.py." } }]
  const { output } = await work(trial, "explore") // writes nothing at first
  assert.match(output, /It's in y\.py/)
  assert.match(trial.reprompts[0].text, /there is no file/)
  rmSync(trial.resultFile, { force: true })
  mkdirSync(trial.resultFile) // a folder at the path the prompt names
  trial.answers = [{ file: FOUND_RETURN }]
  assert.match((await work(trial, "explore", { file: FOUND_RETURN })).output, /It's in x\.py/)
})

test("explore handovers running at once each write the result file the prompt names and get their own return",
  async () => {
    const trial = new Trial(P2)
    await trial.step()
    const args = { description: "a task", prompt: BRIEF, subagent_type: "explore" }
    const [a, b] = [await trial.before("task", args), await trial.before("task", args)]
    await trial.started(a.callID, "ses_a")
    await trial.started(b.callID, "ses_b")
    await trial.step("ses_a", "explore")
    await trial.step("ses_b", "explore")
    const first = { ...FOUND_RETURN, findings: "It's in a.py." }
    const second = { ...FOUND_RETURN, findings: "It's in b.py." }
    const wrote = [await trial.writeResult("ses_a", first), await trial.writeResult("ses_b", second)]
    assert.deepEqual(wrote.map((w) => [w.outcome, w.args.filePath]),
      [["ran", ownFile(trial, a.callID)], ["ran", ownFile(trial, b.callID)]])
    const back = [await trial.after(b.callID, args, "ses_b"), await trial.after(a.callID, args, "ses_a")]
    assert.deepEqual(back, [envelope("ses_b", JSON.stringify(second)), envelope("ses_a", JSON.stringify(first))])
    assert.deepEqual(trial.reprompts, [])
    assert.deepEqual([a, b].map((c) => JSON.parse(saved(trial, c.callID, "result.json"))), [first, second])
    assert.ok(!existsSync(trial.resultFile)) // the path the prompt names was never written
    assert.deepEqual(trial.lines("result-file-call").map((l) => [l.session, l.tool, l.handover, l.file]),
      [["ses_a", "write", a.callID, ownFile(trial, a.callID)], ["ses_b", "write", b.callID, ownFile(trial, b.callID)]])
    assert.deepEqual(trial.lines("subagent-session").map((l) => [l.callID, l.child_session, l.via]),
      [[a.callID, "ses_a", "event"], [b.callID, "ses_b", "event"]])
  })

test("a subagent's reads, writes and edits of the result file reach its own, however it spells the path; nothing else",
  async () => {
    const repo = makeRepo()
    const trial = new Trial(P2, repo)
    await trial.step()
    const { callID } = await trial.before("task", { description: "a task", prompt: BRIEF, subagent_type: "implement" })
    await trial.started(callID, "ses_child_1")
    const plain = trial.resultFile
    const spelled = [
      ["read", { filePath: plain }], ["edit", { filePath: plain, oldString: "a", newString: "b" }],
      ["write", { filePath: path.relative(repo, plain), content: "{}" }],
      ["write", { filePath: path.join(path.dirname(plain), ".", "..", "handover", "result.json"), content: "{}" }],
    ]
    for (const [tool, args] of spelled)
      assert.equal((await trial.before(tool, args, "ses_child_1")).args.filePath, ownFile(trial, callID), tool)
    const other = path.join(path.dirname(plain), "notes.json")
    const kept = [["write", { filePath: other, content: "x" }, "ses_child_1"], ["bash", { command: `cat ${plain}` },
      "ses_child_1"], ["read", { filePath: plain }, ROOT]] // another file, the shell, the frontier agent's own call
    for (const [tool, args, session] of kept)
      assert.deepEqual((await trial.before(tool, { ...args }, session)).args, args, tool)
    assert.equal(trial.lines("result-file-call").length, spelled.length)
    const p0 = new Trial(P0) // no result file: nothing is renamed
    await p0.step()
    const started = await p0.before("task", { subagent_type: "explore", prompt: "p" })
    await p0.started(started.callID, "ses_child_1")
    assert.equal((await p0.before("read", { filePath: plain }, "ses_child_1")).args.filePath, plain)
  })

// A tool call as OpenCode holds it in a session's messages (session/message-v2.ts): what its model call is shown of it.
const toolPart = (session, callID, tool, input, state) =>
  ({ type: "tool", tool, sessionID: session, callID, state: { input: structuredClone(input), ...state } })

// An explore handover whose subagent writes its result file and reads it back, both renamed to its own file, and the
// messages of the model call that follows, as OpenCode passes them to the plugin (its messages transform hook):
// the subagent's calls, and calls of the frontier agent's and of another session that name its own file.
async function shownAfterARenamedCall() {
  const trial = new Trial(P2)
  await trial.step()
  const { callID } = await trial.before("task", { description: "a task", prompt: BRIEF, subagent_type: "explore" })
  await trial.started(callID, "ses_child_1")
  await trial.step("ses_child_1", "explore")
  const own = ownFile(trial, callID)
  const wrote = await trial.writeResult("ses_child_1", FOUND_RETURN)
  const read = await trial.before("read", { filePath: trial.resultFile }, "ses_child_1")
  const notFound = { status: "error", error: `File not found: ${own}` }
  const subagent = { info: { id: "msg_s", sessionID: "ses_child_1", role: "assistant" }, parts: [
    toolPart("ses_child_1", wrote.callID, "write", wrote.args, { status: "completed", output: "Wrote file." }),
    toolPart("ses_child_1", read.callID, "read", read.args,
      { status: "completed", output: `<path>${own}</path>\n<content>{}</content>`, title: own }),
    toolPart("ses_child_1", "call_x", "read", { filePath: own }, notFound),
  ] }
  const frontier = { info: { id: "msg_f", sessionID: ROOT, role: "assistant" },
    parts: [toolPart(ROOT, "call_y", "read", { filePath: own }, { status: "completed", output: own })] }
  const other = { info: { id: "msg_o", sessionID: "ses_other", role: "assistant" },
    parts: [toolPart("ses_other", "call_z", "read", { filePath: own }, { status: "completed", output: own })] }
  const before = structuredClone({ frontier, other })
  await trial.hooks["experimental.chat.messages.transform"]({}, { messages: [subagent, frontier, other] })
  return { trial, subagent, frontier, other, before }
}

test("a subagent's model calls show the result file at the path its prompt names, though its calls reach its own",
  async () => {
    // Shown the handover's own file in its own calls, pilot subagents took it for a mistake and wrote the file again
    // and again, one 309 times (ticket 24).
    const { trial, subagent } = await shownAfterARenamedCall()
    assert.deepEqual(subagent.parts.map((p) => [p.state.input.filePath, p.state.output ?? p.state.error]), [
      [trial.resultFile, "Wrote file."],
      [trial.resultFile, `<path>${trial.resultFile}</path>\n<content>{}</content>`],
      [trial.resultFile, `File not found: ${trial.resultFile}`],
    ])
  })

// That what OpenCode stores keeps the file reached is OpenCode's doing: it hands the hook a copy for each model call
// (session/prompt.ts, compaction.ts). The cluster's plugin check holds opencode.db to it (result-file-shown).
test("the frontier agent's calls and another session's stay as they are when a subagent is shown its path",
  async () => {
    const { frontier, other, before } = await shownAfterARenamedCall()
    assert.deepEqual({ frontier, other }, before)
  })

test("implement's return written through its shell, to the path the prompt names, is its return; no other role's is",
  async () => {
    const trial = new Trial(P4_RETURNS)
    await trial.step()
    const code = await work(trial, "implement", { file: DONE_RETURN, shell: true })
    assert.equal(code.output, envelope(code.child, JSON.stringify(DONE_RETURN)))
    assert.deepEqual(trial.reprompts, [])
    assert.equal(saved(trial, code.callID, "result.json"), asText(DONE_RETURN))
    // The file stays at that path: explore and test never read it there, they are re-prompted to write their own.
    for (const [role, file] of [["explore", FOUND_RETURN], ["test", DONE_RETURN]]) {
      trial.answers = [{ file }]
      const { output, child } = await work(trial, role, { file, shell: true })
      assert.equal(trial.reprompts.at(-1).text.split("\n")[0],
        `Your return can't be used: there is no file at ${trial.resultFile}.`) // the path its prompt names
      assert.equal(output, envelope(child, JSON.stringify(file)))
    }
    assert.equal(trial.reprompts.length, 2)
  })

test("of a file at the path the prompt names, an implement handover's own file wins; an old one there goes first",
  async () => {
    const trial = new Trial(P2)
    await trial.step()
    mkdirSync(path.dirname(trial.resultFile), { recursive: true })
    writeFileSync(trial.resultFile, asText({ ...DONE_RETURN, summary: "Left over." }))
    trial.answers = [{ file: { ...DONE_RETURN, summary: "Its own." } }]
    const late = await work(trial, "implement") // writes nothing at first
    assert.match(trial.reprompts[0].text, /there is no file/)
    assert.match(late.output, /Its own\./)
    const args = { description: "a task", prompt: BRIEF, subagent_type: "implement" }
    const { callID } = await trial.before("task", args)
    await trial.started(callID, "ses_both")
    await trial.step("ses_both", "implement")
    await trial.writeResult("ses_both", { ...DONE_RETURN, summary: "Through its write tool." })
    writeFileSync(trial.resultFile, asText({ ...DONE_RETURN, summary: "Through its shell." }))
    assert.match(await trial.after(callID, args, "ses_both"), /Through its write tool\./)
  })

test("a subagent's session the plugin hears of only at its return writes its own file in the re-prompts", async () => {
  const trial = new Trial(P2)
  await trial.step()
  const args = { description: "a task", prompt: BRIEF, subagent_type: "explore" }
  const { callID } = await trial.before("task", args) // OpenCode's event never came
  trial.answers = [{ file: FOUND_RETURN }]
  assert.equal(await trial.after(callID, args, "ses_child_1"), envelope("ses_child_1", JSON.stringify(FOUND_RETURN)))
  assert.deepEqual(trial.lines("subagent-session").map((l) => [l.callID, l.child_session, l.via]),
    [[callID, "ses_child_1", "return"]])
  assert.equal(trial.lines("result-file-call")[0]?.file, ownFile(trial, callID))
})

test("a task_id that names no session the plugin knows is no resume: OpenCode's new session is the handover's",
  async () => {
    // OpenCode starts a new session for a task_id it can't find (tool/task.ts).
    const trial = new Trial(P2)
    await trial.step()
    const args = { description: "a task", prompt: BRIEF, subagent_type: "explore", task_id: "ses_made_up" }
    const [a, b] = [await trial.before("task", args), await trial.before("task", args)]
    assert.deepEqual([a.outcome, b.outcome], ["ran", "ran"]) // no session is running twice
    await trial.started(a.callID, "ses_new_a")
    await trial.step("ses_new_a", "explore")
    assert.equal((await trial.writeResult("ses_new_a", FOUND_RETURN)).args.filePath, ownFile(trial, a.callID))
    assert.deepEqual(trial.lines("subagent-session").map((l) => [l.callID, l.child_session, l.via]),
      [[a.callID, "ses_new_a", "event"]])
  })

test("implement's file written through its shell is the one its reads and edits reach, in a re-prompt too",
  async () => {
    const trial = new Trial(P2)
    await trial.step()
    const args = { description: "a task", prompt: BRIEF, subagent_type: "implement" }
    const { callID } = await trial.before("task", args)
    await trial.started(callID, "ses_shell")
    await trial.step("ses_shell", "implement")
    writeFileSync(trial.resultFile, asText({ ...DONE_RETURN, status: "finished" })) // through its shell: invalid
    const read = await trial.before("read", { filePath: trial.resultFile }, "ses_shell")
    assert.equal(read.args.filePath, trial.resultFile) // its own file isn't there: the shell's is its return
    trial.answers = [{ text: "Fixed.", calls: [["read", { filePath: trial.resultFile }],
      ["edit", { filePath: trial.resultFile, oldString: "finished", newString: "done" }]] }]
    const prompted = trial.prompted.bind(trial)
    trial.prompted = async (request) => {
      const answered = await prompted(request)
      const file = readFileSync(trial.resultFile, "utf8") // the edit the subagent made, as the tool would
      writeFileSync(trial.resultFile, file.replace("finished", "done"))
      return answered
    }
    const output = await trial.after(callID, args, "ses_shell")
    assert.ok(trial.reprompts[0].text.includes(`${trial.resultFile} doesn't match the schema`))
    assert.deepEqual(trial.reprompts[0].outcomes, ["ran", "ran"])
    assert.equal(output, envelope("ses_shell", JSON.stringify(DONE_RETURN)))
    assert.deepEqual(trial.lines("result-file-call").map((l) => [l.tool, l.file]),
      [["read", trial.resultFile], ["read", trial.resultFile], ["edit", trial.resultFile]])
  })

test("a resumed session is its handover's from the start; the plugin logs each handover's session once", async () => {
  const trial = new Trial(P2)
  await trial.step()
  const first = await work(trial, "explore", { file: FOUND_RETURN })
  const args = { description: "a task", prompt: BRIEF, subagent_type: "explore", task_id: first.child }
  const { callID } = await trial.before("task", args)
  const { args: written } = await trial.writeResult(first.child, FOUND_RETURN) // before the event
  await trial.started(callID, first.child)
  await trial.started(callID, first.child) // OpenCode names it again when a task goes to the background
  assert.equal(written.filePath, ownFile(trial, callID))
  await trial.after(callID, args, first.child)
  assert.deepEqual(trial.lines("subagent-session").map((l) => [l.callID, l.via]),
    [[first.callID, "event"], [callID, "task_id"]])
})

test("a result file that isn't a plain file is unusable, and goes, so the re-prompt can write one", async () => {
  for (const make of [(file) => mkdirSync(file), (file, repo) => symlinkSync(path.join(repo, "src/x.py"), file)]) {
    const repo = makeRepo()
    const trial = new Trial(P2, repo)
    await trial.step()
    const args = { description: "a task", prompt: BRIEF, subagent_type: "implement" }
    const { callID } = await trial.before("task", args)
    make(trial.resultFile, repo)
    trial.answers = [{ file: DONE_RETURN }]
    const output = await trial.after(callID, args, "ses_child_1")
    assert.match(trial.reprompts[0].text, /isn't a plain file/)
    assert.equal(output, envelope("ses_child_1", JSON.stringify(DONE_RETURN)))
    assert.equal(readFileSync(path.join(repo, "src/x.py"), "utf8"), "a = 1\n")
  }
})

test("a result file that starts with a byte order mark is read without it", async () => {
  const trial = new Trial(P2)
  await trial.step()
  const { child, output } = await work(trial, "explore", { file: "\ufeff" + JSON.stringify(FOUND_RETURN) })
  assert.equal(output, envelope(child, JSON.stringify(FOUND_RETURN)))
})

test("the hand-written returns pass or fail the check as each case says", async () => {
  const { cases } = JSON.parse(readFileSync(path.join(BUNDLE, "tests", "returns.json"), "utf8"))
  assert.equal(cases.length, 15)
  const roles = { "explore-return.schema.json": ["explore"], "return.schema.json": ["implement", "test"] }
  const trial = new Trial(P4_RETURNS)
  for (const c of cases) {
    for (const role of roles[c.schema]) {
      await trial.step()
      const { output } = await work(trial, role, { file: c.return })
      assert.equal(!output.includes(REPORT_FAILURE), c.valid, `${role}: ${c.why}`)
    }
  }
})

test("during a re-prompt the subagent writes the result file and nothing else, reads, and has no shell", async () => {
  const repo = makeRepo()
  const trial = new Trial(P2, repo)
  await trial.step()
  const file = path.join(repo, "src/x.py")
  trial.answers = [{ text: "Done.", calls: [
    ["write", { filePath: file, content: "a = 2\n" }], ["edit", { filePath: file, oldString: "1", newString: "2" }],
    ["write", { filePath: "/tmp/notes.txt", content: "x" }], ["write", {}], ["apply_patch", { patchText: "x" }],
    ["bash", { command: `echo a > ${file}` }], ["task", IMPLEMENT], ["todowrite", {}],
    ["read", { filePath: file }], ["glob", { pattern: "*" }], ["grep", { pattern: "a" }], ["invalid", { tool: "x" }],
    ["edit", { filePath: trial.resultFile, oldString: "{", newString: "{" }],
    ["write", { filePath: path.relative(repo, trial.resultFile), content: "{}" }],
  ], file: DONE_RETURN }]
  const { callID, child, output } = await work(trial, "implement", { file: "{" })
  const { outcomes } = trial.reprompts[0]
  assert.ok(outcomes.slice(0, 8).every(refused), JSON.stringify(outcomes))
  assert.deepEqual(outcomes.slice(8), ["ran", "ran", "ran", "ran", "ran", "ran", "ran"])
  assert.match(outcomes[0], /you can only write your return now, to \S+result\.json, .* This call changed nothing\.$/)
  assert.deepEqual(trial.lines("refused").map((l) => [l.rule, l.session]),
    Array(8).fill(["re-prompt-result-file-only", child]))
  assert.ok(RULES.includes("re-prompt-result-file-only"))
  assert.equal(output, envelope(child, JSON.stringify(DONE_RETURN)))
  assert.equal(trial.diff(callID, "after"), "")
  assert.equal(await trial.edit(file, "write", child), "ran") // the re-prompt is over: a resumed session works again
})

test("in P0 and P1 an empty return gets a re-prompt with every tool off, and its answer is the return", async () => {
  const trial = new Trial(P0)
  await trial.step()
  for (const toolID of ["invalid", "bash", "read", "write", "task"]) {
    await trial.hooks["tool.definition"]({ toolID }, {})
  }
  trial.answers = [{ text: "It's in x.py.", calls: [["read", { filePath: "x" }], ["write", { filePath: "x" }]] }]
  const { child, output } = await work(trial, "explore", { text: " \n" })
  const [reprompt, ...more] = trial.reprompts
  assert.deepEqual(more, [])
  assert.equal(reprompt.text, "Your last message had no text. Write your answer to the caller.")
  assert.deepEqual([reprompt.session, reprompt.agent, reprompt.tools], [child, "explore", undefined])
  assert.deepEqual(reprompt.message.tools, { invalid: false, bash: false, read: false, write: false, task: false })
  assert.ok(reprompt.outcomes.every((o) => refused(o) && /your tools are off/.test(o)))
  assert.deepEqual(trial.lines("refused").map((l) => l.rule), ["re-prompt-tools-off", "re-prompt-tools-off"])
  assert.ok(RULES.includes("re-prompt-tools-off"))
  assert.equal(output, envelope(child, "It's in x.py."))
})

test("in P0 and P1 a return with text stays as OpenCode gives it; only a re-prompt's message loses tools", async () => {
  const trial = new Trial(P0)
  await trial.step()
  await trial.hooks["tool.definition"]({ toolID: "read" }, {})
  const { child, output } = await work(trial, "implement", { text: "  Fixed it. " })
  assert.equal(output, envelope(child, "  Fixed it. "))
  assert.deepEqual(trial.reprompts, [])
  const message = { id: "msg_1", role: "user" }
  await trial.hooks["chat.message"]({ sessionID: child }, { message, parts: [] })
  assert.equal(message.tools, undefined)
  const cut = "The first 50 KB\n\n...100 bytes truncated...\n\nFull output saved to: /x" // OpenCode cut a long one
  const args = { subagent_type: "explore", prompt: "p" }
  const { callID } = await trial.before("task", args)
  const result = { title: "", output: cut, metadata: { sessionId: child, truncated: true } }
  await trial.hooks["tool.execute.after"]({ tool: "task", sessionID: ROOT, callID, args }, result)
  assert.equal(result.output, cut)
})

test("in P0 and P1 a return still empty after three re-prompts is a report failure, with the handover's last text",
  async () => {
    const trial = new Trial(P0)
    await trial.step()
    const message = (sessionID, created, text, more = {}) => ({
      info: { sessionID, role: "assistant", agent: "implement", time: { created }, ...more },
      parts: [{ type: "text", text }, { type: "tool" }, { type: "text", text: "", synthetic: true }] })
    const now = Date.now()
    trial.messages = [
      message("ses_child_1", now - 60000, "An earlier handover's."), message("ses_child_1", now + 1000, "First."),
      message("ses_child_1", now + 2000, " Now I'll run the tests. "), message("ses_child_1", now + 3000, "\n"),
      message("ses_child_1", now + 4000, "A summary.", { agent: "compaction", summary: true }),
      message("ses_child_1", now + 5000, "The re-prompt's own text.", { role: "user" }),
      message("ses_other", now + 6000, "Another session's."),
    ]
    const { child, output } = await work(trial, "implement", { text: "" })
    assert.equal(trial.reprompts.length, 3)
    assert.equal(output, envelope(child, `${REPORT_FAILURE}\n\nIts last text:\n\nNow I'll run the tests.`))
    trial.messages = [message("ses_child_2", now - 60000, "An earlier handover's, in a session this one resumed.")]
    const none = await work(trial, "implement", { text: "" })
    assert.equal(none.output, envelope(none.child, REPORT_FAILURE))
  })

test("unusable returns, re-prompts and report failures are in the log, per handover", async () => {
  const trial = new Trial(P2)
  await trial.step()
  trial.answers = [{ file: "{" }, { file: DONE_RETURN }]
  const fixed = await work(trial, "implement")
  const usable = await work(trial, "explore", { file: FOUND_RETURN })
  const failed = await work(trial, "explore")
  const of = (event, { callID }) => trial.lines(event).filter((l) => l.callID === callID)
  assert.deepEqual(of("unusable-return", fixed).map((l) => [l.role, l.child_session, l.reprompts, l.problem]),
    [["implement", fixed.child, 0, "no-file"], ["implement", fixed.child, 1, "not-json"]])
  assert.deepEqual(of("re-prompt-started", fixed).map((l) => [l.child_session, l.number, l.message]),
    trial.reprompts.slice(0, 2).map((r, i) => [fixed.child, i + 1, r.text]))
  assert.deepEqual(of("re-prompt-ended", fixed).map((l) => [l.number, l.message_id, l.error, typeof l.ms]),
    [[1, "msg_1", null, "number"], [2, "msg_2", null, "number"]])
  assert.deepEqual(of("return-usable", fixed).map((l) => [l.reprompts, l.chars]),
    [[2, JSON.stringify(DONE_RETURN).length]])
  assert.deepEqual(of("report-failure", fixed), [])
  assert.deepEqual(of("return-usable", usable).map((l) => [l.reprompts, l.role]), [[0, "explore"]])
  assert.deepEqual(of("unusable-return", usable), [])
  assert.equal(of("unusable-return", failed).length, 4)
  assert.equal(of("re-prompt-ended", failed).length, 3)
  assert.deepEqual(of("report-failure", failed).map((l) => [l.child_session, l.reprompts, l.problem, l.last_chars]),
    [[failed.child, 3, "no-file", "done".length]])
  assert.deepEqual(trial.lines("handover-returned").map((l) => [l.callID, l.reprompts, l.report_failure]),
    [[fixed.callID, 2, false], [usable.callID, 0, false], [failed.callID, 3, true]])
})

test("a re-prompt whose model call fails, or that OpenCode refuses, counts like any other and is logged", async () => {
  const trial = new Trial(P2)
  await trial.step()
  trial.answers = [{ error: { name: "APIError", data: { message: "Bad Request" } } },
    { fails: { name: "NotFoundError", data: { message: "Session not found" } } }, { file: FOUND_RETURN }]
  const { child, output } = await work(trial, "explore")
  assert.equal(output, envelope(child, JSON.stringify(FOUND_RETURN)))
  assert.deepEqual(trial.lines("re-prompt-ended").map((l) => l.error), ["Bad Request", "Session not found", null])
})

test("what a re-prompt said before its model call failed is no return", async () => {
  const trial = new Trial(P0)
  await trial.step()
  trial.answers = [{ text: "I found that the fi", error: { name: "APIError", data: { message: "connection reset" } } },
    { text: "It's in x.py." }]
  const { child, output } = await work(trial, "explore", { text: "" })
  assert.equal(output, envelope(child, "It's in x.py."))
  assert.equal(trial.reprompts.length, 2)
})

test("a call whose id can't name a folder keeps no copy of its result file, and the log says so", async () => {
  const trial = new Trial(P2)
  await trial.step()
  const args = { description: "a task", prompt: BRIEF, subagent_type: "explore" }
  const call = { tool: "task", sessionID: ROOT, callID: "../escape" }
  await trial.hooks["tool.execute.before"](call, { args })
  await trial.started("../escape", "ses_child_1")
  await trial.step("ses_child_1", "explore")
  const { args: written } = await trial.writeResult("ses_child_1", FOUND_RETURN)
  assert.equal(written.filePath, path.join(path.dirname(trial.resultFile), "___escape-result.json")) // its own still
  assert.match(await trial.after("../escape", args, "ses_child_1"), /It's in x\.py/)
  assert.deepEqual(trial.lines("return-not-saved").map((l) => [l.callID, l.name]), [["../escape", "result.json"]])
})

test("when OpenCode's client fails, the handover is a report failure with the last text, and nothing is thrown",
  async () => {
    const trial = new Trial(P2)
    await trial.step()
    trial.prompted = async () => { throw new Error("socket closed") }
    trial.messages = null // and its sessions can't be read either
    const { child, output } = await work(trial, "explore", { text: "Found it." })
    assert.equal(output, envelope(child, `${REPORT_FAILURE}\n\nIts last text:\n\nFound it.`))
    assert.deepEqual(trial.lines("re-prompt-ended").map((l) => l.error), Array(3).fill("socket closed"))
    assert.equal(trial.lines("last-text-unknown").length, 1)
    assert.equal(await trial.edit("/tmp/x", "write", child), "ran") // no re-prompt is under way any more
  })

// The result file put into the repo (ticket 18, part 2 of its fix): what the subagents of job 3491678 did.
// A whole implement handover whose subagent puts `files` into the repo, and `file` at the right place (if given).
async function misplace(trial, repo, files, { file } = {}) {
  const args = { description: "a task", prompt: BRIEF, subagent_type: "implement" }
  const { callID } = await trial.before("task", args)
  const child = `ses_child_${++trial.children}`
  await trial.step(child, "implement")
  put(repo, { "src/half.py": "the change\n", ...files })
  if (file !== undefined) writeFileSync(trial.resultFile, asText(file))
  return { callID, output: await trial.after(callID, args, child), child }
}

test("a result file in the repo is moved to the log folder before the after.diff, and is not the return", async () => {
  const repo = makeRepo()
  const trial = new Trial(P2, repo)
  await trial.step()
  const prompted = trial.prompted.bind(trial)
  let readable
  trial.prompted = async (request) => {
    readable = existsSync(path.join(repo, "handover/result.json")) // the subagent can still look it up
    return prompted(request)
  }
  const corrected = { ...DONE_RETURN, summary: "Written again." }
  trial.answers = [{ file: corrected }]
  const { callID, output, child } = await misplace(trial, repo, { "handover/result.json": asText(DONE_RETURN) })
  assert.match(trial.reprompts[0].text, /there is no file/)
  assert.ok(readable)
  assert.equal(output, envelope(child, JSON.stringify(corrected)))
  assert.deepEqual(filesIn(trial.diff(callID, "after")), ["src/half.py"])
  assert.ok(!existsSync(path.join(repo, "handover"))) // the folder it made for it goes too
  assert.equal(saved(trial, callID, "misplaced-handover-result.json"), asText(DONE_RETURN))
  assert.deepEqual(trial.lines("result-file-moved").map((l) => [l.callID, l.role, l.path, l.name]),
    [[callID, "implement", "handover/result.json", "misplaced-handover-result.json"]])
})

test("a result file at the repo's root is moved too, also beside the right one, whatever it holds", async () => {
  const repo = makeRepo()
  const trial = new Trial(P2, repo)
  await trial.step()
  const stray = { ...DONE_RETURN, summary: "In the repo." }
  const first = await misplace(trial, repo, { "result.json": asText(stray) }, { file: DONE_RETURN })
  assert.equal(first.output, envelope(first.child, JSON.stringify(DONE_RETURN)))
  assert.deepEqual(trial.reprompts, [])
  assert.deepEqual(filesIn(trial.diff(first.callID, "after")), ["src/half.py"])
  assert.equal(saved(trial, first.callID, "misplaced-result.json"), asText(stray))
  assert.equal(saved(trial, first.callID, "result.json"), asText(DONE_RETURN))
  const args = { description: "a task", prompt: BRIEF, subagent_type: "implement" }
  const { callID } = await trial.before("task", args)
  put(repo, { "result.json": asText({ status: "partial" }) }) // not the schema's, but a return
  writeFileSync(trial.resultFile, asText(DONE_RETURN))
  await trial.after(callID, args, "ses_child_2")
  assert.deepEqual(filesIn(trial.diff(callID, "after")), ["src/half.py"])
  assert.ok(!existsSync(path.join(repo, "result.json")))
})

test("result files at both places are moved before the after.diff is taken", async () => {
  const repo = makeRepo()
  const trial = new Trial(P2, repo)
  await trial.step()
  const files = { "handover/result.json": asText(DONE_RETURN), "result.json": asText({ status: "done" }) }
  const { callID } = await misplace(trial, repo, files, { file: DONE_RETURN })
  assert.deepEqual(filesIn(trial.diff(callID, "after")), ["src/half.py"])
  assert.equal(saved(trial, callID, "misplaced-handover-result.json"), asText(DONE_RETURN))
  assert.equal(saved(trial, callID, "misplaced-result.json"), asText({ status: "done" }))
})

test("a failed handover's after.diff comes before the next call's before.diff, files to move or not", async () => {
  const repo = makeRepo()
  const trial = new Trial(P2, repo)
  await trial.step()
  const { callID } = await trial.before("task", { subagent_type: "implement", prompt: BRIEF })
  put(repo, { "result.json": asText(DONE_RETURN), "handover/result.json": asText(DONE_RETURN) })
  const part = { type: "tool", tool: "task", sessionID: ROOT, callID, state: { status: "error", error: "x" } }
  const event = trial.hooks.event({ event: { type: "message.part.updated", properties: { part } } }) // not awaited
  const next = await trial.before("bash", { command: "echo x > src/frontier.py" })
  put(repo, { "src/frontier.py": "x\n" })
  await event
  assert.deepEqual(filesIn(trial.diff(next.callID, "before")), [])
  assert.deepEqual(filesIn(trial.diff(callID, "after")), [])
})

test("a test handover's is moved too, and one's whose end only its caller's next model call shows", async () => {
  const repo = makeRepo()
  const trial = new Trial(P4_RETURNS, repo)
  await trial.step()
  const { callID } = await trial.before("task", { description: "a task", prompt: BRIEF, subagent_type: "test" })
  put(repo, { "handover/result.json": asText(DONE_RETURN) })
  await trial.step()
  assert.deepEqual(filesIn(trial.diff(callID, "after")), [])
  assert.equal(trial.lines("result-file-moved")[0].callID, callID)
  assert.equal(saved(trial, callID, "misplaced-handover-result.json"), asText(DONE_RETURN))
})

test("a result file that can't be unstaged is logged, and the handover isn't affected", async () => {
  const repo = makeRepo()
  const trial = new Trial(P2, repo)
  await trial.step()
  const args = { description: "a task", prompt: BRIEF, subagent_type: "implement" }
  const { callID } = await trial.before("task", args)
  put(repo, { "result.json": asText(DONE_RETURN) })
  execFileSync("git", ["add", "-A"], { cwd: repo })
  writeFileSync(path.join(repo, ".git/index.lock"), "") // a git command that was killed
  writeFileSync(trial.resultFile, asText(DONE_RETURN))
  const output = await trial.after(callID, args, "ses_child_1")
  assert.equal(output, envelope("ses_child_1", JSON.stringify(DONE_RETURN)))
  assert.deepEqual(filesIn(trial.diff(callID, "after")), [])
  const [line] = trial.lines("result-file-not-unstaged")
  assert.deepEqual([line.callID, line.paths], [callID, ["result.json"]])
  assert.match(line.error, /index\.lock/)
})

test("a result file the subagent staged is unstaged too, and what else it staged stays staged", async () => {
  const repo = makeRepo()
  const trial = new Trial(P2, repo)
  await trial.step()
  const args = { description: "a task", prompt: BRIEF, subagent_type: "implement" }
  const { callID } = await trial.before("task", args)
  put(repo, { "handover/result.json": asText(DONE_RETURN), "src/new.py": "x\n" })
  const git = (...a) => execFileSync("git", a, { cwd: repo, encoding: "utf8" })
  git("add", "-A")
  writeFileSync(trial.resultFile, asText(DONE_RETURN))
  await trial.after(callID, args, "ses_child_1")
  assert.equal(git("status", "--short"), "A  src/new.py\n")

  const other = makeRepo()
  const below = new Trial(P2, other, path.join(other, "sub")) // OpenCode started in a folder of the repo
  await below.step()
  const started = await below.before("task", args)
  put(other, { "sub/result.json": asText(DONE_RETURN) })
  execFileSync("git", ["add", "-A"], { cwd: other })
  writeFileSync(below.resultFile, asText(DONE_RETURN))
  await below.after(started.callID, args, "ses_child_1")
  assert.equal(execFileSync("git", ["status", "--short"], { cwd: other, encoding: "utf8" }), "")
})

test("where the result file's folder is a link into the repo, the return and its folder stay", async () => {
  const repo = makeRepo()
  const trial = new Trial(P2, repo)
  await trial.step()
  const args = { description: "a task", prompt: BRIEF, subagent_type: "implement" }
  const { callID } = await trial.before("task", args)
  rmSync(path.dirname(trial.resultFile), { recursive: true })
  mkdirSync(path.join(repo, "handover"))
  symlinkSync(path.join(repo, "handover"), path.dirname(trial.resultFile))
  writeFileSync(trial.resultFile, asText(DONE_RETURN))
  const output = await trial.after(callID, args, "ses_child_1")
  assert.equal(output, envelope("ses_child_1", JSON.stringify(DONE_RETURN)))
  assert.ok(existsSync(trial.resultFile))
  const next = await work(trial, "implement", { file: DONE_RETURN })
  assert.equal(next.output, envelope(next.child, JSON.stringify(DONE_RETURN)))
})

test("a failed handover's is moved and kept too; in P0, without a result file, nothing is moved", async () => {
  const error = "Subagent failed (task_id: ses_child_1): Bad Request"
  for (const [options, left] of [[P2, []], [P0, ["result.json"]]]) {
    const repo = makeRepo()
    const trial = new Trial(options, repo)
    await trial.step()
    const { callID } = await trial.before("task", { subagent_type: "implement", prompt: BRIEF })
    put(repo, { "result.json": asText(DONE_RETURN), "src/half.py": "half done\n" })
    const part = { type: "tool", tool: "task", sessionID: ROOT, callID, state: { status: "error", error } }
    await trial.hooks.event({ event: { type: "message.part.updated", properties: { part } } })
    assert.deepEqual(filesIn(trial.diff(callID, "after")), [...left, "src/half.py"])
    assert.equal(saved(trial, callID, "misplaced-result.json"), left.length ? null : asText(DONE_RETURN))
  }
})

test("only a new file that is a return is moved: the repo's own files, and what isn't a plain file, stay", async () => {
  const own = asText({ status: "ok", of: "the project" })
  const cases = { // the repo at the start, its untracked files, what is there before the handover, what it writes
    "the repo's own, which the subagent changed": [{ "result.json": own }, {}, {}, { "result.json": own + "\n" }],
    "the repo's own, deleted before the handover": [{ "result.json": own }, {}, { "result.json": null },
      { "result.json": own }],
    "in the repo's own folder, untracked at the start": [{}, { "handover/result.json": own }, {},
      { "handover/result.json": own + "\n" }],
    "untracked at the start, deleted before the handover": [{}, { "result.json": own }, { "result.json": null },
      { "result.json": own }],
    "git ignores it, there at the start, deleted before the handover": [{ ".gitignore": "result.json\n" },
      { "result.json": own }, { "result.json": null }, { "result.json": own }],
    "there before the handover": [{}, {}, { "result.json": own }, { "result.json": own + "\n" }],
    "not JSON": [{}, {}, {}, { "result.json": "{" }],
    "JSON without a status": [{}, {}, {}, { "handover/result.json": '{"a": 1}' }],
    "a list": [{}, {}, {}, { "result.json": '["status"]' }],
    "null": [{}, {}, {}, { "result.json": "null" }],
    "elsewhere in the repo": [{}, {}, {}, { "src/result.json": own }],
  }
  for (const [name, [committed, untracked, before, written]] of Object.entries(cases)) {
    const repo = makeRepo(committed, untracked)
    const trial = new Trial(P2, repo)
    await trial.step()
    put(repo, before)
    await misplace(trial, repo, written, { file: DONE_RETURN })
    for (const [file, text] of Object.entries(written)) {
      assert.equal(readFileSync(path.join(repo, file), "utf8"), text, name)
    }
    assert.deepEqual(trial.lines("result-file-moved"), [], name)
  }
})

test("a link in the repo is not followed: the return it names stays where it is", async () => {
  for (const [where, isFolder] of [["handover", true], ["result.json", false]]) {
    const repo = makeRepo()
    const trial = new Trial(P2, repo)
    await trial.step()
    const args = { description: "a task", prompt: BRIEF, subagent_type: "implement" }
    const { callID } = await trial.before("task", args)
    writeFileSync(trial.resultFile, asText(DONE_RETURN))
    symlinkSync(isFolder ? path.dirname(trial.resultFile) : trial.resultFile, path.join(repo, where))
    const output = await trial.after(callID, args, "ses_child_1")
    assert.equal(output, envelope("ses_child_1", JSON.stringify(DONE_RETURN)))
    assert.equal(readFileSync(trial.resultFile, "utf8"), asText(DONE_RETURN))
    assert.deepEqual(trial.lines("result-file-moved"), [])
  }
})

test("a link the subagent made to another folder of the repo leaves the file there alone", async () => {
  const own = asText({ status: "ok", of: "the project" })
  const repo = makeRepo({ "lib/result.json": own })
  const trial = new Trial(P2, repo)
  await trial.step()
  const args = { description: "a task", prompt: BRIEF, subagent_type: "implement" }
  const { callID } = await trial.before("task", args)
  symlinkSync(path.join(repo, "lib"), path.join(repo, "handover"))
  writeFileSync(trial.resultFile, asText(DONE_RETURN))
  await trial.after(callID, args, "ses_child_1")
  assert.equal(readFileSync(path.join(repo, "lib/result.json"), "utf8"), own)
  assert.deepEqual(trial.lines("result-file-moved"), [])
})

test("the folder the subagent made stays if it holds more, and one that was there before stays", async () => {
  const repo = makeRepo()
  mkdirSync(path.join(repo, "handover"))
  const trial = new Trial(P2, repo)
  await trial.step()
  await misplace(trial, repo, { "handover/result.json": asText(DONE_RETURN) }, { file: DONE_RETURN })
  assert.ok(existsSync(path.join(repo, "handover")))
  rmSync(path.join(repo, "handover"), { recursive: true })
  await misplace(trial, repo, { "handover/result.json": asText(DONE_RETURN), "handover/x.txt": "x" },
    { file: DONE_RETURN })
  assert.ok(existsSync(path.join(repo, "handover/x.txt")))
  assert.ok(!existsSync(path.join(repo, "handover/result.json")))
})

test("a folder that can't be removed doesn't make a moved file count as not moved", async () => {
  const repo = makeRepo()
  const trial = new Trial(P2, repo)
  await trial.step()
  const args = { description: "a task", prompt: BRIEF, subagent_type: "implement" }
  const { callID } = await trial.before("task", args)
  put(repo, { "handover/result.json": asText(DONE_RETURN) })
  writeFileSync(trial.resultFile, asText(DONE_RETURN))
  chmodSync(repo, 0o555) // nothing can be removed from the repo's root
  try {
    await trial.after(callID, args, "ses_child_1")
  } finally {
    chmodSync(repo, 0o755)
  }
  assert.ok(!existsSync(path.join(repo, "handover/result.json")))
  assert.deepEqual(trial.lines("result-file-moved").map((l) => l.path), ["handover/result.json"])
  assert.deepEqual(trial.lines("result-file-not-moved"), [])
})

test("a misplaced result file that can't be saved stays in the repo, and the log says why", async () => {
  const repo = makeRepo()
  const trial = new Trial(P2, repo)
  await trial.step()
  mkdirSync(path.join(path.dirname(trial.log)), { recursive: true })
  writeFileSync(path.join(path.dirname(trial.log), "returns"), "a file where the folder should be")
  const { callID, output, child } = await misplace(trial, repo, { "result.json": asText(DONE_RETURN) },
    { file: DONE_RETURN })
  assert.equal(output, envelope(child, JSON.stringify(DONE_RETURN))) // the handover is not affected
  assert.ok(existsSync(path.join(repo, "result.json")))
  const [line] = trial.lines("result-file-not-moved")
  assert.deepEqual([line.callID, line.path], [callID, "result.json"])
  assert.match(line.error, /EEXIST|ENOTDIR/) // the file where the folder should be
})

test("an old result file that can't be removed before a handover is logged, and the handover starts all the same",
  async () => {
    const trial = new Trial(P2)
    await trial.step()
    const folder = path.dirname(trial.resultFile)
    mkdirSync(folder, { recursive: true })
    writeFileSync(trial.resultFile, asText(DONE_RETURN)) // what an earlier implement subagent's shell left there
    chmodSync(folder, 0o555) // nothing can be removed from it
    let started
    try {
      started = await trial.before("task", { description: "a task", prompt: BRIEF, subagent_type: "implement" })
    } finally {
      chmodSync(folder, 0o755)
    }
    assert.equal(started.outcome, "ran")
    const [line] = trial.lines("result-file-not-removed")
    assert.deepEqual([line.callID, line.role], [started.callID, "implement"])
    assert.match(line.error, /EACCES|EPERM/)
  })

test("a plain file where the folder would be stops nothing; from a folder of the repo, its own is found", async () => {
  const repo = makeRepo({ handover: "a file of that name\n" })
  const trial = new Trial(P2, repo)
  await trial.step()
  const { output, child } = await misplace(trial, repo, { "result.json": asText(DONE_RETURN) }, { file: DONE_RETURN })
  assert.equal(output, envelope(child, JSON.stringify(DONE_RETURN)))
  assert.deepEqual(trial.lines("result-file-moved").map((l) => l.path), ["result.json"])
  assert.deepEqual(trial.lines("result-file-not-removed"), [])

  const own = asText({ status: "ok", of: "the project" })
  const other = makeRepo({ "sub/result.json": own })
  const below = new Trial(P2, other, path.join(other, "sub")) // OpenCode started in a folder of the repo
  await below.step()
  put(other, { "sub/result.json": null })
  await misplace(below, other, { "sub/result.json": own }, { file: DONE_RETURN })
  assert.ok(existsSync(path.join(other, "sub/result.json")))
  assert.deepEqual(below.lines("result-file-moved"), [])
})

test("a handover runs until its re-prompts end, and its after.diff is taken then", async () => {
  const repo = makeRepo()
  const trial = new Trial(P2, repo)
  await trial.step()
  const seen = []
  const prompted = trial.prompted.bind(trial)
  trial.prompted = async (request) => {
    seen.push((await trial.before("task", { subagent_type: "explore", prompt: BRIEF })).outcome)
    put(repo, { "src/late.py": "written by something the subagent left running\n" })
    return prompted(request)
  }
  trial.answers = [{ file: DONE_RETURN }]
  const { callID } = await work(trial, "implement")
  assert.match(seen[0], /another handover is still running/)
  assert.deepEqual(filesIn(trial.diff(callID, "after")), ["src/late.py"])
  assert.equal((await brief(trial, BRIEF)).outcome, "ran")
})

test("a report failure is a return like any other: it lifts the lock, and P4's tests await their verdict", async () => {
  const repo = makeRepo()
  const trial = new Trial(optionsOf("p4"), repo)
  await trial.step()
  const tests = await work(trial, "test")
  assert.ok(refused(await trial.edit("/testbed/src/x.py")))
  put(repo, { "tests/test_contract.py": "def test_x(): pass\n" }) // the contract tests, for contract tests first
  const code = await work(trial, "implement")
  assert.deepEqual(trial.lines("report-failure").map((l) => l.callID), [tests.callID, code.callID])
  assert.equal(await trial.edit("/testbed/src/x.py"), "ran")
  assert.deepEqual(trial.lines("approval-round").map((l) => [l.test_call, l.verdict]), [[tests.callID, "approved"]])
})

test("the loaded line names the brief's sections, the result file and the schemas it checks returns with", () => {
  const [loaded] = new Trial(P2).lines("loaded")
  assert.deepEqual(loaded.brief_sections, P2.brief_sections)
  assert.match(loaded.result_file, /handover\/result\.json$/)
  assert.deepEqual(Object.keys(loaded.return_schemas), ["explore", "implement"])
  assert.match(loaded.return_schemas.explore, /^[0-9a-f]{64}$/)
  assert.notEqual(loaded.return_schemas.explore, loaded.return_schemas.implement)
  assert.deepEqual(loaded.problems, [])
  const [p0] = new Trial(P0).lines("loaded")
  assert.deepEqual([p0.brief_sections, p0.result_file, p0.return_schemas], [[], "", {}])
})

test("options for briefs and returns that can't be used are named in the loaded line", () => {
  // P0's options with ones that can't be used, which no variant has
  const problems = (options) => new Trial({ ...P0, ...options }).lines("loaded")[0].problems
  assert.deepEqual(problems({ brief_sections: "Goal", result_file: undefined, return_schemas: ["x"] }),
    ["brief_sections isn't a list of headings", "return_schemas doesn't map roles to JSON Schemas"])
  assert.deepEqual(problems({ result_file: "x" }), ["result_file without return_schemas: no return is checked"])
  const [broken] = problems({ result_file: "x", return_schemas: { explore: "{" } })
  assert.match(broken, /^the explore return's schema can't be used: /)
  const [unknown] = problems({ result_file: "x", return_schemas: { explore: '{"type": "objekt"}' } })
  assert.match(unknown, /^the explore return's schema can't be used: /)
})

// Last, once every other test has run (they run one after the other, in this order): the list keeps no kind or field
// the plugin no longer writes.
test("every kind of line the log's list names, and every field of it, was written by some test", () => {
  const unwritten = Object.entries(LOG_LIST.kinds).flatMap(([kind, { always, sometimes }]) => {
    if (!written.has(kind)) return [kind]
    return [...always, ...sometimes].filter((field) => !written.get(kind).has(field))
      .map((field) => `${kind}: ${field}`)
  })
  assert.deepEqual(unwritten, [])
})
