"""What is kept of every attempt (run/ledger.py; ticket 21): its stop reason, its tokens and time, and where its folder
goes. The trial folders are hand-made (trial_folder/tests/made.py)."""

import json
from datetime import UTC, datetime
from pathlib import Path

from parser.__main__ import read_table
from run.ledger import Ledger
from run.queue import Place, places
from run.stop_reason import Stop
from trial_folder.tests.made import MadeFolder

QUEUE = places(["spack__spack-52244"], ["b", "p0"], "seed")
B = next(p for p in QUEUE if p.variant == "b")
P0 = next(p for p in QUEUE if p.variant == "p0")
BROKEN = Stop("infrastructure", "server down: qwen, no address file")
NOON = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
LATER = datetime(2026, 12, 8, 12, 20, tzinfo=UTC)


def attempt(ledger: Ledger, place: Place, number: int, requests: int = 2, reward: float | None = 1.0) -> Path:
    """An attempt that ran: begun in the ledger, then its folder as Harbor and the backend leave it."""
    folder = ledger.begin(place, number, NOON)
    started = {f.name: f.read_text() for f in folder.iterdir()}
    for f in list(folder.iterdir()):
        f.unlink()
    folder.rmdir()
    trial = MadeFolder(folder.parent, name=folder.name, variant=place.variant)
    trial.task, trial.reward = place.task, reward
    trial.session("root")
    for _ in range(requests):
        trial.step("root", 900, 9000, 30, 20)
        trial.request("root", 9900, 9000, 50, 20)
    if place.variant != "b":
        trial.session("child", agent="implement", parent="root")
        trial.request("child", 500, 100, 40, 10, parent="root", server="qwen")
    trial.server_down("root")  # an attempt the server cut short has requests without token counts too
    trial.write()
    for name, text in started.items():
        (folder / name).write_text(text)
    return folder


def rows(out: Path) -> dict[str, dict[str, str]]:
    return {f"{r['trial']} {r['attempt']}": r for r in read_table(out / "attempts.tsv")}


def test_an_attempt_that_counts_stays_in_the_trials_folder(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path, QUEUE)
    folder = attempt(ledger, B, 1)
    ledger.end(B, 1, Stop("time-out", "agent time limit"), LATER)

    assert folder == tmp_path / "trials" / B.name and folder.is_dir()
    stop = json.loads((folder / "stop.json").read_text())
    assert (stop["stop_reason"], stop["detail"]) == ("time-out", "agent time limit")


def test_an_infrastructure_failure_is_moved_out_of_the_trials_folder_and_kept(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path, QUEUE)
    attempt(ledger, B, 1)
    ledger.end(B, 1, BROKEN, LATER)

    assert not (tmp_path / "trials" / B.name).exists()
    assert (tmp_path / "interrupted" / f"{B.name}__1" / "model-link/requests.jsonl").is_file()
    assert ledger.begin(B, 2, LATER) == tmp_path / "trials" / B.name


def test_the_tokens_and_time_of_every_attempt_are_in_the_table(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path, QUEUE)
    attempt(ledger, P0, 1)
    ledger.end(P0, 1, BROKEN, LATER)
    attempt(ledger, P0, 2)
    ledger.end(P0, 2, Stop("finished", "own end"), LATER)

    table = rows(tmp_path)
    assert list(table) == [f"{P0.name} 1", f"{P0.name} 2"]
    first = table[f"{P0.name} 1"]
    assert (first["task"], first["variant"], first["stop_reason"]) == ("spack__spack-52244", "p0", "infrastructure")
    assert first["seconds"] == "1200"
    # 2 frontier requests of 900 input, 9000 cached, 30 output and 20 reasoning; one of the subagent's
    assert (first["frontier_input"], first["frontier_cached_input"]) == ("1800", "18000")
    assert (first["frontier_total"], first["subagent_total"]) == ("19900", "540")
    assert first["requests_without_counts"] == "1"
    assert first["agent_ran"] == "True"


