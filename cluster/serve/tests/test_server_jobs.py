"""The study's server jobs (serve/server_jobs.py; ticket 13): one running, one queued after it, and every time limit
ending before the next maintenance in the reservation list.

The planner gets what Slurm prints (squeue, scontrol show reservation, sinfo) and returns what to submit or change, so
these tests feed it text as the cluster prints it.
"""

from datetime import datetime, timedelta
from pathlib import Path

from serve.server_jobs import (
    Maintenance,
    ServerJob,
    gpu_nodes,
    lower_command,
    maintenance_on,
    parse_squeue,
    plan,
    reaches_into,
    sbatch_command,
)

RTX_NODES = {"gx31", "gx32", "gx33", "gx35"}
NOW = datetime(2026, 11, 24, 15, 0)
WEEK = timedelta(days=7)

# scontrol show reservation --oneliner, one line per reservation
RESERVATIONS = (
    "ReservationName=another-group StartTime=2026-08-25T00:00:00 EndTime=2026-12-23T00:00:00 Duration=120-00:00:00 "
    "Nodes=n[01-02] NodeCnt=2 CoreCnt=64 Features=(null) PartitionName=(null) Flags=SPEC_NODES TRES=cpu=64 "
    "Users=(null) Groups=(null) Accounts=another Licenses=(null) State=ACTIVE BurstBuffer=(null) MaxStartDelay=(null)\n"
    "ReservationName=cluster-maint StartTime=2026-12-01T08:00:00 EndTime=2026-12-01T18:00:00 Duration=10:00:00 "
    "Nodes=cx[01-08,12-32,42],gx[01-05,07-13,15,17,22,24-29,31-33,35],ga[01-03] NodeCnt=60 CoreCnt=9000 "
    "Features=(null) PartitionName=(null) Flags=MAINT,IGNORE_JOBS,SPEC_NODES TRES=cpu=9000 Users=root "
    "Groups=(null) Accounts=(null) Licenses=(null) State=INACTIVE BurstBuffer=(null) MaxStartDelay=(null)\n"
    "ReservationName=gx24-maint StartTime=2026-11-26T09:00:00 EndTime=2026-11-26T12:00:00 Duration=03:00:00 "
    "Nodes=gx24 NodeCnt=1 CoreCnt=224 Features=(null) PartitionName=(null) Flags=MAINT,SPEC_NODES TRES=cpu=224 "
    "Users=root Groups=(null) Accounts=(null) Licenses=(null) State=INACTIVE BurstBuffer=(null) MaxStartDelay=(null)\n"
)


def test_only_maintenance_on_the_rtx_nodes_counts() -> None:
    windows, ignored = maintenance_on(RESERVATIONS, RTX_NODES)

    assert [(w.name, w.start, w.end) for w in windows] == [
        ("cluster-maint", datetime(2026, 12, 1, 8), datetime(2026, 12, 1, 18))
    ]
    assert sorted(ignored) == ["another-group", "gx24-maint"]
    assert "not maintenance" in ignored["another-group"]
    assert "gx24" in ignored["gx24-maint"]


def test_no_reservations_means_no_maintenance() -> None:
    assert maintenance_on("No reservations in the system\n", RTX_NODES) == ([], {})


def test_a_maintenance_reservation_for_all_nodes_counts() -> None:
    text = (
        "ReservationName=Maintenance StartTime=2026-12-03T07:00:00 EndTime=2026-12-03T19:00:00 Duration=12:00:00 "
        "Nodes=ALL NodeCnt=80 Flags=MAINT,ALL_NODES State=INACTIVE\n"
    )
    windows, _ = maintenance_on(text, RTX_NODES)

    assert [w.name for w in windows] == ["Maintenance"]
    assert windows[0].end - windows[0].start == timedelta(hours=12)


def test_with_no_server_job_one_starts_now_and_the_next_weeks_waits_for_it() -> None:
    steps = plan([], [], NOW)

    assert [(s.job, s.start, s.limit) for s in steps] == [(None, NOW, WEEK), (None, NOW + WEEK, WEEK)]


MAINT = Maintenance("cluster-maint", datetime(2026, 12, 1, 8), datetime(2026, 12, 1, 18))


def test_a_job_ends_an_hour_before_the_maintenance_and_the_next_one_starts_after_it() -> None:
    steps = plan([], [MAINT], NOW)

    assert [(s.start, s.start + s.limit) for s in steps] == [
        (NOW, datetime(2026, 12, 1, 7)),
        (datetime(2026, 12, 1, 18), datetime(2026, 12, 8, 18)),
    ]


def test_a_maintenance_less_than_a_day_away_makes_the_first_job_wait_until_its_over() -> None:
    soon = Maintenance("soon", NOW + timedelta(hours=12), NOW + timedelta(hours=20))

    steps = plan([], [soon], NOW)

    assert (steps[0].start, steps[0].limit) == (soon.end, WEEK)


