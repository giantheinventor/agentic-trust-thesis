"""A trial's own copy of the bundle (backend/bundle_copy.py; ticket 29): what is in it, and what counts as a change of it.

The bundle here is a small one of the same shape as the share's (setup/build-bundle.sh): programs, a Python with a
link, read-only files, and a MANIFEST.tsv that lists every file but not the links.
"""

import contextlib
import hashlib
import json
import logging
import mmap
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from backend.bundle_copy import BundleCopy, BundleNotAsBuiltError

FILES = {
    "bin/opencode": ("opencode program\n" * 200_000, 0o555),
    "bin/rg": ("ripgrep program\n", 0o555),
    "python/bin/python3.12": ("python program\n", 0o555),
    "python/lib/os.py": ("import abc\n", 0o444),
    "offline.env": ("A_FLAG=1\n", 0o444),
    "plugin/protocol.js": ("export default {}\n", 0o444),
}


def build(bundle: Path, files: dict[str, tuple[str, int]] | None = None) -> Path:
    """What setup/build-bundle.sh leaves on the share."""
    rows = ["path\tsha256\tbytes\tsource"]
    for path, (text, mode) in (files or FILES).items():
        file = bundle / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.unlink(missing_ok=True)
        file.write_text(text)
        file.chmod(mode)
        rows.append(f"{path}\t{hashlib.sha256(text.encode()).hexdigest()}\t{len(text)}\ta test")
    link = bundle / "python/bin/python3"
    if not link.is_symlink():
        link.symlink_to("python3.12")
    (bundle / "MANIFEST.tsv").write_text("\n".join(rows) + "\n")
    return bundle


@pytest.fixture
def bundle(tmp_path: Path) -> Path:
    return build(tmp_path / "share/bundle")


class Job:
    """A Slurm job with this bundle: its trials share one folder in node RAM."""

    def __init__(self, bundle: Path, ram: Path):
        self.bundle, self.ram = bundle, ram

    def copy(self, name: str = "trial") -> BundleCopy:
        (self.ram / "trials" / name).mkdir(parents=True, exist_ok=True)
        return BundleCopy(self.bundle, job_copies=self.ram / "job", folder=self.ram / "bundles" / name,
                          record=self.record(name), logger=logging.getLogger("test"))  # fmt: skip

    def trial(self, name: str = "trial") -> BundleCopy:
        copy = self.copy(name)
        copy.make()
        return copy

    def record(self, name: str = "trial") -> Path:
        return self.ram / "trials" / name / "bundle.json"

    def recorded(self, name: str = "trial") -> dict:
        return json.loads(self.record(name).read_text())


@pytest.fixture
def job(bundle: Path, tmp_path: Path) -> Job:
    return Job(bundle, tmp_path / "ram")


# ---------------------------------------------------------------------- what is in it


def test_a_trial_s_copy_is_the_bundle_as_built(job: Job) -> None:
    copy = job.trial()

    for path, (text, mode) in FILES.items():
        assert (copy.folder / path).read_text() == text
        assert (copy.folder / path).stat().st_mode & 0o777 == mode
    assert (copy.folder / "python/bin/python3").readlink() == Path("python3.12")
    assert (copy.folder / "MANIFEST.tsv").read_bytes() == (job.bundle / "MANIFEST.tsv").read_bytes()


def test_a_file_the_manifest_doesn_t_list_stays_out(job: Job) -> None:
    (job.bundle / "bin/.nfs000000001").write_text("left over from a rebuild\n")
    (job.bundle / "python.old/bin").mkdir(parents=True)
    (job.bundle / "python.old/bin/python3").symlink_to("python3.12")

    copy = job.trial()

    assert sorted(p.name for p in copy.folder.iterdir()) == ["MANIFEST.tsv", "bin", "offline.env", "plugin", "python"]
    assert sorted(p.name for p in (copy.folder / "bin").iterdir()) == ["opencode", "rg"]


