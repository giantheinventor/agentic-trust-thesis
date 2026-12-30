"""What is kept of every attempt at every trial (decisions.md, "Stop reasons and retries"; ticket 21). Below the study's
folder:

    trials/<task>__<variant>/           the attempt that counts, or the one running
    interrupted/<task>__<variant>__<n>/ each infrastructure failure, with its logs: attempt n of the trial
    attempts.tsv                        one row per attempt that ended (AttemptRow)

Every attempt's folder has started.json from its start, and stop.json once it ended: its row in the table. An attempt
without stop.json ran when its CPU job died. The parser reads trials/ alone, so no interrupted attempt is counted there.
The folders' names and files are the trial-folder module's (trial_folder/README.md), and so is every read of them.
"""

import csv
import io
import json
import threading
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict, dataclass, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from parser.tokens import columns, counted, from_usage, summed
from run.queue import Place
from run.stop_reason import INFRASTRUCTURE, Stop
from trial_folder import INTERRUPTED, RECORD, STARTED, STOP, TRIALS, TrialFolder

UNRECORDED = Stop(INFRASTRUCTURE, "its end couldn't be recorded")
DIED = Stop(INFRASTRUCTURE, "the CPU job ended or died with it running")


@dataclass
class AttemptRow:
    """One attempt at a trial: stop.json, and a row of attempts.tsv."""

    trial: Annotated[str, "the trial's name, <task>__<variant>"]
    task: str
    variant: str
    attempt: Annotated[int, "1, 2 or 3"]
    stop_reason: Annotated[str, "finished, time-out, cap hit or infrastructure"]
    detail: Annotated[str, "which limit, error or server"]
    started_at: str
    ended_at: str
    seconds: Annotated[int, "how long it took, from its start to its end"]
    agent_ran: Annotated[bool, "its agent started: False means it failed before that"]
    frontier_input: Annotated[int, "from the relay's record, which is kept however an attempt ended"]
    frontier_cached_input: int
    frontier_output: int
    frontier_reasoning: int
    frontier_total: int
    subagent_input: Annotated[int, "every request of a session that another session started, compactions too"]
    subagent_cached_input: int
    subagent_output: int
    subagent_reasoning: int
    subagent_total: int
    requests: Annotated[int, "chat requests with token counts"]
    requests_without_counts: Annotated[int, "chat requests cut off before their answer's last chunk, or never answered"]
    failed_limit_checks: Annotated[
        int, "how often its disk or memory couldn't be measured (limits.json): with many, it ran without that limit"
    ]


def _tokens(t: TrialFolder) -> dict[str, int]:
    """The attempt's tokens per agent, from the relay's record. A session is a subagent's when any of its requests
    names the session that started it, one without token counts too, and then all of them count for the subagent: a
    compaction request names none, in a subagent's session too (technical-notes.md, "Request headers"). A request
    without a session counts by its own parent header."""
    requests = t.chat_requests or []
    answered = [r for r in requests if counted(r)]
    subagent_sessions = {r.get("session") for r in requests if r.get("parent_session") is not None} - {None}
    subagent = [r.get("parent_session") is not None or r.get("session") in subagent_sessions for r in answered]
    frontier, sub = (summed([from_usage(r["usage"]) for r, is_sub in zip(answered, subagent, strict=True)
                             if is_sub == which]) for which in (False, True))  # fmt: skip
    return {**columns(frontier, "frontier_"), **columns(sub, "subagent_"),
            "requests": len(answered), "requests_without_counts": len(requests) - len(answered)}  # fmt: skip


def _failed_checks(t: TrialFolder) -> int:
    return (t.limits or {}).get("failed_checks") or 0


def _agent_ran(t: TrialFolder) -> bool:
    """Harbor says its agent started, or it ran as far as a model request."""
    return t.agent_started is not None or bool(t.chat_requests)