def relayed_only(tmp_path: Path, requests: list[tuple[str | None, str | None, tuple[int, int] | None]]) -> dict:
    """The table's row of a P0 attempt that left nothing but the relay's record: a chat request on Qwen for each
    (session, parent session, (prompt tokens, completion tokens)), the counts None for one cut off before them."""
    ledger = Ledger(tmp_path, QUEUE)
    folder = ledger.begin(P0, 1, NOON)
    (folder / "model-link").mkdir()
    lines = [{"endpoint": "chat/completions", "server": "qwen", "session": s, "parent_session": p}
             | ({"usage": {"prompt_tokens": u[0], "completion_tokens": u[1]}} if u else {})
             for s, p, u in requests]  # fmt: skip
    (folder / "model-link/requests.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
    ledger.end(P0, 1, BROKEN, LATER)
    return rows(tmp_path)[f"{P0.name} 1"]


def test_a_frontier_agent_on_qwen_is_told_from_its_subagents_by_their_parent_session(tmp_path: Path) -> None:
    # In the stand-in trials, both agents run on Qwen.
    row = relayed_only(tmp_path, [("root", None, (100, 10)), ("child", "root", (100, 10)),
                                  ("child", "root", (100, 10))])  # fmt: skip
    assert (row["frontier_total"], row["subagent_total"]) == ("110", "220")


def test_a_compaction_counts_for_the_agent_whose_session_it_is_in(tmp_path: Path) -> None:
    # A compaction request carries no parent session, even in a subagent's session (technical-notes.md, "Request
    # headers"): the session's other requests say whose it is.
    row = relayed_only(tmp_path, [("root", None, (100, 10)), ("child", "root", (200, 20)),
                                  ("child", None, (3000, 300)),  # the subagent's compaction
                                  ("root", None, (4000, 400))])  # the frontier agent's compaction  # fmt: skip
    assert (row["frontier_total"], row["subagent_total"]) == ("4510", "3520")
    assert (row["frontier_input"], row["subagent_input"]) == ("4100", "3200")


def test_a_request_cut_off_before_its_token_counts_still_says_whose_session_it_is(tmp_path: Path) -> None:
    row = relayed_only(tmp_path, [("root", None, (100, 10)), ("child", "root", None), ("child", None, (3000, 300))])
    assert (row["frontier_total"], row["subagent_total"], row["requests_without_counts"]) == ("110", "3300", "1")


def test_a_request_without_a_session_counts_by_its_own_parent_header(tmp_path: Path) -> None:
    row = relayed_only(tmp_path, [(None, None, (100, 10)), (None, "root", (200, 20))])
    assert (row["frontier_total"], row["subagent_total"]) == ("110", "220")


def test_an_attempt_that_failed_before_the_agent_ran_has_no_tokens(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path, QUEUE)
    ledger.begin(B, 1, NOON)
    ledger.end(B, 1, Stop("infrastructure", "EnvironmentStartTimeoutError: ..."), LATER)

    row = rows(tmp_path)[f"{B.name} 1"]
    assert (row["frontier_total"], row["agent_ran"]) == ("0", "False")


def test_a_later_job_knows_how_every_attempt_ended(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path, QUEUE)
    attempt(ledger, B, 1)
    ledger.end(B, 1, BROKEN, LATER)
    attempt(ledger, B, 2)
    ledger.end(B, 2, Stop("finished", "own end"), LATER)

    assert Ledger(tmp_path, QUEUE).earlier() == {B.name: [BROKEN, Stop("finished", "own end")]}


def test_what_still_ran_when_the_last_job_died_is_an_infrastructure_failure(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path, QUEUE)
    attempt(ledger, B, 1)
    ledger.end(B, 1, BROKEN, LATER)
    attempt(ledger, B, 2)  # never ended: the node died
    attempt(ledger, P0, 1)
    ledger.end(P0, 1, Stop("finished", "own end"), LATER)

    later = Ledger(tmp_path, QUEUE)
    swept = later.sweep()

    assert swept == [f"{B.name}__2"]
    assert later.earlier()[B.name] == [BROKEN, Stop("infrastructure", "the CPU job ended or died with it running")]
    assert later.earlier()[P0.name] == [Stop("finished", "own end")]
    row = rows(tmp_path)[f"{B.name} 2"]
    assert row["frontier_total"] == "19900"  # its tokens are kept


def test_an_attempt_whose_end_couldnt_be_recorded_is_recorded_when_the_next_begins(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path, QUEUE)
    attempt(ledger, B, 1)
    folder = ledger.begin(B, 2, LATER)

    assert [f.name for f in folder.iterdir()] == ["started.json"]  # it doesn't mix with the next
    row = rows(tmp_path)[f"{B.name} 1"]
    assert (row["stop_reason"], row["frontier_total"]) == ("infrastructure", "19900")
    assert (tmp_path / "interrupted" / f"{B.name}__1" / "model-link").is_dir()


def test_a_table_that_cant_be_written_doesnt_undo_what_is_recorded(tmp_path: Path) -> None:
    # The stop reason is on record by then: the trial must not run again.
    ledger = Ledger(tmp_path, QUEUE)
    attempt(ledger, B, 1)
    (tmp_path / "attempts.tsv").mkdir()  # nothing can be written there
    ledger.end(B, 1, Stop("finished", "own end"), LATER)

    assert Ledger(tmp_path, QUEUE).earlier() == {B.name: [Stop("finished", "own end")]}


def test_a_stop_reason_cut_off_by_a_crash_counts_as_none(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path, QUEUE)
    folder = attempt(ledger, B, 1)
    (folder / "stop.json").write_text('{"trial": "spack')

    later = Ledger(tmp_path, QUEUE)
    assert later.sweep() == [f"{B.name}__1"]
    assert later.earlier()[B.name] == [Stop("infrastructure", "the CPU job ended or died with it running")]


def test_a_crash_before_an_interrupted_attempt_was_moved_away_is_made_up_for(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path, QUEUE)
    attempt(ledger, B, 1)
    ledger.end(B, 1, BROKEN, LATER)
    (tmp_path / "interrupted" / f"{B.name}__1").rename(tmp_path / "trials" / B.name)

    later = Ledger(tmp_path, QUEUE)
    later.sweep()
    assert later.earlier() == {B.name: [BROKEN]}
    assert (tmp_path / "interrupted" / f"{B.name}__1").is_dir() and not (tmp_path / "trials" / B.name).exists()


def test_the_table_says_how_often_a_trials_limits_couldnt_be_checked(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path, QUEUE)
    folder = attempt(ledger, B, 1)
    (folder / "limits.json").write_text(json.dumps({"cap_hit": None, "failed_checks": 41}))
    ledger.end(B, 1, Stop("finished", "own end"), LATER)

    assert rows(tmp_path)[f"{B.name} 1"]["failed_limit_checks"] == "41"


def test_every_attempt_has_exactly_one_stop_reason(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path, QUEUE)
    for place in QUEUE:
        for number, stop in ((1, BROKEN), (2, Stop("cap hit", "output cap"))):
            attempt(ledger, place, number)
            ledger.end(place, number, stop, LATER)

    reasons = [r["stop_reason"] for r in rows(tmp_path).values()]
    assert sorted(reasons) == ["cap hit", "cap hit", "infrastructure", "infrastructure"]


def test_the_study_counts_the_stop_reasons_per_variant(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path, QUEUE)
    for place in QUEUE:
        for number, stop in ((1, BROKEN), (2, Stop("finished", "own end"))):
            attempt(ledger, place, number)
            ledger.end(place, number, stop, LATER)

    assert ledger.summary() == ["b: finished 1, infrastructure 1", "p0: finished 1, infrastructure 1"]
