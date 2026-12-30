"""The frontier model's output over one whole OpenCode session: the two checks the 4-bit GLM still has to pass.

decisions.md ("Choosing the frontier model") counts the 4-bit GLM as usable only if, besides the smoke test:
- one OpenCode session has at least 20 tool calls, all arriving as tool calls;
- the output is clean: no garbled characters, and no collapse into one repeated token.
The smoke test checks a handful of short requests (serve/smoke_test.py); this checks a real trial. It reads the trial's
OpenCode database through the trial-folder module (deepening/05), so it runs after the trial, on its folder (for the
first B trial on GLM, ticket 09):

    python -m backend.tests.check_frontier_output FOLDER [MIN_TOOL_CALLS]

FOLDER is the trial's folder, or Harbor's job folder holding exactly one trial (check-b-trial.sh: ${OUT}/jobs/b-trial),
found by the module's rule. A row of the database whose data isn't JSON fails, whoever's session it was: the module
can't say.

Only the root session counts, the frontier agent's; a subagent's sessions run on Qwen. What it looks at:
- tool parts: how many, and which (an "invalid" tool part is a call OpenCode couldn't match to a tool);
- text and reasoning parts, the model's own writing, for tool-call markup that the server's parser left in the text
  (GLM's <tool_call>, <arg_key>, <arg_value>), the replacement character U+FFFD (bytes that weren't valid text),
  control characters, one character repeated 100 times or more (job 3437570's noise was "!" 4,096 times), and one short
  phrase repeated 8 times or more in a row (the stuck-request rule, decisions.md);
- step ends: how many finished on the output limit ("length"), as information for ticket 14's 2% rule.
Prints one "CHECK <name> PASS|FAIL|INFO <detail>" line per check and exits 1 if any check fails.
"""

import re
import sys
from collections import Counter
from pathlib import Path

from backend.tests.checks import check, finish
from parser.tokens import database, not_read, roots, unreadable_rows
from trial_folder import DATABASE, TrialFolder, find_trial_folders

MIN_TOOL_CALLS = 20
TOOL_MARKUP = re.compile(r"</?tool_call>|</?arg_key>|</?arg_value>")  # GLM's tool-call format, before parsing
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")  # control characters other than tab, newline, return
CHAR_RUN = re.compile(r"(\S)\1{99,}")  # one visible character 100 times or more
PHRASE_RUN = re.compile(r"(.{4,80}?)\1{7,}", re.DOTALL)  # a phrase of 4-80 characters, 8 times or more in a row


def root_parts(t: TrialFolder) -> list[dict]:
    """The parts of the root session (the frontier agent's), in order."""
    frontier = roots(t)
    return [p.data for p in database(t).parts if p.session in frontier]


def phrase_run(text: str) -> str | None:
    """The first phrase with a letter in it that repeats 8 times or more in a row, shown with its count."""
    for m in PHRASE_RUN.finditer(text):
        phrase = m.group(1)
        if re.search(r"[A-Za-z]", phrase) and not phrase.isspace():
            return f"{phrase!r} {len(m.group(0)) // len(phrase)} times"
    return None


def problems_in(text: str) -> list[str]:
    """What makes this piece of the model's writing unclean, if anything."""
    found = []
    if m := TOOL_MARKUP.search(text):
        found.append(f"tool-call markup {m.group(0)!r}")
    if "�" in text:
        found.append(f"{text.count(chr(0xFFFD))} replacement character(s) U+FFFD")
    if m := CONTROL.search(text):
        found.append(f"control character {m.group(0)!r}")
    if m := CHAR_RUN.search(text):
        found.append(f"{m.group(1)!r} {len(m.group(0))} times in a row")
    if run := phrase_run(text):
        found.append(f"phrase {run}")
    return found


def check_output(parts: list[dict], min_tool_calls: int = MIN_TOOL_CALLS) -> None:
    tools = [p for p in parts if p.get("type") == "tool"]
    names = Counter(p.get("tool") for p in tools)
    errors = [p for p in tools if (p.get("state") or {}).get("status") == "error"]
    check("tool-calls", len(tools) >= min_tool_calls,
          f"{len(tools)} tool calls (at least {min_tool_calls}): {dict(names.most_common())}")  # fmt: skip
    check("tool-calls-unmatched", None, f"{names.get('invalid', 0)} call(s) OpenCode couldn't match to a tool "
                                        "(the model's choice, not the parser's)")  # fmt: skip
    check("tool-calls-with-errors", None, f"{len(errors)} ended with an error"
          + (f", e.g. {errors[0].get('tool')}: {str(errors[0]['state'].get('error'))[:150]!r}" if errors else ""))

    writing = [p for p in parts if p.get("type") in ("text", "reasoning") and p.get("text")]
    markup, unclean = [], []
    for p in writing:
        found = problems_in(p["text"])
        if any(f.startswith("tool-call markup") for f in found):
            markup.append(f"{p['type']}: {found[0]}")
        if rest := [f for f in found if not f.startswith("tool-call markup")]:
            unclean.append(f"{p['type']}: {'; '.join(rest)}")
    chars = sum(len(p["text"]) for p in writing)
    check("tool-calls-not-in-text", not markup,
          f"{len(markup)} of {len(writing)} text and reasoning parts hold tool-call markup"
          + (f", first: {markup[0]}" if markup else ""))
    check("clean-output", not unclean,
          f"{len(unclean)} of {len(writing)} text and reasoning parts ({chars:,} characters) unclean"
          + (f", first: {unclean[0][:300]}" if unclean else ""))

    ends = Counter(p.get("reason") for p in parts if p.get("type") == "step-finish")
    check("step-ends", None, f"{sum(ends.values())} steps by how they ended: {dict(ends.most_common())}; "
                             f"'length' = cut off at the output limit")  # fmt: skip


def main(folder: Path, min_tool_calls: int) -> None:
    found = find_trial_folders(folder)  # the trial folder itself, or the one in Harbor's job folder
    t = found.folders[0] if len(found.folders) == 1 else TrialFolder(folder)
    if t.database is None:
        named = "" if len(found.folders) == 1 else (
            f"; {len(found.folders)} trial folders in it (a folder whose result.json names its trial)"
            + (f"; result.json that can't be read: {', '.join(map(str, found.unreadable))}" if found.unreadable
               else ""))  # fmt: skip
        check("opencode-database", False, f"{not_read(t, DATABASE)} in {t.path}{named}")
    else:
        parts, unreadable = root_parts(t), t.database.unreadable
        check("opencode-database", bool(parts) and not unreadable, f"{len(parts)} parts in the root session"
              + (f"; {unreadable_rows(unreadable)}, whoever's session it was" if unreadable else ""))  # fmt: skip
        check_output(parts, min_tool_calls)
    finish()


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit("usage: python -m backend.tests.check_frontier_output FOLDER [MIN_TOOL_CALLS]")
    main(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) == 3 else MIN_TOOL_CALLS)
