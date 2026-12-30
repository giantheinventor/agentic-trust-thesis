"""Task check at setup: creating the backend for a task finds its image and checks its Dockerfile.

The backend runs each task from its pre-imported .sqsh image and uses nothing from the Dockerfile except FROM and
ENV _JAVA_OPTIONS="" (context/decisions.md, "Images"). So a Dockerfile with any other line, or a task with no image,
is refused before anything starts.
"""

from pathlib import Path

import pytest
from harbor.models.task.config import EnvironmentConfig
from harbor.models.trial.paths import TrialPaths

from backend.enroot import EnrootEnvironment

# A real task's Dockerfile (delgan__loguru-1451); all 110 have these lines, only FROM differs.
DOCKERFILE = """\
FROM swerebench/sweb.eval.x86_64.delgan_1776_loguru-1451:latest

ENV _JAVA_OPTIONS=""

ARG UV_URL=https://astral.sh/uv/0.7.13/install.sh
RUN (curl -fsSL "$UV_URL" 2>/dev/null || wget -qO- "$UV_URL") | UV_INSTALL_DIR=/usr/local/bin sh
RUN mkdir -p /logs
"""
TASK = "delgan__loguru-1451"


def backend_for(tmp_path: Path, dockerfile: str = DOCKERFILE, image: bool = True) -> EnrootEnvironment:
    env_dir = tmp_path / TASK / "environment"
    env_dir.mkdir(parents=True)
    (env_dir / "Dockerfile").write_text(dockerfile)
    images = tmp_path / "images"
    images.mkdir()
    if image:
        (images / f"{TASK}.sqsh").write_bytes(b"hsqs")
    return EnrootEnvironment(
        environment_dir=env_dir,
        environment_name=TASK,
        session_id=f"{TASK}__AbC1234__env",
        trial_paths=TrialPaths(tmp_path / "trial"),
        task_env_config=EnvironmentConfig(),
        images_dir=str(images),
    )


def test_a_swe_rebench_task_with_its_image_is_accepted(tmp_path: Path) -> None:
    backend = backend_for(tmp_path)

    assert backend.type() == "enroot"


def test_a_task_without_an_imported_image_is_refused(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match=f"{TASK}.sqsh"):
        backend_for(tmp_path, image=False)


def test_a_dockerfile_with_any_other_line_is_refused(tmp_path: Path) -> None:
    dockerfile = DOCKERFILE + "RUN pip install requests\n"

    with pytest.raises(ValueError, match="RUN pip install requests"):
        backend_for(tmp_path, dockerfile=dockerfile)