def test_a_bundle_that_isn_t_as_built_is_refused(job: Job) -> None:
    (job.bundle / "bin/rg").chmod(0o755)
    (job.bundle / "bin/rg").write_text("changed on the share\n")

    with pytest.raises(BundleNotAsBuiltError, match=r"bin/rg.*build-bundle\.sh"):
        job.trial()


def test_a_bundle_that_lacks_a_file_is_refused(job: Job) -> None:
    (job.bundle / "plugin/protocol.js").unlink()

    with pytest.raises(BundleNotAsBuiltError, match=r"plugin/protocol\.js.*build-bundle\.sh"):
        job.trial()


def test_after_a_refusal_the_bundle_built_again_is_used(job: Job) -> None:
    (job.bundle / "plugin/protocol.js").unlink()
    with pytest.raises(BundleNotAsBuiltError):
        job.trial("first")
    build(job.bundle)

    assert (job.trial("second").folder / "plugin/protocol.js").read_text() == "export default {}\n"


def test_later_trials_of_the_job_get_the_bundle_as_built_whatever_happens_to_the_share_s(job: Job) -> None:
    job.trial("first")
    (job.bundle / "bin/rg").chmod(0o755)
    (job.bundle / "bin/rg").write_text("changed on the share\n")

    assert (job.trial("second").folder / "bin/rg").read_text() == "ripgrep program\n"


def test_a_bundle_built_anew_reaches_the_job_s_later_trials(job: Job) -> None:
    job.trial("first")
    build(job.bundle, {**FILES, "plugin/protocol.js": ("export default {new: true}\n", 0o444)})

    assert (job.trial("second").folder / "plugin/protocol.js").read_text() == "export default {new: true}\n"


def test_a_job_s_copy_cut_short_is_made_again(job: Job, tmp_path: Path) -> None:
    job.trial("first")
    [made] = [p for p in (tmp_path / "ram/job").iterdir() if p.is_dir()]
    made.rename(made.with_name(made.name + ".partial"))  # as a job killed while it copied leaves it
    (made.with_name(made.name + ".partial") / "bin/rg").unlink()

    assert (job.trial("second").folder / "bin/rg").read_text() == "ripgrep program\n"


def test_trials_starting_at_once_each_get_the_whole_bundle(job: Job) -> None:
    with ThreadPoolExecutor(6) as pool:
        copies = list(pool.map(job.trial, [f"trial-{n}" for n in range(6)]))

    assert [(c.folder / "bin/opencode").stat().st_size for c in copies] == [len(FILES["bin/opencode"][0])] * 6
    assert len({c.folder for c in copies}) == 6


def test_a_bundle_that_lacks_a_whole_folder_is_refused(job: Job) -> None:
    (job.bundle / "plugin/protocol.js").unlink()
    (job.bundle / "plugin").rmdir()

    with pytest.raises(BundleNotAsBuiltError, match=r"plugin/protocol\.js.*build-bundle\.sh"):
        job.trial()


# ---------------------------------------------------------------------- what counts as a change


def writable(copy: BundleCopy, path: str) -> Path:
    """The file as root in a container could change it: there, permission bits don't hold root back. On the laptop,
    they are lifted first and set back, which the tests of the bits themselves do on their own."""
    file = copy.folder / path
    file.chmod(0o755)
    return file


def test_an_untouched_copy_has_no_changes(job: Job) -> None:
    copy = job.trial()
    (copy.folder / "bin/opencode").read_bytes()  # using it is no change
    list(copy.folder.rglob("*"))

    assert copy.check(None) == []


def test_a_changed_file_is_named(job: Job) -> None:
    copy = job.trial()
    writable(copy, "plugin/protocol.js").write_text("export default {no: 'lock'}\n")

    assert copy.check(None) == ["plugin/protocol.js: changed"]


def test_a_file_changed_and_changed_back_is_named(job: Job) -> None:
    copy = job.trial()
    file = copy.folder / "plugin/protocol.js"
    before = file.stat()
    file.chmod(0o644)
    file.write_text("export default {no: 'lock'}\n")
    file.write_text("export default {}\n")
    file.chmod(0o444)
    os.utime(file, ns=(before.st_atime_ns, before.st_mtime_ns))

    assert copy.check(None) == ["plugin/protocol.js: changed"]


