"""The mount of a trial's bundle copy in its container, and what a trial changed about it (ticket 29; backend/bundle_copy.py).

Root in the container can take the mount away, and mount something else over it. Both show in the kernel's list of the
container's mounts, /proc/<pid 1>/mountinfo, which the backend reads on the node.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Mount:
    device: str  # the file system's number, "major:minor"
    root: str  # the folder of the file system that is mounted
    point: str  # where
    options: str
    kind: str  # the file system's, such as tmpfs

    def same(self, other: "Mount | None") -> bool:
        """Whether the same is mounted at the same place, with whatever options."""
        return other is not None and (self.device, self.root, self.point) == (other.device, other.root, other.point)


def mounts(mountinfo: str) -> dict[str, Mount]:
    """The mounts by the kernel's number for them, which a later mount gets again once it's free. After the options come
    any number of optional fields, then " - " and the file system's kind. In a path, spaces and line ends are written as
    \\040 and \\012 (man 5 proc_pid_mountinfo); anything else the agent names a folder stays as it is."""
    found = {}
    for line in filter(None, mountinfo.split("\n")):
        fields = line.split(" ")
        kind = fields[fields.index("-", 6) + 1]
        found[fields[0]] = Mount(device=fields[2], root=fields[3], point=fields[4], options=fields[5], kind=kind)
    return found


def mount_changes(before: str, now: str, point: str) -> list[str]:
    """What differs, between the two texts of /proc/<pid 1>/mountinfo, about the mount at point and whatever is mounted
    over it: there, above it, or on a path in it. Raises ValueError or IndexError if they aren't such texts."""
    started, current = mounts(before), mounts(now)
    if not any(mount.point == point for mount in started.values()):
        raise ValueError(f"nothing was mounted at {point} at the start")
    found = []
    for number, mount in started.items():
        later = current.get(number)
        if mount.point == "/" or not _decides(mount.point, point):
            continue
        if not mount.same(later):
            found.append(f"{mount.point}: the mount of the trial's copy is gone")
        elif later is not None and later.options != mount.options:
            found.append(f"{mount.point}: mounted {mount.options} at the start, now {later.options}")
    for number, mount in current.items():
        if _decides(mount.point, point) and not mount.same(started.get(number)):
            found.append(f"{mount.point}: covered by another mount ({mount.kind})")
    return found


def _decides(mounted: str, point: str) -> bool:
    """Whether a mount there decides what is seen at point or in it."""
    return f"{point}/".startswith(f"{mounted.rstrip('/')}/") or mounted.startswith(f"{point}/")
