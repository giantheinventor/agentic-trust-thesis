// The returns (ticket 18; decisions.md, "Returns"): what a handover gives back to the frontier agent. In P0 and P1 it
// is the subagent's last message, in P2-P4 the result file it wrote (option result_file), checked against its role's
// JSON Schema (option return_schemas) with Ajv, which ajv.js has in one file, so it works offline.
//
// An unusable return (an empty message; a result file that is missing or doesn't match) gets up to 3 re-prompts: one
// more turn of the subagent's in its session, through OpenCode's own client, from tool.execute.after of the handover's
// task call, so it ends before the frontier agent gets the return. After the third the handover is a report failure.
// During a re-prompt, the subagent does no further work (GLOSSARY.md, "Re-prompt"):
// - P0, P1: every tool is off. The turn's user message says so (chat.message), and OpenCode then sends no tool
//   (session/llm/request.ts, resolveTools). The prompt's own `tools` would do too, but OpenCode keeps them as the
//   session's permissions for good (session/prompt.ts), and a resumed session would have no tools.
// - P2-P4: the tools stay in the list, so the model's cached prompt stays valid; the subagent reads, and writes the
//   result file with its edit tools, and every other call is refused (tool.execute.before). `invalid`, which answers a
//   call of a tool the role hasn't got, does nothing and is let through.
//
// A result file the subagent put into the repo by mistake is moved out of it once the handover is over (P2-P4).
//
// Each handover has a result file of its own (ticket 34; decisions.md, "Returns", "One file per handover"), since
// several explore handovers may run at once: the subagent's prompt names /handover/result.json, and the plugin changes
// the path of the subagent's calls that name it to /handover/<call id>-result.json before they run (redirect). The
// brief and the prompts stay as they are. implement may write the named path through its shell, which no hook sees; it
// always runs alone, so for it the named path is its return while its own file is missing (returnFile). The subagent's
// model calls show its calls with the path its prompt names (showNamedPath): pilot subagents that saw their own file's
// name took it for a mistake and wrote the file again and again (ticket 24).

import { copyFileSync, existsSync, lstatSync, mkdirSync, readFileSync, realpathSync, rmdirSync, rmSync } from "node:fs"
import path from "node:path"

import Ajv from "./ajv.js"

export const REPROMPTS = 3 // how many an unusable return gets
export const REPORT_FAILURE = "The subagent did not return a valid report." // what the frontier agent then gets
// P0 and P1's re-prompt
export const NO_TEXT_MESSAGE = "Your last message had no text. Write your answer to the caller."
export const RETURNS = "returns" // next to the log: /logs/agent/returns/<call id>/
// The rules a refusal during a re-prompt names in the log
export const TOOLS_OFF = "re-prompt-tools-off"
export const RESULT_FILE_ONLY = "re-prompt-result-file-only"
export const READS = ["read", "glob", "grep", "invalid"] // what a P2-P4 re-prompt leaves open besides the result file
export const WRITES = ["write", "edit"] // the edit tools that name their file
const MAX_ERRORS = 20 // of a result file's mistakes, as many as a re-prompt names
const CALL_ID = /^[\w-]+$/ // a call id that can name a folder
// The role whose shell may write the result file at the path its prompt names (ticket 34). It runs alone, so nothing
// else can have written it there meanwhile.
const NAMED_PATH_ROLES = ["implement"]

// An error of ours, of OpenCode's client ({name, data: {message}}) or of a model call, in words.
export const errorText = (error) =>
  String(error?.data?.message ?? error?.message ?? error?.name ?? error).slice(0, 2000)

// Where in the repo a subagent may put its result file by mistake: with the repo's folder in front of the path, or at
// the repo's root. Every subagent of the first real trials did one of the two at first (ticket 18).
export const misplacedPlaces = (resultFile) =>
  [path.join(path.basename(path.dirname(resultFile)), path.basename(resultFile)), path.basename(resultFile)]
