"""The bundle in every command's environment (bundle/README.md; ticket 09).

Every command in a task container finds OpenCode and ripgrep from the read-only bundle first on PATH, and runs with
OpenCode's offline flags from bundle/offline.env, so OpenCode downloads nothing during a trial.
"""

from pathlib import Path

import pytest

from backend.enroot import with_bundle

OFFLINE_ENV = Path(__file__).resolve().parents[2] / "bundle" / "offline.env"
CONDA_ENV = {
    "PATH": "/opt/conda/envs/testbed/bin:/opt/conda/bin:/usr/bin:/bin",
    "CONDA_DEFAULT_ENV": "testbed",
    "HOME": "/root",
}


def test_bundle_programs_come_first_on_path_and_the_offline_flags_are_set() -> None:
    env = with_bundle(CONDA_ENV, OFFLINE_ENV.read_text())

    assert env["PATH"] == "/opt/bundle/bin:/opt/conda/envs/testbed/bin:/opt/conda/bin:/usr/bin:/bin"
    assert env["OPENCODE_DISABLE_MODELS_FETCH"] == "1"
    assert env["OPENCODE_DISABLE_LSP_DOWNLOAD"] == "1"
    assert env["OPENCODE_DISABLE_AUTOUPDATE"] == "1"
    assert env["npm_config_offline"] == "true"
    assert env["CONDA_DEFAULT_ENV"] == "testbed"


def test_every_command_raises_opencodes_own_output_cap_to_96000() -> None:
    # OpenCode 1.19.5 sends the smaller of the model's limit.output and OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX as
    # max_tokens, the variable being 32,000 unless set (provider/transform.ts). At 32,000, GLM was cut off on
    # vprusso__toqito-1538 at both efforts; at 64,000 it solved the task (ticket 14, jobs 3486251, 3486253, 3486637),
    # but two of the pilot's six toqito trials were still cut off there (ticket 24, job 3719991).
    env = with_bundle(CONDA_ENV, OFFLINE_ENV.read_text())

    assert env["OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX"] == "96000"


def test_comments_and_blank_lines_add_nothing() -> None:
    env = with_bundle({"PATH": "/usr/bin"}, "# a comment\n\nA_FLAG=1\n   \n# OTHER=2\n")

    assert env == {"PATH": "/opt/bundle/bin:/usr/bin", "A_FLAG": "1"}


@pytest.mark.parametrize(
    "line",
    ["OPENCODE_DISABLE_MODELS_FETCH = 1", "export A_FLAG=1", 'A_FLAG="1"', "A_FLAG", "=1", "PATH=/somewhere"],
)
def test_a_line_that_isnt_a_plain_flag_is_refused(line: str) -> None:
    # A typo here would leave OpenCode free to download; PATH is the backend's to set, not the file's.
    with pytest.raises(ValueError, match="offline.env"):
        with_bundle({"PATH": "/usr/bin"}, f"A_GOOD_FLAG=1\n{line}\n")
