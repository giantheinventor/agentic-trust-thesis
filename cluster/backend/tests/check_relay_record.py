"""Ticket 12 check on real trials: the relay's record and prompt store in each trial folder below the folder given, held
against the trial's opencode.db. Run it on the cluster after a trial, e.g. ticket 09's B trial (backend/README.md, "On
the cluster, the full relay"):

    python backend/tests/check_relay_record.py FOLDER

For each Harbor trial (a folder with result.json and model-link/ in it) it checks that every chat request the relay
passed on carries a session of opencode.db with its parent, the trial's one cache_salt (another in each trial), the
stuck flag, and, once answered, the finish reason, the token counts and vLLM's timings; that the prompt store has every
passed-on request with every piece; and it reports stuck requests and a server that was down. Prints one
"CHECK <name> PASS|FAIL|INFO <detail>" line per check and exits 1 if any check fails.
"""

import json
import shutil
import sqlite3
import sys
import tempfile
from collections import Counter
from pathlib import Path

from backend.tests.checks import check, finish

DATA = Path("agent/opencode/xdg-data/opencode")  # OpenCode's data folder in a trial folder (Harbor's XDG_DATA_HOME)
DB_FILES = ["opencode.db", "opencode.db-wal", "opencode.db-shm"]


def lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []


def sessions(trial: Path) -> dict[str, str | None] | None:
    """Session id -> parent id, from a copy of the trial's opencode.db (opening it may change its -wal and -shm)."""
    data = trial / DATA
    if not (data / "opencode.db").is_file():
        return None
    with tempfile.TemporaryDirectory() as tmp:
        for f in DB_FILES:
            if (data / f).is_file():
                shutil.copy2(data / f, Path(tmp) / f)
        db = sqlite3.connect(Path(tmp) / "opencode.db")
        try:
            return dict(db.execute("SELECT id, parent_id FROM session").fetchall())
        finally:
            db.close()


def check_trial(trial: Path) -> str | None:
    """The checks on one trial; returns its cache_salt."""
    link = trial / "model-link"
    name = trial.name
    records = lines(link / "requests.jsonl")
    chats = [r for r in records if r.get("endpoint") == "chat/completions" and "refused" not in r]
    passed_on = [r for r in chats if "stream_ended" in r]  # those that reached the server
    answered = [r for r in passed_on if r.get("status") == 200 and r.get("stream_ended")]
    check(f"{name} chat-requests", bool(answered),
          f"{len(chats)} chat requests, {len(passed_on)} passed on, {len(answered)} answered to the end")  # fmt: skip

    known = sessions(trial)
    if known is None:
        check(f"{name} sessions", False, f"no {DATA / 'opencode.db'}")
    else:
        unknown = [r["n"] for r in chats if r.get("session") not in known]
        mine = [r for r in chats if r.get("session") in known]
        # A compaction request carries no parent id, even in a subagent's session (technical-notes.md, "Request
        # headers"); any other missing parent is counted.
        wrong_parent = [r["n"] for r in mine if r.get("parent_session") not in (None, known[r["session"]])]
        no_parent = [r["n"] for r in mine if r.get("parent_session") is None and known[r["session"]] is not None]
        per_session = Counter(r.get("session") for r in chats)
        check(f"{name} sessions", not unknown and not wrong_parent,
              f"{len(per_session)} session(s) in the record, {len(known)} in opencode.db; requests with a session "
              f"opencode.db doesn't have: {unknown[:10] or 'none'}; "
              f"with the wrong parent: {wrong_parent[:10] or 'none'}; "
              f"in a subagent's session without the parent (compactions): {no_parent[:10] or 'none'}")  # fmt: skip

    salts = Counter(r.get("cache_salt") for r in chats)
    check(f"{name} one-cache-salt", len(salts) == 1 and None not in salts, json.dumps(dict(salts)))
    no_flag = [r["n"] for r in passed_on if "stuck" not in r]
    check(f"{name} stuck-checked", not no_flag, f"requests passed on without the stuck check: {no_flag[:10] or 'none'}")

    def complete(r: dict) -> bool:
        metrics = r.get("metrics") or {}
        timings = (metrics.get("queue_time_ms"), metrics.get("generation_time_ms"))
        numbers = all(isinstance(t, int | float) for t in timings)
        return bool(r.get("finish_reason")) and bool(r.get("usage")) and numbers

    incomplete = [r["n"] for r in answered if not complete(r)]
    queue = sum((r.get("metrics") or {}).get("queue_time_ms") or 0 for r in answered) / 1000
    generation = sum((r.get("metrics") or {}).get("generation_time_ms") or 0 for r in answered) / 1000
    check(f"{name} answer-fields", not incomplete,
          f"answers without finish reason, usage or timings: {incomplete[:10] or 'none'}; finish reasons "
          f"{dict(Counter(r.get('finish_reason') for r in answered))}; queue {queue:.1f} s, generation "
          f"{generation:.1f} s in all")  # fmt: skip

    prompts = lines(link / "prompts.jsonl")
    pieces = {p["hash"] for p in lines(link / "pieces.jsonl")}
    size = (link / "pieces.jsonl").stat().st_size if (link / "pieces.jsonl").is_file() else 0
    missing = [p["n"] for p in prompts
               if any(h not in pieces for h in [*p["messages"], p["tools"], p["answer"]] if h is not None)]  # fmt: skip
    check(f"{name} prompt-store", sorted(p["n"] for p in prompts) == sorted(r["n"] for r in passed_on) and not missing,
          f"{len(prompts)} prompts for {len(passed_on)} requests passed on; {len(pieces)} pieces; prompts with a piece "
          f"missing: {missing[:10] or 'none'}; {size} bytes of pieces")  # fmt: skip

    stuck = [r for r in passed_on if r.get("stuck")]
    check(f"{name} stuck", None, f"{len(stuck)} of {len(passed_on)} requests: "
          + "; ".join(f"n {r['n']} {json.dumps(r['stuck'])[:120]}" for r in stuck[:5]))  # fmt: skip
    down = [r["n"] for r in chats if r.get("server_down")]
    check(f"{name} server-down", None, f"requests that found a server down: {down[:10] or 'none'}")
    return next(iter(salts), None)


def main(folder: Path) -> None:
    # Only Harbor's trial folders: a check's own container (ticket 09's config check) has model-link/ too.
    trials = sorted(p.parent for p in folder.rglob("model-link") if p.is_dir() and (p.parent / "result.json").is_file())
    check("trials", bool(trials), f"{len(trials)} trial folder(s) with result.json and model-link/ below {folder}")
    salts = [check_trial(trial) for trial in trials]
    if len(trials) > 1:
        distinct = len(set(salts))
        check("cache-salt-per-trial", distinct == len(salts), f"{distinct} salts for {len(trials)} trials")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
    finish()