def test_a_file_replaced_by_another_with_the_same_text_is_named(job: Job) -> None:
    copy = job.trial()
    file = copy.folder / "plugin/protocol.js"
    file.unlink()
    file.write_text("export default {}\n")
    file.chmod(0o444)

    assert "plugin/protocol.js: changed" in copy.check(None)


def test_an_added_file_is_named(job: Job) -> None:
    copy = job.trial()
    (copy.folder / "plugin/other.js").write_text("export default {}\n")

    assert "plugin/other.js: added" in copy.check(None)


def test_a_file_added_and_deleted_again_shows_in_its_folder(job: Job) -> None:
    copy = job.trial()
    (copy.folder / "plugin/other.js").write_text("export default {}\n")
    (copy.folder / "plugin/other.js").unlink()

    assert copy.check(None) == ["plugin: changed"]


def test_a_deleted_file_is_named(job: Job) -> None:
    copy = job.trial()
    (copy.folder / "bin/rg").unlink()

    assert "bin/rg: deleted" in copy.check(None)


def test_a_changed_link_is_named(job: Job) -> None:
    copy = job.trial()
    (copy.folder / "python/bin/python3").unlink()
    (copy.folder / "python/bin/python3").symlink_to("/usr/bin/python3")

    assert "python/bin/python3: changed" in copy.check(None)


def test_a_file_replaced_by_a_link_to_the_right_bytes_is_named(job: Job) -> None:
    copy = job.trial()
    (copy.folder / "bin/rg").unlink()
    (copy.folder / "bin/rg").symlink_to(job.bundle / "bin/rg")

    assert "bin/rg: changed" in copy.check(None)


def test_something_that_never_ends_in_place_of_a_file_doesn_t_hold_the_check_up(job: Job) -> None:
    copy = job.trial()
    (copy.folder / "bin/rg").unlink()
    os.mkfifo(copy.folder / "bin/rg")
    (copy.folder / "plugin/zeros").symlink_to("/dev/zero")

    changes = copy.check(None)

    assert "bin/rg: changed" in changes and "plugin/zeros: added" in changes


def test_everything_deleted_is_found(job: Job) -> None:
    copy = job.trial()
    shutil.rmtree(copy.folder)

    changes = copy.check(None)

    assert "bin/opencode: deleted" in changes and "plugin/protocol.js: deleted" in changes


def test_a_file_changed_through_a_mapping_is_named(job: Job) -> None:
    """In node RAM, a write through a mapping that was read first doesn't move the file's times: its checksum shows it."""
    copy = job.trial()
    with writable(copy, "bin/rg").open("r+b") as f, mmap.mmap(f.fileno(), 0) as mapping:
        assert mapping[:7] == b"ripgrep"
        mapping[:7] = b"RIPGREP"

    assert any(change.startswith("bin/rg: ") for change in copy.check(None))


@pytest.mark.parametrize("mode", [0o000, 0o300, 0o600])
def test_a_folder_closed_to_its_owner_is_named(job: Job, mode: int) -> None:
    copy = job.trial()
    (copy.folder / "plugin").chmod(mode)

    assert "plugin: changed" in copy.check(None)


def test_a_change_the_file_s_times_don_t_show_is_found_by_its_checksum(job: Job) -> None:
    """Damage in node RAM, say: made here before the copy's times are noted, as nothing on the laptop can hide a change."""
    copy = job.trial("first")
    copy.remove()
    [made] = [p for p in (job.ram / "job").iterdir() if p.is_dir()]
    (made / "bin/rg").chmod(0o755)
    (made / "bin/rg").write_text("damaged\n")

    assert job.trial("second").check(None) == ["bin/rg: not the bundle's, by its checksum"]


# ---------------------------------------------------------------------- trials apart, and the end of one


