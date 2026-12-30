// The protocol plugin (tickets 17, 18, 19, 30, 33 and 34): the delegation rules of the P variants, enforced inside
// OpenCode 1.19.5, and the diffs of every variant.
//
// This file, brief.js (the brief check), returns.js (the returns and their re-prompts), ajv.js (the JSON Schema
// checker, bundled) and Node's standard library: nothing else, so it runs offline from the read-only bundle
// (/opt/bundle/plugin/).
// All six variant configs load it with their options (bundle/variant_configs.py); B's options turn the lock off.
// Written against OpenCode's source at tag v1.19.5 (technical-notes.md, "Plugin hooks"):
// - server: OpenCode waits for it before any session starts (plugin/index.ts). It takes the repo's starting state,
//   which every diff is taken against.
// - tool.definition: the task tool's description becomes the neutral one (option task_description). OpenCode appends
//   its list of the roles after it (tool/registry.ts, describeTask).
// - tool.execute.before: runs before every tool call, with the call's raw arguments. Throwing refuses the call: the
//   model gets the error as the tool's result, and a refused task call starts no subagent (session/tools.ts).
//   - One handover at a time, except explore (ticket 34): explore handovers run alongside each other; any other task
//     call while a handover runs is refused, and so is an explore call while an implement or test handover runs, or
//     one whose task_id names a session where a handover is still running.
//   - A subagent's call that names the result file reaches its handover's return file (returns.js, ticket 34).
//   - Resuming (task_id) is allowed (your choice, 2026-11-30), but not into the frontier agent's own session, and not
//     across the roles of option separate_sessions: in P4, test and implement never share a session.
//   - The brief check (option brief_sections, P2-P4; ticket 18): a brief that misses a section of the template, or
//     leaves one empty, is rejected (brief.js).
//   - During a re-prompt, the subagent's tools are off, or limited to the result file (returns.js).
//   - The edit lock (option edit_lock): the frontier agent's edit, write and apply_patch are refused until its first
//     implement handover has returned; paths matching option lock_exempt (P3: the test-file patterns) stay open.
//   - Contract tests first (option tests_first, P3 and P4; tickets 30 and 33): an implement handover is refused until
//     a test file has a new test function against the repo as the plugin found it, and a handover of each role of
//     option tests_from (P4: test) has returned. Once that was met for one, nothing more is refused.
//   - Diffs (ticket 19): before an implement or test handover, and before each of the frontier agent's edit, write,
//     apply_patch and shell calls that goes through, the repo's change so far is saved as
//     <log folder>/diffs/<call id>/before.diff; after.diff follows when the call ends.
// - tool.execute.after: runs only when a call succeeded (session/tools.ts). A task call that returned gets its return
//   checked, re-prompted if it is unusable, and put into its result (returns.js, ticket 18); then its handover ends,
//   the first implement return lifts the lock, and the call's after.diff is saved. A report failure is a return here:
//   the subagent ended, and the frontier agent got its last text. However an implement or test handover ends, a
//   result file its subagent put into the repo is moved out of it first (returns.js, moveMisplaced).
// - chat.message: runs for every prompt's user message, before it is stored (session/prompt.ts); a re-prompt's in P0
//   and P1 turns every tool off (returns.js).
// - event: a call that failed ends when OpenCode records the error (message.part.updated, as cli/cmd/run.ts reads it):
//   a handover is logged as failed, and the call's after.diff is saved. Should that event not come, the call ends at
//   its caller's next model call (chat.params), since a step's tool calls all end before the next step starts. The
//   same event names a new subagent's session as the task tool starts it, which ties the session to its handover.
// - chat.params: runs before every model call, with the session and its agent (session/llm/request.ts): which sessions
//   are the frontier agent's, and which roles worked in each subagent session.
// Every refusal, handover and its subagent's session, unusable return, re-prompt, report failure, call of the result
// file, moved result file, lift, approval round (P4), met contract (P3, P4) and saved diff goes to the log (option log, by default
// /logs/agent/protocol.jsonl), one JSON line each.