# /usr/bin/squeue -h -u $USER -n at-serve -t PENDING,RUNNING,CONFIGURING -o "%i|%T|%S|%l"
SQUEUE_OUTPUT = "3451901|PENDING|N/A|7-00:00:00\n3451900|RUNNING|2026-11-24T14:00:00|7-00:00:00\n"


def test_squeue_lines_become_the_server_jobs_in_the_order_they_were_submitted() -> None:
    assert parse_squeue(SQUEUE_OUTPUT) == [
        ServerJob("3451900", "RUNNING", datetime(2026, 11, 24, 14), WEEK),
        ServerJob("3451901", "PENDING", None, WEEK),
    ]


def test_slurms_time_limit_formats() -> None:
    limits = [j.limit for j in parse_squeue("1|PENDING|N/A|25:00\n2|PENDING|N/A|1:00:00\n3|PENDING|N/A|2-12:00:00\n")]

    assert limits == [timedelta(minutes=25), timedelta(hours=1), timedelta(days=2, hours=12)]


def test_a_running_job_that_would_reach_into_a_maintenance_gets_a_lower_limit() -> None:
    running = ServerJob("3451900", "RUNNING", datetime(2026, 11, 24, 14), WEEK)

    steps = plan([running], [MAINT], NOW)

    assert [(s.job, s.start, s.start + s.limit, s.current_limit) for s in steps] == [
        ("3451900", running.start, datetime(2026, 12, 1, 7), WEEK),
        (None, datetime(2026, 12, 1, 18), datetime(2026, 12, 8, 18), None),
    ]


def test_with_next_weeks_job_already_queued_nothing_is_submitted_but_its_limit_can_drop() -> None:
    running = ServerJob("3451900", "RUNNING", datetime(2026, 11, 24, 14), WEEK)
    queued = ServerJob("3451901", "PENDING", None, WEEK)
    later = Maintenance("later", datetime(2026, 12, 5, 8), datetime(2026, 12, 5, 18))

    steps = plan([running, queued], [later], NOW)

    assert [(s.job, s.start, s.start + s.limit, s.current_limit) for s in steps] == [
        ("3451900", running.start, datetime(2026, 12, 1, 14), WEEK),
        ("3451901", datetime(2026, 12, 1, 14), datetime(2026, 12, 5, 7), WEEK),
    ]


def test_next_weeks_job_is_submitted_after_the_one_before_it_with_job_end_mail_and_an_early_signal() -> None:
    command = sbatch_command(
        timedelta(days=6, hours=16), "3451900", name="at-serve", serve_sh=Path("/home/u/agentic-trust/serve/serve.sh"),
        output_dir=Path("/home/u/job-output"),
    )  # fmt: skip

    assert command == [
        "sbatch", "--parsable", "-A", "sci-group-swe-bench", "-p", "pot-hpi-gpu-batch", "-N", "1",
        "--gpus=rtx_pro_6000:5", "-c", "12", "--mem=480G", "--time=6-16:00:00", "-J", "at-serve",
        "-o", "/home/u/job-output/at-serve-%j.txt", "--mail-type=END,FAIL",
        "--mail-user=you@example.com", "--signal=B:USR1@300", "--dependency=afterany:3451900",
        "--wrap", "exec bash /home/u/agentic-trust/serve/serve.sh",
    ]  # fmt: skip


def test_the_first_job_waits_for_nothing() -> None:
    command = sbatch_command(WEEK, None, name="at-serve", serve_sh=Path("/s.sh"), output_dir=Path("/o"))

    assert "--time=7-00:00:00" in command
    assert not [c for c in command if c.startswith("--dependency")]


def test_a_limit_is_lowered_with_scontrol() -> None:
    assert lower_command("3451900", timedelta(days=6, hours=17, minutes=5)) == [
        "scontrol", "update", "JobId=3451900", "TimeLimit=6-17:05:00"
    ]  # fmt: skip


def test_the_nodes_a_server_job_can_get_are_the_partitions_rtx_pro_6000_nodes() -> None:
    # /usr/bin/sinfo -h -N -p pot-hpi-gpu-batch -o "%N %G"
    sinfo = (
        "gx01 gpu:a100:4(S:0-1)\ngx24 gpu:b200:8(S:0-1)\ngx31 gpu:rtx_pro_6000:8(S:0-1)\n"
        "gx32 gpu:rtx_pro_6000:8(S:0-1)\ngx33 gpu:rtx_pro_6000:8(S:0-1)\ngx35 gpu:rtx_pro_6000:8(S:0-1)\n"
    )

    assert gpu_nodes(sinfo, "rtx_pro_6000") == RTX_NODES


def test_a_job_reaches_into_a_maintenance_if_its_time_overlaps_it() -> None:
    assert reaches_into(NOW, datetime(2026, 12, 1, 14), [MAINT]) == MAINT
    assert reaches_into(NOW, datetime(2026, 12, 1, 8), [MAINT]) is None  # ends as it starts
    assert reaches_into(datetime(2026, 12, 1, 18), datetime(2026, 12, 8, 18), [MAINT]) is None
