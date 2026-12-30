// The brief check of P2-P4 (ticket 18; decisions.md, "Protocol enforcement"): a brief has every section of the template
// (option brief_sections), each with text under its heading. It looks at the form only, not at what the text says.

// A Markdown heading: its level and its title.
const HEADING = /^ {0,3}(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$/

const normal = (title) => title.replace(/[*_`]/g, "").replace(/:\s*$/, "").trim().toLowerCase()

// The sections the brief misses and those it leaves empty, each in the template's order. A section runs from its
// heading, of any level and with any case, to the next section's heading, or to another heading of its own level or
// above; headings below it are part of its text. A section that comes twice has the text of both.
export function briefProblems(brief, sections) {
  const filled = new Map() // section → whether it has text
  let current = null // the section the line is in, with its heading's level
  for (const line of brief.split("\n")) {
    const heading = HEADING.exec(line.replace(/\r$/, ""))
    if (!heading) {
      if (current && line.trim()) filled.set(current.section, true)
      continue
    }
    const level = heading[1].length
    const section = sections.find((s) => normal(s) === normal(heading[2]))
    if (section !== undefined) {
      current = { section, level }
      filled.set(section, filled.get(section) ?? false)
    } else if (current && level <= current.level) current = null
    else if (current) filled.set(current.section, true)
  }
  return {
    missing: sections.filter((s) => !filled.has(s)),
    empty: sections.filter((s) => filled.get(s) === false),
  }
}