import { spawn } from "node:child_process"
import { createHash } from "node:crypto"
import { appendFileSync, copyFileSync, existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"

import { briefProblems } from "./brief.js"
import { createReturns, errorText, RESULT_FILE_ONLY, RETURNS, TOOLS_OFF } from "./returns.js"

export const ID = "agentic-trust-protocol"
export const FRONTIER = "frontier" // the frontier agent's name in every variant config (default_agent)
export const LOCK_LIFTED_BY = "implement" // the role whose first return lifts the edit lock
export const LOCKED_TOOLS = ["edit", "write", "apply_patch"] // the tools that ask OpenCode's edit permission
export const DEFAULT_LOG = "/logs/agent/protocol.jsonl" // in the trial's agent folder, which Harbor copies back
// OpenCode's own agents that make model calls in another agent's session: they say nothing about whose session it is.
export const HIDDEN_AGENTS = ["compaction", "title", "summary"]
export const REFUSED = "Refused by the protocol:" // how every refusal starts
// The lock's refusal says what p0.md says: the lock is on the tools wherever they write, the shell writes outside the
// repo. In the pilot, 10 of the 19 lock refusals were the write tool on /tmp (ticket 35).
export const OUTSIDE_THE_REPO =
  "Files outside the repository, such as a script in /tmp, are fine to write through the shell."
// The rules a refusal names in the log
export const RULES = ["edit-lock", "one-handover-at-a-time", "resume-own-session", "separate-sessions",
  "brief-template", "contract-tests-first", TOOLS_OFF, RESULT_FILE_ONLY]
export const TESTS_FIRST_FOR = "implement" // the role refused until the contract tests are there (option tests_first)
export const DIFF_ROLES = ["implement", "test"] // the roles whose handovers can change the repo: diffs around each
export const PARALLEL_ROLES = ["explore"] // the roles whose handovers may run at once, alongside each other only
// P4's test approval: the test handovers whose tests await a verdict, and the implement handover that ends it.
const APPROVAL_ROLES = ["test", "implement"]
export const SHELL = "bash" // OpenCode's shell tool, whatever the shell (tool/shell/id.ts)
export const DIFFS = "diffs" // next to the log: /logs/agent/diffs/<call id>/before.diff and after.diff
// Git-ignored folders whose test-file names are no contract tests: Python's and pytest's caches (ticket 28), and
// third-party installs an agent may make in the repo, whose packages bring their own tests (your choice, 2026-11-30).
export const SKIPPED = ["__pycache__", ".pytest_cache", "site-packages", "dist-packages", ".tox", ".nox", ".venv",
  "venv", ".eggs", "node_modules"]
const CALL_ID = /^[\w-]+$/ // a call id that can name a folder; parser/diffs.py reads no other

// OpenCode 1.19.5's Wildcard.match (packages/core/src/util/wildcard.ts), which its edit permission uses: the whole
// path must match; * matches any run of characters, / included; ? matches one character. tasks/testfiles.py has the
// same in Python.
export function wildcard(input, pattern) {
  const normalized = input.replaceAll("\\", "/")
  let escaped = pattern
    .replaceAll("\\", "/")
    .replace(/[.+^${}()|[\]\\]/g, "\\$&")
    .replace(/\*/g, ".*")
    .replace(/\?/g, ".")
  if (escaped.endsWith(" .*")) escaped = escaped.slice(0, -3) + "( .*)?"
  return new RegExp("^" + escaped + "$", "s").test(normalized)
}

// An option that must be a list of strings, or undefined if it isn't one.
function stringList(value) {
  return Array.isArray(value) && value.every((item) => typeof item === "string") ? value : undefined
}

// An option that must map names to strings, or undefined if it doesn't.
function stringMap(value) {
  const isMap = value !== null && typeof value === "object" && !Array.isArray(value)
  return isMap && Object.values(value).every((item) => typeof item === "string") ? value : undefined
}

const callKey = (session, callID) => `${session} ${callID}`
const roleOf = (args) => (typeof args?.subagent_type === "string" ? args.subagent_type : "")
const sha256 = (text) => createHash("sha256").update(text).digest("hex")
// "a, b and c"
const inWords = (items) => [items.slice(0, -1).join(", "), ...items.slice(-1)].filter(Boolean).join(" and ")

// A test function's first line, as git finds it in a diff: an extended regular expression, with tabs in it.
const TEST_DEF = "^[ \t]*(async[ \t]+)?def[ \t]+test"
// The same with its name and its signature, which may go on over the next lines, up to its colon. No \s before the
// name: it would run on over a line's end.
const TEST_FUNCTION = /^[ \t]*(?:async[ \t]+)?def[ \t]+((test[^\s([]*)[ \t]*[([](?:[^]*?\)\s*(?:->[^:]*)?:|[^]*))/gm

// The test functions some lines of code begin, each with its name and its signature without comments and layout.
function testFunctions(code) {
  const found = code.replace(/(^|\s)#.*/gm, "").matchAll(TEST_FUNCTION)
  return Array.from(found, ([, signature, name]) =>
    ({ name, signature: signature.replace(/\s/g, "").replaceAll(",)", ")") }))
}

// The names of the test functions a file's diff adds, read from the diff without context lines (contract tests first,
// ticket 33): an added line "def test…(", with async or not, unless it replaces one with the same name and signature.
// So a comment or a changed assertion on an old test's line, another indent, wrapping or line end makes no new one. A
// new name or signature does, and so does a test that isn't in the place of the old one.
function newTestFunctions(diff) {
  return diff.split("\n@@ ").slice(1).flatMap((hunk) => {
    const [, ...lines] = hunk.split("\n")
    const side = (sign) => testFunctions(lines.filter((l) => l[0] === sign).map((l) => l.slice(1)).join("\n"))
    const replaced = side("-").map(({ signature }) => signature)
    const names = []
    for (const { name, signature } of side("+")) {
      const at = replaced.indexOf(signature)
      if (at < 0) names.push(name)
      else replaced.splice(at, 1)
    }
    return names
  })
}

// git in the repo: resolves to its output, rejects with its error output.
function git(cwd, env, args, input = "") {
  return new Promise((resolve, reject) => {
    const child = spawn("git", args, { cwd, env, stdio: ["pipe", "pipe", "pipe"] })
    const out = []
    const err = []
    child.stdout.on("data", (chunk) => out.push(chunk))
    child.stderr.on("data", (chunk) => err.push(chunk))
    child.stdin.on("error", () => {}) // git that never started, or ended without reading
    child.on("error", reject)
    child.on("close", (code) => {
      if (code === 0) resolve(Buffer.concat(out))
      else reject(new Error(`git ${args[0]} ended with ${code}: ${Buffer.concat(err).toString().trim().slice(0, 500)}`))
    })
    child.stdin.end(input)
  })
}

// The repo's change so far (ticket 19; decisions.md, "Protocol enforcement"), against the repo as the plugin found it:
// the starting commit, and anything already there that the diffs would show (git-ignored test files, say). git with
// an index and an object store of its own, outside the repo, so the agent's own git (its index, its commits, .git)
// stays as it is. The index starts as a copy of the repo's, which keeps the marks the backend sets on the AI-agent
// files it hides (backend/trial_repo.py): from a plain `git read-tree HEAD`, they would show as deleted. New files are
// in, by `git add -A`, and so are the git-ignored files that match a test-file pattern (option test_files), but for
// those in caches and third-party installs (SKIPPED): a contract test there is otherwise lost, since grading reverts
// test files (ticket 28). One git command at a time, in the order asked: they share the index.
function createDiffs(worktree, folder, testFiles, log) {
  const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => !key.startsWith("GIT_")))
  const agentsEnv = { ...env } // with the repo's own index, the agents'
  const run = (args, input) => git(worktree, env, args, input)
  let queue = Promise.resolve()
  const serial = (work) => {
    const done = queue.then(work)
    queue = done.catch(() => {})
    return done
  }
  let base // the tree the diffs are taken against; undefined until ready, and for good if that failed
  // A path that can hold a contract test: it matches a test-file pattern, and lies in no cache or third-party install.
  const contractPath = (p) =>
    !p.split("/").some((part) => SKIPPED.includes(part)) && testFiles.some((pattern) => wildcard(p, pattern))

  async function stage() {
    await run(["add", "-A"])
    if (!testFiles.length) return []
    // latin1 keeps a path's bytes as they are, whatever its encoding; the patterns are ASCII.
    const listed = (await run(["ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--", ...testFiles]))
      .toString("latin1")
      .split("\0")
    const ignored = listed.filter((p) => p && contractPath(p))
    const stdin = Buffer.from(ignored.join("\0") + "\0", "latin1")
    if (ignored.length) await run(["update-index", "--add", "-z", "--stdin"], stdin)
    return ignored
  }

  const ready = serial(async () => {
    const started = Date.now()
    try {
      const gitPath = async (name) =>
        path.resolve(worktree, (await run(["rev-parse", "--git-path", name])).toString().trim())
      const index = await gitPath("index")
      const objects = await gitPath("objects")
      const start = (await run(["rev-parse", "HEAD"])).toString().trim()
      const startTree = (await run(["rev-parse", "HEAD^{tree}"])).toString().trim()
      const own = mkdtempSync(path.join(tmpdir(), ".diff-index-"))
      mkdirSync(path.join(own, "objects"))
      if (existsSync(index)) copyFileSync(index, path.join(own, "index"))
      Object.assign(env, {
        GIT_INDEX_FILE: path.join(own, "index"),
        GIT_OBJECT_DIRECTORY: path.join(own, "objects"),
        GIT_ALTERNATE_OBJECT_DIRECTORIES: objects,
      })
      const ignored = await stage()
      base = (await run(["write-tree"])).toString().trim()
      log("diffs-ready", {
        folder, start_commit: start, base_tree: base, base_is_start_commit: base === startTree,
        ignored_test_files: ignored.length, ms: Date.now() - started,
      })
    } catch (error) {
      log("diffs-unavailable", { folder, error: errorText(error) })
    }
  })

  return {
    ready, // resolves once the repo's starting state is taken, or that failed (logged)
    // Saves the change so far as <folder>/<call id>/<which>.diff; resolves to its text and how long it took, or to
    // null if diffs are unavailable.
    save(callID, which) {
      return serial(async () => {
        if (base === undefined) return null
        const started = Date.now()
        await stage()
        const text = await run(["diff", "--cached", "--binary", "--no-renames", "--no-color", "--no-ext-diff",
          "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/", base])
        mkdirSync(path.join(folder, callID), { recursive: true })
        writeFileSync(path.join(folder, callID, `${which}.diff`), text)
        return { text, ms: Date.now() - started }
      })
    },
    // Takes files that are gone from the repo out of the agents' own index, too, if a git add put them there.
    unstage(files) {
      return serial(async () => {
        const own = (args) => git(worktree, agentsEnv, args)
        const staged = (await own(["ls-files", "-z", "--cached", "--", ...files])).length > 0
        if (staged) await own(["reset", "-q", "--", ...files])
      })
    },
    // The contract tests so far, against the same base as the diffs, whatever tool wrote them (contract tests first,
    // tickets 30 and 33): the test files added or changed, and the new test functions, as file → names. null if diffs
    // are unavailable. A deleted file holds no test.
    contractTests() {
      return serial(async () => {
        if (base === undefined) return null
        await stage()
        const changed = ["diff", "--cached", "--no-renames", "--diff-filter=d"]
        const listed = async (...which) => {
          const names = await run([...changed, ...which, "--name-only", "-z", base])
          return names.toString().split("\0").filter((p) => p && contractPath(p))
        }
        // As text, whatever the repo's attributes and git's settings say: a file marked -diff, a textconv.
        const asText = ["--text", "--no-textconv"]
        const plain = [...asText, "--unified=0", "--no-color", "--no-ext-diff"]
        const files = await listed()
        const functions = {}
        // Only the files where such a line came or went: an agent may have changed a thousand fixtures.
        for (const file of await listed(...asText, `-G${TEST_DEF}`)) {
          const diff = await run([...changed, ...plain, base, "--", `:(literal)${file}`])
          const names = newTestFunctions(diff.toString())
          if (names.length) functions[file] = names
        }
        return { files, functions }
      })
    },
    drop(callID) {
      rmSync(path.join(folder, callID), { recursive: true, force: true })
    },
  }
}

export function createProtocol(input, options = {}) {
  const directory = input.directory
  const worktree = input.worktree
  const logFile = typeof options.log === "string" && options.log ? options.log : DEFAULT_LOG
  const description = typeof options.task_description === "string" ? options.task_description : ""
  const editLock = options.edit_lock ?? true // B: false, it hands over to nobody
  const exempt = stringList(options.lock_exempt) ?? []
  const separate = stringList(options.separate_sessions) ?? []
  const testFiles = stringList(options.test_files) ?? []
  const testsFirst = options.tests_first ?? false // P3, P4: contract tests before the first implement handover
  const testsFrom = stringList(options.tests_from) ?? [] // P4: test, whose handover must have returned as well
  const briefSections = stringList(options.brief_sections) ?? [] // P2-P4: the brief template's headings
  const resultFile = typeof options.result_file === "string" ? options.result_file : "" // P2-P4: the return's file
  const schemas = stringMap(options.return_schemas) ?? {} // P2-P4: role → its return's JSON Schema, as text
  const problems = []
  // B has no task tool, so only a delegating variant needs the description.
  if (!description && editLock) problems.push("no task_description: the task tool keeps OpenCode's own description")
  if (typeof editLock !== "boolean") problems.push("edit_lock isn't true or false")
  if (options.lock_exempt !== undefined && !stringList(options.lock_exempt))
    problems.push("lock_exempt isn't a list of patterns")
  if (options.separate_sessions !== undefined && !stringList(options.separate_sessions))
    problems.push("separate_sessions isn't a list of roles")
  if (options.test_files !== undefined && !stringList(options.test_files))
    problems.push("test_files isn't a list of patterns")
  if (typeof testsFirst !== "boolean") problems.push("tests_first isn't true or false")
  if (options.tests_from !== undefined && !stringList(options.tests_from))
    problems.push("tests_from isn't a list of roles")
  if (options.brief_sections !== undefined && !stringList(options.brief_sections))
    problems.push("brief_sections isn't a list of headings")
  if (options.result_file !== undefined && typeof options.result_file !== "string")
    problems.push("result_file isn't a path")
  if (options.return_schemas !== undefined && !stringMap(options.return_schemas))
    problems.push("return_schemas doesn't map roles to JSON Schemas")
  else if (resultFile && !Object.keys(schemas).length)
    problems.push("result_file without return_schemas: no return is checked")

  const agentsOf = new Map() // session → the agents that made its model calls (OpenCode's hidden ones left out)
  const running = new Map() // callKey → the handover a task call started, until it ends
  const watched = new Map() // callKey → a call with diffs around it, from its before.diff until it ends
  // P4's test approval (GLOSSARY.md, "Approval round"): the test handover that returned last and awaits the frontier
  // agent's verdict, and whether the first implement handover has started, which ends test approval.
  let awaitingVerdict = null
  let approvalOver = false
  let rounds = 0
  let lockLifted = false
  let testsFirstMet = false // once an implement handover went through with the contract tests there: for good
  const returnedRoles = new Set() // the roles of the frontier agent's handovers that returned
  let warned = false

  function log(event, fields = {}) {
    try {
      mkdirSync(path.dirname(logFile), { recursive: true })
      appendFileSync(logFile, JSON.stringify({ time: new Date().toISOString(), event, ...fields }) + "\n")
    } catch (error) {
      if (!warned) console.error(`protocol plugin: can't write ${logFile}: ${error}`)
      warned = true
    }
  }

  function refuse(rule, call, fields, message) {
    log("refused", { rule, ...call, ...fields, message })
    throw new Error(message)
  }

  const diffs = createDiffs(worktree, path.join(path.dirname(logFile), DIFFS), testFiles, log)

  const returns = createReturns({
    client: input.client, directory, folder: path.join(path.dirname(logFile), RETURNS), resultFile, schemas, log,
    problems,
  })

  // A diff that couldn't be saved is logged; it never stops the call.
  async function saveDiff(call, which) {
    try {
      return await diffs.save(call.callID, which)
    } catch (error) {
      log("diff-failed", { ...call, which, error: errorText(error) })
      return null
    }
  }

  async function unstage(handover, places) {
    try {
      await diffs.unstage(places.map(repoPath))
    } catch (error) {
      log("result-file-not-unstaged", { ...handover, paths: places, error: errorText(error) })
    }
  }

  // kind: "handover" (implement or test), "edit" (the frontier agent's edit, write, apply_patch) or "shell" (its
  // shell). The before.diff is saved now, before the call runs.
  async function watchStart(call, kind, fields = {}) {
    if (!CALL_ID.test(call.callID)) {
      log("diff-failed", { ...call, error: "the call's id can't name a folder: no diffs" })
      return
    }
    // The tool calls of one answer run at once (technical-notes.md, "Plugin hooks"), so a diff may hold the change of
    // another watched call of the same session that ran meanwhile: the log names them.
    const entry = { call, kind, fields, before: null, overlapping: new Set(), taken: returns.placesTaken() }
    for (const other of watched.values()) {
      if (other.call.session !== call.session) continue
      other.overlapping.add(call.callID)
      entry.overlapping.add(other.call.callID)
    }
    watched.set(callKey(call.session, call.callID), entry)
    entry.before = await saveDiff(call, "before")
  }

  // The call ended: completed (tool.execute.after), error (OpenCode recorded its error) or next-model-call (its
  // caller's next model call came first). The after.diff is saved. A handover keeps both, and so does an edit that
  // completed; a shell call, or an edit that failed, keeps them only if the repo changed.
  async function watchEnd(session, callID, ended) {
    const key = callKey(session, callID)
    const entry = watched.get(key)
    if (!entry) return
    watched.delete(key)
    // No await before the after.diff has its turn: the next call's before.diff comes after it.
    const handover = { ...entry.call, ...entry.fields }
    const moved = entry.kind === "handover" ? returns.moveMisplaced(handover, entry.taken) : []
    const after = await saveDiff(entry.call, "after")
    if (moved.length) await unstage(handover, moved)
    const changed = entry.before && after ? !entry.before.text.equals(after.text) : null
    const kept = entry.kind === "handover" || (entry.kind === "edit" && ended === "completed") || changed !== false
    if (!kept) diffs.drop(callID)
    log("diffs", {
      ...entry.call, kind: entry.kind, ...entry.fields, ended, changed, kept, overlapping: [...entry.overlapping],
      before_bytes: entry.before?.text.length ?? null, after_bytes: after?.text.length ?? null,
      before_ms: entry.before?.ms ?? null, after_ms: after?.ms ?? null,
    })
  }

  // Every watched call of the session ends at its next model call: a step's tool calls have all ended by then.
  async function endAllOf(session) {
    const ends = [...watched.values()].filter((e) => e.call.session === session)
    for (const entry of ends) await watchEnd(session, entry.call.callID, "next-model-call")
  }

  function noteAgent(session, agent) {
    if (!session || !agent || HIDDEN_AGENTS.includes(agent)) return
    if (!agentsOf.has(session)) agentsOf.set(session, new Set())
    agentsOf.get(session).add(agent)
  }

  // The frontier agent's session, or one no model call has named yet: the lock applies (it has to be enforced).
  function frontierSession(session) {
    const agents = agentsOf.get(session)
    return !agents || agents.has(FRONTIER)
  }

  // A path as OpenCode's edit permission sees it: relative to the worktree, a relative one taken from the directory
  // (tool/edit.ts, tool/write.ts).
  function repoPath(filePath) {
    const absolute = path.isAbsolute(filePath) ? filePath : path.join(directory, filePath)
    return path.relative(worktree, absolute)
  }

  function isExempt(relative) {
    const outside = relative === "" || relative === ".." || relative.startsWith("../") || path.isAbsolute(relative)
    return !outside && exempt.some((pattern) => wildcard(relative, pattern))
  }

  function lockMessage() {
    const open = exempt.length ? ` Files matching these patterns are not locked: ${exempt.join(", ")}.` : ""
    return (
      `${REFUSED} your edit, write and apply_patch tools are locked until the first ${LOCK_LIFTED_BY} subagent you ` +
      `start has returned.${open} ${OUTSIDE_THE_REPO} This call changed nothing.`
    )
  }

  function lockEdit(call, args) {
    if (!editLock || lockLifted) return
    const filePath = typeof args?.filePath === "string" ? args.filePath : undefined
    // apply_patch names its files inside the patch; OpenCode offers it only to GPT models (tool/registry.ts), so the
    // lock refuses it whole.
    const relative = call.tool === "apply_patch" || filePath === undefined ? undefined : repoPath(filePath)
    if (relative !== undefined && isExempt(relative)) {
      log("lock-exempt", { ...call, path: relative })
      return
    }
    refuse("edit-lock", call, { path: relative ?? null }, lockMessage())
  }

  // The frontier agent's edit tools: the lock, then diffs around a call that goes through. A subagent's edits have
  // none of their own: its handover's diffs hold them.
  async function beforeEdit(call, args) {
    if (!frontierSession(call.session)) return
    lockEdit(call, args)
    await watchStart(call, "edit")
  }

  async function beforeTask(call, args) {
    const role = roleOf(args)
    // OpenCode resumes on any non-empty task_id, and starts a new session for an empty one (tool/task.ts).
    const taskId = args?.task_id ? String(args.task_id) : undefined
    const fields = { role, task_id: taskId ?? null }
    oneAtATime(call, fields)
    const rolesBefore = taskId === undefined ? undefined : agentsOf.get(taskId)
    if (rolesBefore?.has(FRONTIER))
      refuse("resume-own-session", call, fields,
        `${REFUSED} task_id names your own session, not a subagent's. This call started no subagent.`)
    const others = [...(rolesBefore ?? [])].filter((a) => a !== role && separate.includes(a) && separate.includes(role))
    if (others.length)
      refuse("separate-sessions", call, { ...fields, session_roles: [...rolesBefore] },
        `${REFUSED} the ${separate.join(" and ")} subagents never share a session, and task_id names a session ` +
          `where a ${others[0]} subagent worked. Leave out task_id to start a new ${role} subagent. ` +
          `This call started no subagent.`)
    checkBrief(call, fields, args?.prompt)
    if (testsFirst && !testsFirstMet && role === TESTS_FIRST_FOR) {
      const found = await contractTestsFirst(call, fields)
      oneAtATime(call, fields) // a task call of the same answer may have started while git listed the files
      testsFirstMet = true
      log("contract-tests-met", {
        ...call, ...fields, changed_test_files: found.files, new_test_functions: found.functions,
      })
    }
    const roles = rolesBefore ? [...rolesBefore] : null
    const handover = { ...call, ...fields, started_ms: Date.now(), session_roles: roles }
    running.set(callKey(call.session, call.callID), handover)
    approvalRound(call, role)
    returns.start(handover)
    log("handover-started", handover)
    // A task_id OpenCode can't find starts a new session (tool/task.ts): only one the plugin has seen is resumed.
    if (agentsOf.has(taskId)) noteSession(handover, taskId, "task_id")
    if (DIFF_ROLES.includes(role)) await watchStart(call, "handover", { role })
  }

  // The subagent's session of a running handover, once the plugin hears of it: the session task_id resumes, the one
  // OpenCode's event names as the task tool starts the subagent, or at the latest the one its return names. From then
  // on the subagent's calls of the result file reach the handover's (returns.js). Logged once per handover.
  function noteSession(handover, child, via) {
    if (typeof child !== "string" || !child || handover.child_session) return
    handover.child_session = child
    returns.session(child, handover)
    log("subagent-session", {
      session: handover.session, callID: handover.callID, role: handover.role, child_session: child, via,
    })
  }

  // One handover at a time, except explore (decisions.md, "Protocol enforcement"; ticket 34): explore handovers run
  // alongside each other, any other handover alone. explore changes no files, so parallel ones neither make "the first
  // implement return" ambiguous nor mix the diffs, which are taken around implement and test handovers only; beside an
  // implement or test handover it could read and report a half-made change.
  // A session runs one handover at a time, too: OpenCode would queue a second run of a session that is still working
  // and answer its task call at once, with no return (tool/task.ts, background.extend).
  function oneAtATime(call, fields) {
    const parallel = PARALLEL_ROLES.includes(fields.role)
    const other = [...running.values()].find((handover) => !parallel || !PARALLEL_ROLES.includes(handover.role))
    if (other)
      refuse("one-handover-at-a-time", call, { ...fields, running: other.callID },
        `${REFUSED} another handover is still running. Several explore subagents can work at once; any other ` +
          `subagent works alone. This call started no subagent.`)
    const sharing = fields.task_id && [...running.values()].find((h) => h.child_session === fields.task_id)
    if (sharing)
      refuse("one-handover-at-a-time", call, { ...fields, running: sharing.callID },
        `${REFUSED} task_id names a session where a handover is still running. Several explore subagents can work ` +
          `at once, each in a session of its own. This call started no subagent.`)
  }

  // The brief check (option brief_sections, P2-P4; decisions.md, "Protocol enforcement"; brief.js).
  function checkBrief(call, fields, brief) {
    const { missing, empty } = briefProblems(typeof brief === "string" ? brief : "", briefSections)
    if (!missing.length && !empty.length) return
    const named = (sections) => inWords(sections.map((s) => `"## ${s}"`))
    const wrong = []
    if (missing.length) wrong.push(`misses the heading${missing.length > 1 ? "s" : ""} ${named(missing)}`)
    if (empty.length) wrong.push(`has no text under ${named(empty)}`)
    refuse("brief-template", call, { ...fields, missing, empty },
      `${REFUSED} the brief ${wrong.join(", and ")}. Write it with all of these headings, and put text under each ` +
        `one: ${named(briefSections)}. This call started no subagent.`)
  }

  // Contract tests first (option tests_first; decisions.md, "Protocol enforcement"): an implement handover is refused
  // until a test file has a new test function against the repo as the plugin found it, the base of the diffs, and a
  // handover of each role of option tests_from (P4: test) has returned. Once the condition was met for one, nothing
  // more is refused. The plugin doesn't run the tests: it forces that they exist. Where git can't list the test files,
  // the condition can't be shown to hold, so the handover is refused too, with git's error (your choice, 2026-11-30:
  // every task repo is a git repo, and git has failed in no trial). Resolves to the contract tests found.
  async function contractTestsFirst(call, fields) {
    const notReturned = testsFrom.filter((role) => !returnedRoles.has(role))
    let found = null
    let error = null
    try {
      found = await diffs.contractTests()
      if (found === null) error = "diffs are unavailable"
    } catch (failure) {
      error = errorText(failure)
    }
    const missing = notReturned.map((role) => `no ${role} subagent has returned yet`)
    if (error !== null) missing.unshift(`the plugin couldn't list the test files in the repository (${error})`)
    else if (!Object.keys(found.functions).length)
      missing.unshift("no new test function has been written in a test file yet")
    if (missing.length)
      refuse("contract-tests-first", call,
        {
          ...fields, changed_test_files: found?.files ?? null, new_test_functions: found?.functions ?? null,
          not_returned: notReturned, error,
        },
        `${REFUSED} ${missing.join(", and ")}, so no implement subagent can start. This call started no subagent.`)
    return found
  }

  // An approval round ends with the frontier agent's verdict on the tests a test handover returned: another test
  // handover sends them back, the first implement handover approves them. Only P4 has a test role, so only P4 has
  // rounds. A test handover that failed returned nothing to judge; a test handover after the first implement one is no
  // longer test approval.
  function approvalRound(call, role) {
    if (approvalOver || !APPROVAL_ROLES.includes(role)) return
    if (awaitingVerdict !== null) {
      log("approval-round", {
        session: call.session, round: ++rounds, test_call: awaitingVerdict,
        verdict: role === "test" ? "sent-back" : "approved", callID: call.callID, role,
      })
      awaitingVerdict = null
    }
    if (role === "implement") approvalOver = true
  }

  // Once per OpenCode process: what the trial check needs to know the plugin ran with its variant's options.
  log("loaded", {
    pid: process.pid,
    directory,
    worktree,
    edit_lock: editLock,
    lock_exempt: exempt,
    separate_sessions: separate,
    test_files: testFiles,
    tests_first: testsFirst,
    tests_from: testsFrom,
    brief_sections: briefSections,
    result_file: resultFile,
    return_schemas: Object.fromEntries(Object.entries(schemas).map(([role, text]) => [role, sha256(text)])),
    task_description_chars: description.length,
    task_description_sha256: sha256(description),
    problems,
  })

  const hooks = {
    "tool.definition": async (input, output) => {
      returns.toolDefined(input.toolID)
      if (input.toolID === "task" && description) output.description = description
    },

    "chat.message": async (input, output) => {
      returns.message(input.sessionID, output.message)
    },

    "experimental.chat.messages.transform": async (_input, output) => {
      returns.showNamedPath(output.messages)
    },

    "chat.params": async (input) => {
      noteAgent(input.sessionID, input.agent)
      if (HIDDEN_AGENTS.includes(input.agent)) return
      // The caller's next model call: every tool call of its last step has ended, those that failed too.
      for (const [key, handover] of running) {
        if (handover.session !== input.sessionID) continue
        running.delete(key)
        log("handover-ended-without-return", handover)
      }
      await endAllOf(input.sessionID)
    },

    // OpenCode doesn't wait for this hook (plugin/index.ts): a failed call's after.diff may still be saving as the
    // caller's next model call begins, which then waits for it (one git command at a time).
    event: async ({ event }) => {
      const part = event?.type === "message.part.updated" ? event.properties?.part : undefined
      if (part?.type !== "tool") return
      const key = callKey(part.sessionID, part.callID)
      // The task tool names the subagent's session on its call's part before the subagent starts (tool/task.ts,
      // ctx.metadata), and OpenCode calls this hook as it publishes that (plugin/index.ts, events.listen). Taken
      // before any await, so it is known before the subagent's first tool call.
      if (part.tool === "task" && part.state?.status === "running") {
        const handover = running.get(key)
        if (handover) noteSession(handover, part.state.metadata?.sessionId, "event")
        return
      }
      if (part.state?.status !== "error") return
      const handover = part.tool === "task" ? running.get(key) : undefined
      if (handover) {
        running.delete(key)
        log("handover-failed", { ...handover, error: errorText(part.state.error ?? "") })
      }
      await watchEnd(part.sessionID, part.callID, "error")
    },

    "tool.execute.before": async (input, output) => {
      const call = { session: input.sessionID, callID: input.callID, tool: input.tool }
      returns.redirect(call, output.args)
      const refusal = returns.refusal(call, output.args)
      if (refusal) refuse(refusal.rule, call, {}, `${REFUSED} ${refusal.message}`)
      if (input.tool === "task") await beforeTask(call, output.args)
      else if (LOCKED_TOOLS.includes(input.tool)) await beforeEdit(call, output.args)
      else if (input.tool === SHELL && frontierSession(call.session)) await watchStart(call, "shell")
    },

    "tool.execute.after": async (input, output) => {
      if (input.tool === "task") {
        const key = callKey(input.sessionID, input.callID)
        const handover = running.get(key) ?? { session: input.sessionID, callID: input.callID, tool: "task" }
        const role = roleOf(input.args)
        const child = output?.metadata?.sessionId
        noteAgent(child, role)
        noteSession(handover, child, "return") // in time for its re-prompts
        const returned = { ...handover, role, child_session: child ?? null }
        const ended = await returns.finish(returned, output)
        running.delete(key)
        log("handover-returned", { ...returned, ...ended })
        if (frontierSession(input.sessionID)) returnedRoles.add(role)
        if (role === "test" && !approvalOver) awaitingVerdict = input.callID
        if (editLock && role === LOCK_LIFTED_BY && !lockLifted && frontierSession(input.sessionID)) {
          lockLifted = true
          log("lock-lifted", { session: input.sessionID, callID: input.callID, child_session: child ?? null })
        }
      }
      await watchEnd(input.sessionID, input.callID, "completed")
    },
  }
  return { hooks, ready: diffs.ready }
}

// OpenCode waits for this before the session starts (plugin/index.ts), so the repo's starting state is taken before
// any tool can change it.
export async function server(input, options) {
  const protocol = createProtocol(input, options ?? {})
  await protocol.ready
  return protocol.hooks
}

export default { id: ID, server }
