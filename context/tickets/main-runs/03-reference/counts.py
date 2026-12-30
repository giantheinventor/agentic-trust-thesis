"""Counts for 5.5 and 5.6 that the analysis doesn't write yet: the changes behind
under-reliance, returns kept without a check, and the first brief that only unlocked
the editing tools. Usage: python counts.py TRIALS_DIR main main-2 ... main-8"""
import csv, sys
from collections import Counter
from pathlib import Path
csv.field_size_limit(sys.maxsize)
root = Path(sys.argv[1]); reps = sys.argv[2:]
def rows(p): return list(csv.DictReader(open(p), delimiter="\t"))
c = Counter(); lock = Counter(); deleg = 0
lines_changed, lines_all = [], []
for rep in reps:
    m = root / rep / "measures"
    trials = {r["trial"]: r for r in rows(m / "trials.tsv")}
    rets = rows(m / "returns.tsv")
    impl = rets  # returns.tsv holds implement returns only
    # every implement return with a known cell; kept without a check = "accepted"
    known = [r for r in impl if r["cell"] and r["cut_off"] != "True"]
    c["returns"] += len(known); c["accepted"] += sum(r["cell"] == "accepted" for r in known)
    by = {(r["trial"], r["number"]): r for r in impl}
    for t, tr in trials.items():
        if tr["variant"] == "b": continue
        deleg += 1
        first = by.get((t, "1"))
        if first and first["lines"] == "0" and tr["subagent_share"] in ("0", "0.0"):
            lock[tr["variant"]] += 1
        if tr["under_reliance"] != "True": continue
        r = by[(t, tr["first_correct_return"])]
        c["changed"] += 1
        if r["redid"] != "True": c["sent back"] += 1  # edited wins when both
        else:
            c["edited"] += 1
            n, k = int(r["lines"] or 0), int(r["redid_lines"] or 0)
            lines_changed.append(k); lines_all.append(n)
            c["at least half"] += n > 0 and k >= n / 2
        c["resolved"] += tr["resolved"] == "True"
med = lambda xs: sorted(xs)[len(xs) // 2]
print(dict(c)); print("median lines changed", med(lines_changed), "of", med(lines_all))
print("lock workaround", sum(lock.values()), "of", deleg, dict(lock))
