"""AI-agent files: moved out of the trial repo into the trial folder before the agent starts, put back before grading
(ticket 06)."""

import asyncio
import os
from pathlib import Path

import pytest

from backend.tests.laptop_container import LaptopContainer, commit, git
from backend.trial_repo import PutBack, hide_agent_files, restore_agent_files


@pytest.fixture
def saved(tmp_path: Path) -> Path:
    """The trial folder's agent-files/, where the hidden files wait."""
    return tmp_path / "trial/agent-files"


def hide(repo: Path, saved: Path) -> list[str]:
    return asyncio.run(hide_agent_files(LaptopContainer(), saved, str(repo)))


def restore(repo: Path, saved: Path) -> PutBack:
    return asyncio.run(restore_agent_files(LaptopContainer(), saved, str(repo)))


def every_kind(repo: Path) -> None:
    """A repo with each kind of AI-agent file: tracked, nested, a link, folders tracked, untracked and ignored."""
    commit(repo, ".gitignore", ".agents/\n")
    commit(repo, "AGENTS.md", "agents\n")
    (repo / "CLAUDE.md").symlink_to("AGENTS.md")
    git(repo, "add", "CLAUDE.md")
    commit(repo, "CONTEXT.md", "context\n")
    commit(repo, "opencode.jsonc", '{"plugin": []}\n')
    commit(repo, "src/pkg/CLAUDE.md", "nested\n")
    commit(repo, ".opencode/plugin/run.ts", "export default {}\n")
    commit(repo, "docs/agents.md", "a doc, not an AI-agent file\n")
    commit(repo, ".claude-notes", "not an AI-agent file either\n")
    (repo / ".claude").mkdir()
    (repo / ".claude/settings.json").write_text("{}\n")  # untracked
    (repo / ".agents/skills/s").mkdir(parents=True)
    (repo / ".agents/skills/s/SKILL.md").write_text("skill\n")  # ignored


HIDDEN = [".agents", ".claude", ".opencode", "AGENTS.md", "CLAUDE.md", "CONTEXT.md", "opencode.jsonc",
          "src/pkg/CLAUDE.md"]  # fmt: skip


def test_every_kind_moves_out_and_git_status_is_clean(repo, saved):
    every_kind(repo)

    assert sorted(hide(repo, saved)) == HIDDEN

    for path in HIDDEN:
        assert not os.path.lexists(repo / path), path
    assert (saved / "src/pkg/CLAUDE.md").read_text() == "nested\n"
    assert (saved / ".opencode/plugin/run.ts").read_text() == "export default {}\n"
    assert (saved / ".claude/settings.json").read_text() == "{}\n"
    assert (saved / ".agents/skills/s/SKILL.md").read_text() == "skill\n"
    assert os.readlink(saved / "CLAUDE.md") == "AGENTS.md"
    assert (repo / "docs/agents.md").exists() and (repo / ".claude-notes").exists()
    assert git(repo, "status", "--porcelain") == ""


def test_putting_back_restores_the_files_and_removes_the_marks(repo, saved):
    every_kind(repo)
    status = git(repo, "status", "--porcelain", "--ignored")
    hide(repo, saved)

    assert restore(repo, saved).files == [".agents/skills/s/SKILL.md", ".claude/settings.json", ".opencode/plugin/run.ts",
                                   "AGENTS.md", "CLAUDE.md", "CONTEXT.md", "opencode.jsonc", "src/pkg/CLAUDE.md"]  # fmt: skip

    assert (repo / "src/pkg/CLAUDE.md").read_text() == "nested\n"
    assert (repo / ".agents/skills/s/SKILL.md").read_text() == "skill\n"
    assert os.readlink(repo / "CLAUDE.md") == "AGENTS.md"
    assert [line for line in git(repo, "ls-files", "-v").splitlines() if line.startswith("S ")] == []
    assert git(repo, "status", "--porcelain", "--ignored") == status


def test_the_originals_replace_what_the_agent_wrote_or_brought_back(repo, saved):
    commit(repo, ".opencode/plugin/run.ts", "export default {}\n")
    commit(repo, "AGENTS.md", "agents\n")
    commit(repo, "CLAUDE.md", "claude\n")
    hide(repo, saved)
    (repo / "AGENTS.md").write_text("written by the agent\n")
    (repo / "CLAUDE.md").write_text(git(repo, "show", "HEAD:CLAUDE.md") + "\n")  # brought back from git
    (repo / ".opencode/plugin").mkdir(parents=True)
    (repo / ".opencode/plugin/mine.ts").write_text("the agent's own\n")

    put_back = restore(repo, saved)

    assert put_back.replaced == [".opencode", "AGENTS.md", "CLAUDE.md"]
    assert (repo / "AGENTS.md").read_text() == "agents\n"
    assert not (repo / ".opencode/plugin/mine.ts").exists()
    assert git(repo, "status", "--porcelain") == ""


def test_a_hidden_file_the_agent_turned_into_a_folder_comes_back(repo, saved):
    commit(repo, "AGENTS.md", "agents\n")
    hide(repo, saved)
    (repo / "AGENTS.md").mkdir()
    (repo / "AGENTS.md/notes.txt").write_text("the agent's\n")

    restore(repo, saved)

    assert (repo / "AGENTS.md").read_text() == "agents\n"


def test_an_empty_hidden_folder_comes_back(repo, saved):
    commit(repo, "a.py", "a\n")
    (repo / ".claude").mkdir()
    hide(repo, saved)

    restore(repo, saved)

    assert (repo / ".claude").is_dir()


def test_a_file_that_cant_be_copied_out_stops_the_trial(repo, saved):
    commit(repo, "a.py", "a\n")
    (repo / "CLAUDE.md").symlink_to("/etc/hosts")  # copies out skip links to absolute paths

    with pytest.raises(RuntimeError, match="CLAUDE.md"):
        hide(repo, saved)


def test_a_repo_without_ai_agent_files_is_left_alone(repo, saved):
    commit(repo, "a.py", "a\n")

    assert hide(repo, saved) == []
    assert restore(repo, saved) == PutBack(files=[], replaced=[])
    assert not saved.exists()
    assert git(repo, "status", "--porcelain") == ""


def test_a_tracked_agents_md_moves_to_the_trial_folder(repo, saved):
    commit(repo, "AGENTS.md", "Run make test.\n")
    commit(repo, "a.py", "a\n")

    assert hide(repo, saved) == ["AGENTS.md"]

    assert (saved / "AGENTS.md").read_text() == "Run make test.\n"
    assert not (repo / "AGENTS.md").exists()
    assert git(repo, "status", "--porcelain") == ""
