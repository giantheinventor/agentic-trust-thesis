"""What a trial changed about the mount of its bundle copy (backend/bundle_mount.py; ticket 29).

The lines are the kernel's own (/proc/<pid 1>/mountinfo), from a dry run with a stand-in for Enroot (unshare) in which
root inside did each of these things (2026-11-30, Linux 7.0).
"""

import pytest

from backend.bundle_mount import mount_changes

ROOT = "85 65 0:60 /data/trial / rw,nosuid,nodev,relatime - tmpfs tmpfs rw"
PROC = "90 85 0:66 / /proc rw,nosuid,nodev,noexec,relatime - proc proc rw"
BUNDLE = "101 85 0:65 /bundles/trial /opt/bundle ro,nosuid,nodev,relatime - tmpfs tmpfs rw"
RELAY = "102 85 0:65 /links/0123456789ab /run/at-relay ro,nosuid,nodev,relatime - tmpfs tmpfs rw"


def mountinfo(*lines: str) -> str:
    return "".join(f"{line}\n" for line in lines)


STARTED = mountinfo(ROOT, PROC, BUNDLE, RELAY)


def test_the_mount_as_it_was_at_the_start_is_no_change() -> None:
    assert mount_changes(STARTED, STARTED, "/opt/bundle") == []


WRITABLE = BUNDLE.replace(" ro,", " rw,")
OVER = "103 101 0:68 / /opt/bundle rw,relatime - tmpfs none rw,uid=1000,gid=1000"
OVER_A_FILE = "103 101 0:65 /data/trial/tmp/rg /opt/bundle/bin/rg rw,nosuid,nodev,relatime - tmpfs tmpfs rw"
OVER_THE_FOLDER_ABOVE = "103 85 0:68 / /opt rw,relatime - tmpfs none rw,uid=1000,gid=1000"
MOVED = BUNDLE.replace(" /opt/bundle ", " /mnt ")
ANEW = "117 85 0:65 /data/trial/tmp/bundle /opt/bundle ro,nosuid,nodev,relatime - tmpfs tmpfs rw"

CHANGES = {
    "taken away": (mountinfo(ROOT, PROC, RELAY), ["/opt/bundle: the mount of the trial's copy is gone"]),
    "moved away": (mountinfo(ROOT, PROC, MOVED, RELAY), ["/opt/bundle: the mount of the trial's copy is gone"]),
    "left writable": (
        mountinfo(ROOT, PROC, WRITABLE, RELAY),
        ["/opt/bundle: mounted ro,nosuid,nodev,relatime at the start, now rw,nosuid,nodev,relatime"],
    ),
    "covered": (mountinfo(ROOT, PROC, BUNDLE, RELAY, OVER), ["/opt/bundle: covered by another mount (tmpfs)"]),
    "one file covered": (
        mountinfo(ROOT, PROC, BUNDLE, RELAY, OVER_A_FILE),
        ["/opt/bundle/bin/rg: covered by another mount (tmpfs)"],
    ),
    "the folder above covered": (
        mountinfo(ROOT, PROC, BUNDLE, RELAY, OVER_THE_FOLDER_ABOVE),
        ["/opt: covered by another mount (tmpfs)"],
    ),
    "the whole container covered": (
        mountinfo(ROOT, PROC, BUNDLE, RELAY, "103 85 0:68 / / rw,relatime - tmpfs none rw"),
        ["/: covered by another mount (tmpfs)"],
    ),
    "replaced": (
        mountinfo(ROOT, PROC, ANEW, RELAY),
        ["/opt/bundle: the mount of the trial's copy is gone", "/opt/bundle: covered by another mount (tmpfs)"],
    ),
}


@pytest.mark.parametrize("case", CHANGES)
def test_a_changed_mount_is_named(case: str) -> None:
    now, expected = CHANGES[case]
    assert mount_changes(STARTED, now, "/opt/bundle") == expected


def test_a_mount_moved_over_the_bundle_s_is_named() -> None:
    relay_moved = RELAY.replace(" /run/at-relay ", " /opt/bundle ")
    assert mount_changes(STARTED, mountinfo(ROOT, PROC, BUNDLE, relay_moved), "/opt/bundle") == [
        "/opt/bundle: covered by another mount (tmpfs)"
    ]


def test_another_folder_mounted_under_the_same_number_is_named() -> None:
    """The kernel gives a new mount the lowest free number, so the one that was just taken away."""
    other = BUNDLE.replace(" /bundles/trial ", " /data/trial/tmp/bundle ")
    assert mount_changes(STARTED, mountinfo(ROOT, PROC, other, RELAY), "/opt/bundle") == [
        "/opt/bundle: the mount of the trial's copy is gone", "/opt/bundle: covered by another mount (tmpfs)"
    ]  # fmt: skip


OTHER_MOUNTS = {
    "a mount of the trial's own elsewhere": "103 85 0:68 / /mnt/data rw,relatime - tmpfs none rw",
    "a folder whose name only starts the same": "103 85 0:68 / /opt/bundle-other rw,relatime - tmpfs none rw",
    "one below the folder above": "103 85 0:68 / /opt/conda/pkgs rw,relatime - tmpfs none rw",
    "a path with a space in it": r"103 85 0:68 / /opt/a\040folder rw,relatime - tmpfs none rw",
}


@pytest.mark.parametrize("case", OTHER_MOUNTS)
def test_a_mount_that_isn_t_the_bundle_s_is_no_change(case: str) -> None:
    assert mount_changes(STARTED, STARTED + OTHER_MOUNTS[case] + "\n", "/opt/bundle") == []


def test_other_options_of_the_container_s_own_root_are_no_change() -> None:
    assert mount_changes(STARTED, STARTED.replace(" / rw,", " / ro,", 1), "/opt/bundle") == []


def test_the_fields_the_kernel_puts_in_for_shared_mounts_are_read_past() -> None:
    shared = BUNDLE.replace(" - tmpfs", " shared:5 master:1 - tmpfs")
    assert mount_changes(mountinfo(ROOT, shared), mountinfo(ROOT), "/opt/bundle") == [
        "/opt/bundle: the mount of the trial's copy is gone"
    ]


def test_a_start_without_the_mount_is_an_error() -> None:
    with pytest.raises(ValueError, match="/opt/bundle"):
        mount_changes(mountinfo(ROOT, PROC), STARTED, "/opt/bundle")
