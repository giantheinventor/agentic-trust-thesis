"""When no trial may start because a restart is near (run/window.py; ticket 21; decisions.md, "Two Slurm jobs"): no new
trial one maximum trial length before a planned restart of the model servers, or before the CPU job's own end. Slurm's
end time of each job goes in."""

from datetime import datetime, timedelta

from run.window import Window, parse_end

NOON = datetime(2026, 12, 8, 12, 0)
LONGEST = timedelta(hours=3)  # 9000 s of agent, and its start and grading


class Slurm:
    """What Slurm says: each job's end, as squeue prints it (None: Slurm doesn't answer)."""

    def __init__(self, **ends: str | None):
        self.ends = ends

    def __call__(self, job: str) -> str | None:
        return self.ends[f"job{job}"]


def window(**ends: str | None) -> Window:
    return Window(job_end=Slurm(**ends), own_job="20")


FAR = "2026-12-11T09:00:00"


def test_a_trial_that_ends_before_every_restart_may_start() -> None:
    assert window(job10="2026-12-08T15:06:00", job20=FAR).why_not(["10"], NOON, LONGEST) is None


def test_no_trial_starts_one_maximum_trial_length_before_the_servers_restart() -> None:
    # Slurm ends the server job 5 minutes before its limit (serve/server_jobs.py, EARLY_SIGNAL).
    why = window(job10="2026-12-08T15:04:00", job20=FAR).why_not(["10"], NOON, LONGEST)

    assert why is not None and "server job 10" in why and "14:59" in why


def test_no_trial_starts_one_maximum_trial_length_before_the_cpu_jobs_own_end() -> None:
    # The job gets 10 minutes before its end to copy the logs of what still runs.
    why = window(job10=FAR, job20="2026-12-08T15:09:00").why_not(["10"], NOON, LONGEST)

    assert why is not None and "this CPU job" in why
    assert window(job10=FAR, job20="2026-12-08T15:11:00").why_not(["10"], NOON, LONGEST) is None


def test_the_new_server_jobs_end_counts_once_it_serves() -> None:
    w = window(job10="2026-12-08T13:00:00", job11=FAR, job20=FAR)

    assert w.why_not(["10", "10"], NOON, LONGEST) is not None
    assert w.why_not(["11", "11"], NOON, LONGEST) is None


def test_both_servers_jobs_count_when_they_differ() -> None:
    w = window(job10=FAR, job11="2026-12-08T13:00:00", job20=FAR)

    assert "server job 11" in (w.why_not(["10", "11"], NOON, LONGEST) or "")


def test_while_slurm_doesnt_answer_the_last_end_it_gave_counts() -> None:
    slurm = Slurm(job10="2026-12-08T13:00:00", job20=FAR)
    w = Window(job_end=slurm, own_job="20")
    w.why_not(["10"], NOON, LONGEST)

    slurm.ends["job10"] = None
    assert "server job 10" in (w.why_not(["10"], NOON, LONGEST) or "")


def test_a_lowered_limit_counts_as_soon_as_slurm_says_so() -> None:
    slurm = Slurm(job10=FAR, job20=FAR)
    w = Window(job_end=slurm, own_job="20")
    assert w.why_not(["10"], NOON, LONGEST) is None

    slurm.ends["job10"] = "2026-12-08T14:00:00"  # a maintenance was announced (server_jobs.py)
    assert w.why_not(["10"], NOON, LONGEST) is not None


def test_without_any_end_known_the_start_waits() -> None:
    why = window(job10=None, job20=FAR).why_not(["10"], NOON, LONGEST)

    assert why is not None and "Slurm doesn't say" in why


def test_a_run_outside_a_slurm_job_has_no_end_of_its_own() -> None:
    assert Window(job_end=Slurm(job10=FAR), own_job=None).why_not(["10"], NOON, LONGEST) is None


def test_squeues_end_time() -> None:
    assert parse_end("2026-12-08T15:04:00\n") == datetime(2026, 12, 8, 15, 4)
    assert parse_end("N/A") is None
    assert parse_end("") is None
