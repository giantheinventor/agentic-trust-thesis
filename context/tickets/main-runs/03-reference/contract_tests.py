"""Per test function: what the implementer did to the contract tests, and what stood at the end.
One row per V3/V4 trial whose implement handovers changed a contract file.
Usage, from cluster/: PYTHONPATH=. uv run python ../context/tickets/main-runs/03-reference/contract_tests.py ../trials main main-2 ... main-8 > contract-tests.tsv"""
import csv, re, sys
from collections import Counter
from pathlib import Path
from regrade.split import sections
from regrade.trial import read_trial
from trial_folder import BEFORE, TrialFolder

ROOT = Path(sys.argv[1]); REPS = sys.argv[2:]
DEF = re.compile(r"^(\s*)(?:async\s+)?def\s+(test\w*)\s*\(")
ANYDEF = re.compile(r"^(\s*)(?:async\s+)?(?:def|class)\s+\w+")

def tests_in(diff, only=None):
    """{(path, name): body} for test functions in added lines of .py test-file sections."""
    out = {}
    if diff is None: return out
    for s in sections(diff):
        if not s.path.endswith(".py"): continue
        if only is not None and s.path not in only: continue
        lines = [l[1:] for l in s.text.decode("utf-8", "replace").split("\n") if l.startswith("+") and not l.startswith("+++")]
        i = 0
        while i < len(lines):
            m = DEF.match(lines[i])
            if m:
                ind = len(m.group(1)); body = [lines[i]]; j = i + 1
                while j < len(lines):
                    m2 = ANYDEF.match(lines[j])
                    if m2 and len(m2.group(1)) <= ind: break
                    if lines[j].strip() and (len(lines[j]) - len(lines[j].lstrip())) < ind and not lines[j].lstrip().startswith(("#", ")", "]", "}")): break
                    body.append(lines[j]); j += 1
                out[(s.path, m.group(2))] = "\n".join(b.rstrip() for b in body).rstrip()
                i = j
            else:
                i += 1
    return out

def files_of(diff, paths):
    return {s.path: s.text for s in sections(diff or b"") if s.path in paths}

w = csv.writer(sys.stdout, delimiter="\t")
w.writerow(["rep","trial","variant","resolved","py_changed","nonpy_changed","n_tests","deleted","altered","intact_after",
            "at_end_identical","at_end_present_changed","at_end_missing","impl_versions_at_end","last_changer_is_last_impl"])
for rep in REPS:
    for r in csv.DictReader(open(ROOT/rep/"measures"/"trials.tsv"), delimiter="\t"):
        if r["variant"] not in ("p3","p4") or r["implementer_contract_lines"] in ("","0"): continue
        tf = TrialFolder(ROOT/rep/"trials"/r["trial"]); plan = read_trial(tf)
        paths = {s.path for s in plan.contract.files}
        C = tests_in(plan.contract.tests, paths)
        py_changed = nonpy_changed = False
        deleted = altered = set(); impl_versions = {}
        last_changer = None
        for h in plan.implements:
            b = tf.saved_diff(h.call_id, BEFORE)
            fb, fa = files_of(b, paths), files_of(h.after, paths)
            ch = {p for p in paths if fb.get(p) != fa.get(p)}
            if not ch: continue
            last_changer = h.number
            py_changed |= any(p.endswith(".py") for p in ch); nonpy_changed |= any(not p.endswith(".py") for p in ch)
            A = tests_in(h.after, paths)
            deleted = deleted | {k for k in C if k not in A}
            alt = {k for k in C if k in A and A[k] != C[k]}
            altered = altered | alt
            impl_versions.update({k: A[k] for k in alt})
        F_all = tests_in(plan.final)
        F_paths = tests_in(plan.final, paths)
        touched = deleted | altered
        ident = changed = missing = implv = 0
        for k in touched:
            body = C[k]
            fb = F_paths.get(k)
            if fb is None:
                fb = next((v for (p, n), v in F_all.items() if n == k[1]), None)
            if fb is None: missing += 1
            elif fb == body: ident += 1
            elif k in impl_versions and impl_versions[k] == fb: implv += 1
            else: changed += 1
        w.writerow([rep, r["trial"], r["variant"], r["resolved"], py_changed, nonpy_changed, len(C), len(deleted), len(altered - deleted),
                    len(C) - len(deleted | altered), ident, changed, missing, implv, last_changer == len(plan.implements)])