const misplacedName = (place) => `misplaced-${place.replaceAll(path.sep, "-")}` // its name in the returns' folder

// A handover's own result file: /handover/<call id>-result.json beside the one the prompt names, the call id that names
// its diff folder. A call id that can't name a file, which OpenCode's ids never were, has its other characters
// replaced.
export const ownResultFile = (resultFile, callID) =>
  path.join(path.dirname(resultFile), `${callID.replace(/[^\w-]/g, "_")}-${path.basename(resultFile)}`)

// What is at a path, a link not followed; undefined if there is nothing, or nothing to be had.
function entryAt(file) {
  try {
    return lstatSync(file)
  } catch {
    return undefined
  }
}

function removeIfEmpty(folder) {
  try {
    rmdirSync(folder)
  } catch {
    // It holds more, or can't be removed: an empty folder is in no diff.
  }
}

// A finished handover as OpenCode's task tool gives it back (tool/task.ts, renderOutput).
const ENVELOPE = /^<task id="[^"]*" state="completed">\n<task_result>\n([\s\S]*)\n<\/task_result>\n<\/task>$/
const envelope = (session, text) =>
  `<task id="${session}" state="completed">\n<task_result>\n${text}\n</task_result>\n</task>`

// One of Ajv's errors as the subagent gets it. Ajv's own message names neither the extra field nor the values allowed.
function schemaError({ instancePath, message, params }) {
  const where = instancePath ? `${instancePath.slice(1)} ` : ""
  const named = params.additionalProperty !== undefined ? `: "${params.additionalProperty}"`
    : params.allowedValues ? `: ${params.allowedValues.join(", ")}` : ""
  return `- ${where}${message}${named}`
}

