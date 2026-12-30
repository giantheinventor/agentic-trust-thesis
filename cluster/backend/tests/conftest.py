import shutil
from pathlib import Path

import pytest

from backend.tests.laptop_container import isolate_git, new_repo
from backend.tests.model_fakes import short_dir


@pytest.fixture
def repo(tmp_path: Path, monkeypatch) -> Path:
    """An empty git repo standing in for a task's /testbed, with the laptop's own git config kept out."""
    isolate_git(monkeypatch)
    return new_repo(tmp_path / "testbed")


@pytest.fixture
def folder():
    """A temp folder with a short path, for socket files (model_fakes.short_dir), deleted afterwards."""
    path = short_dir()
    yield path
    shutil.rmtree(path, ignore_errors=True)