class Ledger:
    """Where the study keeps what it ran. places are the trials it is for."""

    def __init__(self, out: Path, places: Iterable[Place]):
        self._out = out
        self._places = {p.name: p for p in places}
        self._lock = threading.Lock()  # attempts end in threads (run/attempt.py), and each writes the table anew
        for folder in (self._trials, self._interrupted):
            folder.mkdir(parents=True, exist_ok=True)

    @property
    def _trials(self) -> Path:
        return self._out / TRIALS

    @property
    def _interrupted(self) -> Path:
        return self._out / INTERRUPTED

    def folder(self, place: Place) -> Path:
        return self._trials / place.name

    def begin(self, place: Place, attempt: int, now: datetime) -> Path:
        """The folder of an attempt that starts now: Harbor's trial folder, once it makes it."""
        folder = self.folder(place)
        if folder.exists():  # an attempt whose end couldn't be recorded, with the share full, say
            self._clear(place, folder, UNRECORDED)
        folder.mkdir(parents=True)
        (folder / STARTED).write_text(json.dumps({"attempt": attempt, "started_at": now.isoformat()}) + "\n")
        return folder

    def end(self, place: Place, attempt: int, stop: Stop, now: datetime, files: TrialFolder | None = None) -> bool:
        """Record an attempt that ended, and move it out of the way if it was an infrastructure failure. Whether its
        agent ran. files: its folder as its stop reason read it, so that no file is read twice; read anew if not
        given."""
        folder = self.folder(place)
        files = files or TrialFolder(folder)
        started = _started(files, now)
        ran = _agent_ran(files)
        row = AttemptRow(
            trial=place.name, task=place.task, variant=place.variant, attempt=attempt, stop_reason=stop.reason,
            detail=stop.detail, started_at=started.isoformat(), ended_at=now.isoformat(),
            seconds=round((now - started).total_seconds()), agent_ran=ran, **_tokens(files),
            failed_limit_checks=_failed_checks(files),
        )  # fmt: skip
        with self._lock:
            _write_whole(folder / STOP, json.dumps(asdict(row), indent=1) + "\n")
            self._move_away(folder, row)
            try:
                self._write_table()
            except OSError:
                pass  # it's on record, and the table is written anew with the next attempt that ends
        return ran

    def _move_away(self, folder: Path, row: AttemptRow) -> None:
        if row.stop_reason == INFRASTRUCTURE:
            folder.rename(self._interrupted / f"{row.trial}__{row.attempt}")

    def sweep(self) -> list[str]:
        """Clear up after a CPU job that died: every attempt that was still running then is recorded as an infrastructure
        failure. Their names."""
        found = []
        for folder in sorted(self._trials.iterdir()):
            place = self._places.get(folder.name)
            if place is None:
                continue
            if (name := self._clear(place, folder, DIED)) is not None:
                found.append(name)
        return found

    def _clear(self, place: Place, folder: Path, stop: Stop) -> str | None:
        """Record an attempt that was left without a stop reason, and move it away; its name. None if it has one: then it
        is only moved away, if it should have been."""
        files = TrialFolder(folder)
        if (row := _row(files)) is not None:
            self._move_away(folder, row)
            return None
        attempt = (files.started or {}).get("attempt")
        attempt = attempt or 1 + sum(r.trial == place.name for r in self._read())
        self.end(place, attempt, stop, datetime.fromtimestamp(_last_written(folder), UTC), files)
        return f"{place.name}__{attempt}"

    def earlier(self) -> dict[str, list[Stop]]:
        """How each trial's attempts ended, the first one first."""
        ended: dict[str, list[Stop]] = {}
        for row in self._read():
            ended.setdefault(row.trial, []).append(Stop(row.stop_reason, row.detail))
        return ended

    def summary(self) -> list[str]:
        """How many attempts ended for each reason, per variant."""
        counts: dict[str, Counter[str]] = {}
        for row in self._read():
            counts.setdefault(row.variant, Counter())[row.stop_reason] += 1
        return [f"{variant}: " + ", ".join(f"{reason} {n}" for reason, n in sorted(c.items()))
                for variant, c in sorted(counts.items())]  # fmt: skip

    def _read(self) -> list[AttemptRow]:
        """Every attempt that ended: a trial's attempts in their order, the trials in the queue's."""
        order = {name: i for i, name in enumerate(self._places)}
        found = [_row(TrialFolder(f)) for parent in (self._trials, self._interrupted) for f in parent.iterdir()]
        return sorted((r for r in found if r is not None and r.trial in order),
                      key=lambda r: (order[r.trial], r.attempt))  # fmt: skip

    def _write_table(self) -> None:
        text = io.StringIO()
        out = csv.DictWriter(text, [f.name for f in fields(AttemptRow)], delimiter="\t", lineterminator="\n")
        out.writeheader()
        out.writerows(asdict(row) for row in self._read())
        _write_whole(self._out / "attempts.tsv", text.getvalue())


def _write_whole(file: Path, text: str) -> None:
    """Write the file so that it is never there in part, also if the job dies meanwhile."""
    new = file.with_name(f"{file.name}.new")
    new.write_text(text)
    new.replace(file)


def _row(t: TrialFolder) -> AttemptRow | None:
    """The attempt's stop.json; None if it hasn't ended."""
    return AttemptRow(**t.stop) if t.stop is not None else None


def _started(t: TrialFolder, now: datetime) -> datetime:
    started = (t.started or {}).get("started_at")
    return datetime.fromisoformat(started) if started else now


def _last_written(folder: Path) -> float:
    """When the attempt last left something: its relay's record, if it has one."""
    record = folder / RECORD
    files = [record] if record.is_file() else [f for f in folder.iterdir() if f.is_file()]
    return max((f.stat().st_mtime for f in files), default=folder.stat().st_mtime)