// client: OpenCode's own. directory: the one relative paths are taken from. folder: where the result files are saved.
// resultFile: empty in P0 and P1. schemas: role → the text of its return's schema. log: the plugin's; problems: those
// with its options, which get those with the schemas.
export function createReturns({ client, directory, folder, resultFile, schemas, log, problems }) {
  const turns = new Map() // a subagent's session → its re-prompt under way
  const sessions = new Map() // a subagent's session → the handover it works for ({callID, role}), once known
  const renamed = new Map() // a subagent's session → the names of the own result files its calls were sent to
  const toolIDs = new Set() // every tool OpenCode has put into a tool list
  const validators = {} // role → Ajv's check of its return
  const ajv = new Ajv({ allErrors: true })
  for (const [role, text] of Object.entries(schemas)) {
    try {
      validators[role] = ajv.compile(JSON.parse(text))
    } catch (error) {
      problems.push(`the ${role} return's schema can't be used: ${errorText(error)}`)
    }
  }

  const about = ({ session, callID, role, child_session }) => ({ session, callID, role, child_session })

  // The files that may be a handover's return: its own, and for implement the path the prompt names.
  const resultFiles = (handover) =>
    [ownResultFile(resultFile, handover.callID), ...(NAMED_PATH_ROLES.includes(handover.role) ? [resultFile] : [])]

  // The one that is its return now: its own file; for implement, while that is missing, the path the prompt names if
  // its shell put a file there. Every read, write and edit of the result file reaches this one, so the subagent sees
  // what the plugin reads.
  function returnFile(handover) {
    const [own, named] = resultFiles(handover)
    return named !== undefined && !entryAt(own) && entryAt(named) ? named : own
  }

  // The handover's return as it stands now: its text, or what is wrong with it; file: the result file it was read from.
  function read(handover, lastText) {
    if (resultFile) return readResultFile(handover)
    return lastText.trim() ? { text: lastText } : { problem: "no-text", error: "the last message has no text" }
  }

  // What is wrong is said of the path the prompt names: the subagent knows no other.
  function readResultFile(handover) {
    const file = returnFile(handover)
    let text
    let value
    try {
      if (!lstatSync(file).isFile()) {
        // A folder, or a link, which a write in the re-prompt would follow into the repo.
        rmSync(file, { recursive: true, force: true })
        return { problem: "not-a-file", error: `${resultFile} isn't a plain file.`, file }
      }
      text = readFileSync(file, "utf8").trim() // a byte order mark goes too
    } catch (error) {
      if (error.code === "ENOENT") return { problem: "no-file", error: `there is no file at ${resultFile}.`, file }
      return { problem: "not-readable", error: `${resultFile} can't be read (${errorText(error)}).`, file }
    }
    try {
      value = JSON.parse(text)
    } catch (error) {
      return { problem: "not-json", error: `${resultFile} isn't valid JSON (${errorText(error)}).`, file }
    }
    const validate = validators[handover.role]
    if (!validate || validate(value)) return { text, file }
    const errors = validate.errors.map(schemaError)
    const more = errors.splice(MAX_ERRORS).length
    if (more) errors.push(`- and ${more} more`)
    return { problem: "schema", error: `${resultFile} doesn't match the schema:\n${errors.join("\n")}`, file }
  }

  const misplaced = misplacedPlaces(resultFile)
  const placesTaken = () =>
    new Set(misplaced.flatMap((p) => [p, path.dirname(p)]).filter((p) => entryAt(path.join(directory, p))))
  const takenAtStart = placesTaken() // the repo's own, those git ignores too

  // A plain file, reached through no link, that holds a JSON object with a status, and isn't one of the handover's
  // result files itself (whose folder the subagent may have made a link into the repo).
  function readsAsReturn(file, handover) {
    if (!entryAt(file)?.isFile()) return false
    const real = realpathSync(file)
    if (real !== path.join(realpathSync(directory), path.relative(directory, file))) return false
    if (resultFiles(handover).some((file) => entryAt(file) && realpathSync(file) === real)) return false
    try {
      return Object.hasOwn(Object(JSON.parse(readFileSync(file, "utf8").trim())), "status")
    } catch {
      return false
    }
  }

  // A copy of a file in the folder of the handover's returns.
  function copyToReturns(handover, file, name) {
    if (!CALL_ID.test(handover.callID)) throw new Error("the call's id can't name a folder")
    mkdirSync(path.join(folder, handover.callID), { recursive: true })
    copyFileSync(file, path.join(folder, handover.callID, name))
  }

  // A copy of the result file the return was read from as it stands now, if there is one. One that can't be saved is
  // logged; it stops nothing.
  function save(handover, name, file) {
    if (!file || !existsSync(file)) return
    try {
      copyToReturns(handover, file, name)
    } catch (error) {
      log("return-not-saved", { ...about(handover), name, error: errorText(error) })
    }
  }

  // A re-prompt: one more turn of the subagent's, in its session. Resolves to its last text, as the task tool takes it
  // (tool/task.ts); to an empty one if the turn failed, which counts as a re-prompt like any other.
  async function reprompt(handover, model, number, problem) {
    const text = resultFile
      ? `Your return can't be used: ${problem}\n` +
        `Write it to ${resultFile} again, as JSON that matches the schema in your instructions. The file is outside ` +
        `the repository: its path starts with ${path.dirname(resultFile)}, not with ${directory}. For this turn, you ` +
        `can only read and search files, and write that file with your write or edit tool.`
      : NO_TEXT_MESSAGE
    const child = handover.child_session
    const fields = { ...about(handover), number }
    const turn = { messageID: null, handover: { callID: handover.callID, role: handover.role } } // whose file it writes
    const started = Date.now()
    let lastText = ""
    let error = null
    log("re-prompt-started", { ...fields, message: text })
    turns.set(child, turn)
    try {
      const { data, error: failed } = await client.session.prompt({
        path: { id: child },
        // The role and its model, or OpenCode would run the turn as its default agent (session/prompt.ts).
        body: { agent: handover.role, model, parts: [{ type: "text", text }] },
      })
      error = failed ?? data?.info?.error ?? null
      if (error === null) lastText = data?.parts?.findLast((part) => part.type === "text")?.text ?? ""
    } catch (failure) {
      error = failure
    }
    turns.delete(child)
    log("re-prompt-ended", {
      ...fields, message_id: turn.messageID, ms: Date.now() - started, error: error === null ? null : errorText(error),
    })
    return lastText
  }

  // The last text the subagent wrote in the handover, in any of its steps; a compaction's summary isn't one.
  async function lastTextOf(handover, fallback) {
    try {
      const { data } = await client.session.messages({ path: { id: handover.child_session } })
      const texts = data
        .filter(({ info }) => info.role === "assistant" && info.agent !== "compaction" && !info.summary)
        .filter(({ info }) => info.time.created >= handover.started_ms)
        .flatMap(({ parts }) => parts.filter((part) => part.type === "text").map((part) => part.text.trim()))
      return texts.findLast(Boolean) ?? fallback
    } catch (error) {
      log("last-text-unknown", { ...about(handover), error: errorText(error) })
      return fallback
    }
  }

  return {
    // Before a handover starts: what is at the places of its return goes, and the subagent's shell finds the folder.
    start(handover) {
      if (!resultFile) return
      try {
        for (const file of resultFiles(handover)) rmSync(file, { recursive: true, force: true })
        mkdirSync(path.dirname(resultFile), { recursive: true })
      } catch (error) {
        log("result-file-not-removed", { ...about(handover), error: errorText(error) })
      }
    },

    // The subagent (handover.child_session) has ended: output, what OpenCode's task tool gives back, gets the return,
    // or the report failure. Resolves to the number of re-prompts it took, and whether it is a report failure. Never
    // throws.
    async finish(handover, output) {
      const child = handover.child_session
      let text = ENVELOPE.exec(output.output)?.[1] ?? String(output.output ?? "")
      let fallback = text.trim()
      let found = read(handover, text)
      let reprompts = 0
      for (; ; reprompts++) {
        save(handover, found.problem ? `unusable-${reprompts}.json` : "result.json", found.file)
        if (!found.problem) break
        log("unusable-return", { ...about(handover), reprompts, problem: found.problem, error: found.error })
        if (reprompts === REPROMPTS || !child) break
        text = await reprompt(handover, output.metadata?.model, reprompts + 1, found.error)
        fallback = text.trim() || fallback
        found = read(handover, text)
      }
      if (found.problem) {
        const last = child ? await lastTextOf(handover, fallback) : fallback
        output.output = envelope(child ?? "", REPORT_FAILURE + (last && `\n\nIts last text:\n\n${last}`))
        log("report-failure", { ...about(handover), reprompts, problem: found.problem, last_chars: last.length })
      } else {
        // A P0 or P1 return that needed no re-prompt stays as OpenCode gave it.
        if (resultFile || reprompts) output.output = envelope(child, found.text)
        log("return-usable", { ...about(handover), reprompts, chars: found.text.length })
      }
      return { reprompts, report_failure: Boolean(found.problem) }
    },

    // What stands at the places where a subagent may put its result file by mistake, as an implement or test handover
    // starts; moveMisplaced leaves it alone.
    placesTaken,

    // An implement or test handover has ended, however it ended, and its after.diff is still to come: a result file the
    // subagent put into the repo goes to the folder of the handover's returns, so it is in no diff, and the frontier
    // agent neither sees it nor has to clean it up. It isn't the return: without one in its place, the subagent was
    // re-prompted. The repo's own files stay: only a plain file goes that wasn't there when the plugin started, nor
    // when the handover did (taken), and that reads as a return. One that can't be moved is logged. Returns the places
    // moved. Never throws, and waits for nothing, so the after.diff keeps its turn.
    moveMisplaced(handover, taken) {
      if (!resultFile) return []
      return misplaced.filter((place) => {
        if (takenAtStart.has(place) || taken.has(place)) return false
        const file = path.join(directory, place)
        const name = misplacedName(place)
        try {
          if (!readsAsReturn(file, handover)) return false
          copyToReturns(handover, file, name)
          rmSync(file)
        } catch (error) {
          log("result-file-not-moved", { ...about(handover), path: place, error: errorText(error) })
          return false
        }
        if (!taken.has(path.dirname(place))) removeIfEmpty(path.dirname(file)) // the folder it made for it
        log("result-file-moved", { ...about(handover), path: place, name })
        return true
      })
    },

    // The subagent's session of a handover ({callID, role}), once the plugin knows it: from then on its calls of the
    // result file reach the handover's.
    session(child, handover) {
      sessions.set(child, { callID: handover.callID, role: handover.role })
    },

    // A call of a subagent's whose filePath names the result file, by any spelling of the path, gets its handover's
    // return file instead (returnFile), before OpenCode checks the call (tool.execute.before may change its args in
    // place). explore has no shell, so every read and write of its return comes here. Logged, with the file reached.
    redirect({ session, callID, tool }, args) {
      const handover = sessions.get(session)
      if (!resultFile || handover === undefined || typeof args?.filePath !== "string") return
      if (path.resolve(directory, args.filePath) !== resultFile) return
      const file = returnFile(handover)
      log("result-file-call", { session, callID, tool, handover: handover.callID, asked: args.filePath, file })
      args.filePath = file
      if (file !== resultFile) renamed.set(session, (renamed.get(session) ?? new Set()).add(path.basename(file)))
    },

    // A model call's copy of its session's messages (experimental.chat.messages.transform: OpenCode loads them anew for
    // each call, session/prompt.ts, and copies them for a compaction, session/compaction.ts): in a subagent's tool
    // calls, the own result file's name becomes the one its prompt names, in what the call asked and in what came
    // back. What OpenCode stores keeps the file reached, and so do the parser and the plugin's log.
    showNamedPath(messages) {
      const named = path.basename(resultFile ?? "")
      const rename = (value, names) => {
        if (typeof value === "string") return [...names].reduce((text, name) => text.replaceAll(name, named), value)
        if (Array.isArray(value)) return value.map((v) => rename(v, names))
        if (value && typeof value === "object")
          return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, rename(v, names)]))
        return value
      }
      for (const { parts } of messages ?? []) {
        for (const part of parts ?? []) {
          const names = renamed.get(part?.sessionID)
          if (part?.type === "tool" && names) part.state = rename(part.state, names)
        }
      }
    },

    // A tool OpenCode has put into a tool list (tool.definition).
    toolDefined(toolID) {
      toolIDs.add(toolID)
    },

    // A user message on its way into a session (chat.message): a re-prompt's in P0 and P1 turns every tool off.
    message(session, message) {
      const turn = turns.get(session)
      if (!turn) return
      turn.messageID = message.id
      if (!resultFile) message.tools = Object.fromEntries([...toolIDs].map((id) => [id, false]))
    },

    // Why a tool call in a session may not run: it is under a re-prompt. The rule and the message, or null.
    refusal({ session, tool }, args) {
      if (!turns.has(session)) return null
      if (!resultFile) return { rule: TOOLS_OFF, message: "your tools are off for this turn. Answer in text." }
      const file = typeof args?.filePath === "string" ? path.resolve(directory, args.filePath) : undefined
      const { handover } = turns.get(session)
      const writable = [returnFile(handover), ownResultFile(resultFile, handover.callID)]
      if (READS.includes(tool) || (WRITES.includes(tool) && writable.includes(file))) return null
      return {
        rule: RESULT_FILE_ONLY,
        message: `you can only write your return now, to ${resultFile}, with your write or edit tool, and read and ` +
          `search files. This call changed nothing.`,
      }
    },
  }
}
