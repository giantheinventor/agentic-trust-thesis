"""Finding trial folders, one rule for every caller: a folder whose result.json names its trial."""

from pathlib import Path

from trial_folder import INTERRUPTED, RESULT, STARTED, TRIALS, find_trial_folders
from trial_folder.tests.made import MadeFolder


def found(below: Path, interrupted: bool = False) -> list[str]:
    return [str(t.path.relative_to(below)) for t in find_trial_folders(below, interrupted).folders]


def test_a_harbor_run_job(tmp_path):
    """Harbor's job folder has a result.json of its own, without a trial's name; a saved return's result.json is the
    agent's. A trial that ended before its agent started has neither logs nor an agent folder, and counts."""
    job = tmp_path / "3491678/jobs/p2-trial"
    trial = MadeFolder(job, name="spack__spack-52244__fTzXrBp", variant="p2")
    trial.saved_return("call_1", "result.json", '{"status": "done", "trial_name": "the agent may write anything"}')
    trial.write()
    (job / RESULT).write_text('{"id": "3e1c", "started_at": "2026-12-01T20:55:00Z", "n_total_trials": 2}')
    (job / "pypa__build-1027__AbCdEfG").mkdir()
    (job / "pypa__build-1027__AbCdEfG" / RESULT).write_text('{"trial_name": "pypa__build-1027__AbCdEfG"}')
    assert found(tmp_path) == ["3491678/jobs/p2-trial/pypa__build-1027__AbCdEfG",
                               "3491678/jobs/p2-trial/spack__spack-52244__fTzXrBp"]  # fmt: skip


def test_a_study_job(tmp_path):
    """The study's folder: trials/ has the attempts that count, interrupted/ each infrastructure failure
    (run/ledger.py). An attempt still running has no result.json yet."""
    for parent, name in [(TRIALS, "spack__spack-52244__b"), (TRIALS, "spack__spack-52244__p0"),
                         (INTERRUPTED, "spack__spack-52244__p0__1")]:  # fmt: skip
        MadeFolder(tmp_path / "study" / parent, name=name).write()
    (tmp_path / "study" / TRIALS / "spack__spack-52244__p1").mkdir()
    (tmp_path / "study" / TRIALS / "spack__spack-52244__p1" / STARTED).write_text('{"attempt": 1}')
    assert found(tmp_path / "study") == ["trials/spack__spack-52244__b", "trials/spack__spack-52244__p0"]
    assert found(tmp_path / "study", interrupted=True) == ["interrupted/spack__spack-52244__p0__1",
                                                           "trials/spack__spack-52244__b",
                                                           "trials/spack__spack-52244__p0"]  # fmt: skip
    assert found(tmp_path / "study" / INTERRUPTED) == ["spack__spack-52244__p0__1"]  # asked for by its path


def test_an_interrupted_folder_outside_a_study_is_searched(tmp_path):
    MadeFolder(tmp_path / "jobs" / INTERRUPTED, name="spack__spack-52244__AbCdEfG").write()
    assert found(tmp_path) == ["jobs/interrupted/spack__spack-52244__AbCdEfG"]


def test_a_trial_folder_itself(tmp_path):
    folder = MadeFolder(tmp_path).write()
    assert [t.path for t in find_trial_folders(folder).folders] == [folder]


def test_a_result_that_cant_be_read_is_reported(tmp_path):
    """Cut off when the node died: a trial's or a job's, nobody can tell. A job's trials are still found, and none
    where the agents could write: a saved return may name a trial too."""
    job = tmp_path / "jobs/b-trial"
    trial = MadeFolder(job, name="spack__spack-52244__AbCdEfG")
    trial.file(RESULT, '{"task_name": "swe-rebench/spa')
    trial.saved_return("call_1", "result.json", '{"status": "done", "trial_name": "x"}')
    trial.file(Path("verifier/result.json"), {"trial_name": "y"})
    trial.write()
    MadeFolder(job, name="pypa__build-1027__AbCdEfG").write()
    (job / RESULT).write_text("")
    folders, unreadable = find_trial_folders(tmp_path)
    assert [t.name for t in folders] == ["pypa__build-1027__AbCdEfG"]
    assert unreadable == [job / RESULT, job / "spack__spack-52244__AbCdEfG" / RESULT]


def test_the_folders_found_have_their_result_read(tmp_path):
    MadeFolder(tmp_path).write()
    (trial,) = find_trial_folders(tmp_path).folders
    assert (trial.task, trial.variant, trial.reward) == ("spack__spack-52244", "b", 1.0)


def test_nothing_below_a_missing_folder(tmp_path):
    assert find_trial_folders(tmp_path / "gone") == ([], [])