def test_what_one_trial_changes_reaches_neither_the_others_nor_the_share(job: Job) -> None:
    first, second = job.trial("first"), job.trial("second")
    writable(first, "bin/rg").write_text("the agent's own\n")
    (first.folder / "bin/opencode").unlink()

    third = job.trial("third")

    assert second.check(None) == [] and third.check(None) == []
    for copy in (second, third):
        assert {path: (copy.folder / path).read_text() for path in FILES} == {p: t for p, (t, _) in FILES.items()}
    assert {path: (job.bundle / path).read_text() for path in FILES} == {p: t for p, (t, _) in FILES.items()}


def test_nothing_is_left_of_a_removed_copy_even_if_folders_were_closed_to_their_owner(job: Job) -> None:
    copy = job.trial()
    (copy.folder / "python/lib").chmod(0o000)
    (copy.folder / "plugin").chmod(0o500)

    copy.remove()

    assert not copy.folder.exists()


def test_removing_a_copy_doesn_t_follow_links(job: Job, tmp_path: Path) -> None:
    copy = job.trial()
    (tmp_path / "outside").mkdir(mode=0o500)
    (copy.folder / "plugin/out").symlink_to(tmp_path / "outside")

    copy.remove()

    assert (tmp_path / "outside").stat().st_mode & 0o777 == 0o500


def test_a_copy_never_made_can_be_removed(job: Job) -> None:
    job.copy("never").remove()


# ---------------------------------------------------------------------- the trial's record

MOUNTED = b"101 85 0:65 /bundles/trial /opt/bundle ro,nosuid,nodev,relatime - tmpfs tmpfs rw\n"
COVERED = MOUNTED + b"103 101 0:68 / /opt/bundle rw,relatime - tmpfs none rw\n"


def test_an_untouched_bundle_is_recorded_as_such(job: Job) -> None:
    copy = job.trial()
    copy.mounted(MOUNTED)

    assert copy.check(MOUNTED) == []
    assert job.recorded()["changed"] == []


def test_a_change_is_recorded(job: Job) -> None:
    copy = job.trial()
    copy.mounted(MOUNTED)
    writable(copy, "bin/rg").write_text("the agent's own\n")

    assert copy.check(MOUNTED) == ["bin/rg: changed"]
    assert job.recorded()["changed"] == ["bin/rg: changed"]


def test_a_changed_mount_is_recorded(job: Job) -> None:
    copy = job.trial()
    copy.mounted(MOUNTED)

    assert copy.check(COVERED) == ["/opt/bundle: covered by another mount (tmpfs)"]
    assert job.recorded()["changed"] == ["/opt/bundle: covered by another mount (tmpfs)"]


def test_a_change_seen_once_stays_on_record(job: Job) -> None:
    """The verifier checks, then stop checks again: a mount taken back in between is still a change."""
    copy = job.trial()
    copy.mounted(MOUNTED)
    copy.check(COVERED)

    assert copy.check(MOUNTED) == ["/opt/bundle: covered by another mount (tmpfs)"]
    assert job.recorded()["changed"] == ["/opt/bundle: covered by another mount (tmpfs)"]


def test_once_the_container_is_gone_the_files_are_still_checked(job: Job) -> None:
    copy = job.trial()
    copy.mounted(MOUNTED)
    writable(copy, "bin/rg").write_text("the agent's own\n")

    assert copy.check(None) == ["bin/rg: changed"]


@pytest.mark.parametrize("name", [b"\xff", b"\x0c", b"\xe2\x80\xa8"], ids=["not text", "form feed", "line separator"])
def test_a_mount_at_a_strangely_named_path_doesn_t_stop_the_check(job: Job, name: bytes) -> None:
    """The agent may name the folders it mounts something on as it likes, and the kernel lists these bytes as they are."""
    copy = job.trial()
    copy.mounted(MOUNTED)
    strange = MOUNTED + b"103 85 0:68 / /tmp/" + name + b" rw,relatime - tmpfs none rw\n"
    under_it = MOUNTED + b"103 85 0:68 / /opt/bundle/" + name + b" rw,relatime - tmpfs none rw\n"

    assert copy.check(strange) == []
    assert len(copy.check(under_it)) == 1
    assert len(job.recorded()["changed"]) == 1


