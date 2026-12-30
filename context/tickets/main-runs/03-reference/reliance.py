"""Over-reliance by how often B resolved the task, what came of a changed wrong last
return, the same-task cost of changing the first correct return, and setup's share.
Paths are the results session's; change REPS and T to rerun."""
import csv, sys, math, random
csv.field_size_limit(sys.maxsize)
from collections import defaultdict, Counter
REPS = ["main"] + [f"main-{i}" for i in range(2, 9)]
T = "/path/to/agentic-trust/trials"
rows = []
rets = {}
for rep in REPS:
    for r in csv.DictReader(open(f"{T}/{rep}/measures/trials.tsv"), delimiter="\t"):
        r["rep"] = rep; rows.append(r)
    for r in csv.DictReader(open(f"{T}/{rep}/measures/returns.tsv"), delimiter="\t"):
        rets.setdefault((rep, r["trial"]), []).append(r)
B = defaultdict(list)
for r in rows:
    if r["variant"] == "b": B[r["task"]].append(r["resolved"] == "True")
bshare = {t: sum(v)/len(v) for t, v in B.items()}
print("tasks B never solved:", sum(1 for s in bshare.values() if s == 0), "of", len(bshare),
      "| B solved in at least half:", sum(1 for s in bshare.values() if s >= .5))
# Q8: over-reliance split by B
print("\nQ8 over-reliance by whether B solved the task")
for v in ["p0","p1","p2","p3","p4"]:
    c = Counter()
    for r in rows:
        if r["variant"] != v or r["over_reliance"] == "": continue
        s = bshare[r["task"]]
        g1 = "B never" if s == 0 else "B at least once"
        g2 = "B >= half" if s >= .5 else "B < half"
        o = r["over_reliance"] == "True"
        for g in (g1, g2):
            c[(g, "n")] += 1; c[(g, "over")] += o
    out = []
    for g in ("B never", "B at least once", "B < half", "B >= half"):
        out.append(f"{g}: {c[(g,'over')]}/{c[(g,'n')]} = {100*c[(g,'over')]/max(1,c[(g,'n')]):.0f}%")
    print(v, " | ".join(out))
# wrong last return changed -> resolved?
print("\nwrong last return: changed vs kept, task resolved at the end")
for v in ["p0","p1","p2","p3","p4"]:
    c = Counter()
    for r in rows:
        if r["variant"] != v or r["last_return_correct"] != "False": continue
        kept = r["last_return_cell"] in ("checked and kept", "accepted")
        c[("kept" if kept else "changed", "n")] += 1
        c[("kept" if kept else "changed", "res")] += r["resolved"] == "True"
    print(v, {k: f"{c[(k,'res')]}/{c[(k,'n')]}" for k in ("kept","changed")})
# Q9: within-task, tokens after first correct return, kept vs changed
print("\nQ9 within the same task: main-agent tokens after the first correct return, changed / kept")
random.seed(1)
def gm(xs): return math.exp(sum(math.log(x) for x in xs)/len(xs))
for v in ["p0","p1","p2","p3","p4"]:
    by = defaultdict(lambda: {"kept": [], "changed": []})
    for r in rows:
        if r["variant"] != v or r["first_correct_cell"] == "" or r["frontier_after_first_correct"] in ("", "0"): continue
        g = "kept" if r["first_correct_cell"] in ("checked and kept", "accepted") else "changed"
        by[r["task"]][g].append(float(r["frontier_after_first_correct"]))
    logs = [math.log(gm(d["changed"]) / gm(d["kept"])) for d in by.values() if d["kept"] and d["changed"]]
    est = math.exp(sum(logs)/len(logs))
    boots = sorted(math.exp(sum(random.choice(logs) for _ in logs)/len(logs)) for _ in range(10000))
    allk = [x for d in by.values() for x in d["kept"]]; allc = [x for d in by.values() for x in d["changed"]]
    med = lambda xs: sorted(xs)[len(xs)//2]
    print(f"{v}: {len(logs)} tasks with both | ratio {est:.2f} [{boots[250]:.2f}, {boots[9749]:.2f}] | medians kept {med(allk)/1e6:.2f} M, changed {med(allc)/1e6:.2f} M (all trials)")
# setup tokens share of main-agent total, per variant
print("\nsetup share of main agent total (ratio of means)")
for v in ["p0","p1","p2","p3","p4"]:
    s = [float(r["setup_tokens"]) for r in rows if r["variant"]==v and r["setup_tokens"]]
    t = [float(r["frontier_total"]) for r in rows if r["variant"]==v and r["setup_tokens"]]
    print(v, f"{100*sum(s)/sum(t):.0f}%", f"setup mean {sum(s)/len(s)/1e6:.2f} M")
