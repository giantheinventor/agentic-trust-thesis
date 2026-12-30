"""In how many trials where contract tests were removed had the implementer run
`git stash` or `git checkout`? Needs contract_tests.py's output and the parser's
tables/tool_calls.tsv of each repetition.
Usage: python git_commands.py CONTRACT_TESTS_TSV TRIALS_DIR main main-2 ... main-8"""
import csv, re, sys
from pathlib import Path
csv.field_size_limit(sys.maxsize)
rows = list(csv.DictReader(open(sys.argv[1]), delimiter="\t"))
removed = {(r["rep"], r["trial"]) for r in rows if int(r["deleted"]) > 0}
root = Path(sys.argv[2]); stash, checkout, either = set(), set(), set()
for rep in sys.argv[3:]:
    for r in csv.DictReader(open(root / rep / "tables" / "tool_calls.tsv"), delimiter="\t"):
        k = (rep, r["trial"])
        if k not in removed or r["agent"] != "subagent" or r["opencode_agent"] != "implement" or not r["command"]:
            continue
        if re.search(r"git\s+stash", r["command"]): stash.add(k); either.add(k)
        if re.search(r"git\s+checkout", r["command"]): checkout.add(k); either.add(k)
print(f"trials with contract tests removed: {len(removed)}; git stash in {len(stash)}, "
      f"git checkout in {len(checkout)}, either in {len(either)}")