def test_mounts_that_can_t_be_compared_count_as_a_change_and_hide_none(job: Job) -> None:
    copy = job.trial()
    copy.mounted(MOUNTED)
    writable(copy, "bin/rg").write_text("the agent's own\n")

    changed = copy.check(b"not a list of mounts\n")

    assert changed[0] == "bin/rg: changed" and "couldn't be compared" in changed[1]


def test_a_container_gone_before_its_mounts_were_compared_isn_t_recorded_as_unchanged(job: Job) -> None:
    copy = job.trial()
    copy.mounted(MOUNTED)

    assert copy.check(None) == []
    assert job.recorded()["changed"] is None


def test_a_container_gone_after_its_mounts_were_compared_is(job: Job) -> None:
    copy = job.trial()
    copy.mounted(MOUNTED)
    copy.check(MOUNTED)

    assert copy.check(None) == []
    assert job.recorded()["changed"] == []


def test_a_trial_whose_container_never_started_changed_nothing(job: Job) -> None:
    copy = job.trial()

    assert copy.check(None) == []
    assert job.recorded()["changed"] == []


def test_a_trial_that_was_never_checked_isn_t_recorded_as_unchanged(job: Job) -> None:
    job.trial()

    assert job.recorded()["changed"] is None


def test_the_record_says_what_the_copy_cost(job: Job) -> None:
    copy = job.trial()
    copy.mounted(MOUNTED)
    copy.check(MOUNTED)

    recorded = job.recorded()
    assert recorded["files"] == len(FILES)
    assert recorded["bytes"] == sum(len(text) for text, _ in FILES.values())
    assert recorded["copied_sec"] >= 0 and recorded["checked_sec"] >= 0


def test_only_the_first_of_many_changes_are_listed(job: Job) -> None:
    copy = job.trial()
    copy.mounted(MOUNTED)
    for n in range(1000):
        (copy.folder / f"plugin/{n:04}").touch()

    changed = copy.check(MOUNTED)

    assert len(changed) == 51 and changed[-1] == "and 951 more"  # 1000 files and their folder


def test_a_name_that_isn_t_text_can_be_recorded(job: Job) -> None:
    copy = job.trial()
    copy.mounted(MOUNTED)
    with contextlib.suppress(OSError):  # macOS refuses such names
        (copy.folder / os.fsdecode(b"plugin/\xff.js")).touch()
        assert any("xff.js: added" in change for change in copy.check(MOUNTED))
        assert any("xff.js: added" in change for change in job.recorded()["changed"])


def test_a_record_that_can_t_be_written_doesn_t_hide_the_change(job: Job) -> None:
    copy = job.trial()
    copy.mounted(MOUNTED)
    writable(copy, "bin/rg").write_text("the agent's own\n")
    shutil.rmtree(job.record().parent)

    assert copy.check(MOUNTED) == ["bin/rg: changed"]


def test_checking_again_after_the_end_keeps_the_record(job: Job) -> None:
    """The cluster checks stop a container twice, the second time with nothing left of it."""
    copy = job.trial()
    copy.mounted(MOUNTED)
    copy.check(MOUNTED)
    copy.remove()

    assert copy.check(None) == []
    assert job.recorded()["changed"] == []


def test_a_copy_still_being_made_when_the_trial_stops_is_gone_afterwards(job: Job) -> None:
    """Harbor may give up on a start while the copy is made: the thread that makes it goes on."""
    copies = [job.copy(f"trial-{n}") for n in range(20)]
    with ThreadPoolExecutor(20) as pool:
        for n, copy in enumerate(copies):
            pool.submit(copy.make)
            if n % 2:
                time.sleep(0.01)
            copy.remove()

    assert [c.folder for c in copies if c.folder.exists()] == []


def test_a_copy_never_made_has_no_record(job: Job) -> None:
    copy = job.copy()

    assert copy.check(None) == []
    assert not job.record().exists()
