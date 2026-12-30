"""Small Python programs run inside a container, for the cluster checks: by the bundle's own Python, which no task image
can change."""

import shlex

from backend.enroot import PYTHON_INSIDE

# Starts sleeping processes, up to argv[1] of them, until one is refused, and leaves them running. Prints how many it
# started, what refused the next one, and how many processes and threads the container has then.
FORK = r"""
import errno, json, os, sys, time
started, refused = 0, None
while started < int(sys.argv[1]):
    try:
        pid = os.fork()
    except OSError as e:
        refused = errno.errorcode[e.errno]
        break
    if pid == 0:
        os.setsid()
        null = os.open("/dev/null", os.O_RDWR)
        for fd in (0, 1, 2):
            os.dup2(null, fd)
        while True:
            time.sleep(600)
    started += 1
threads = 0
for pid in os.listdir("/proc"):
    if pid.isdigit():
        try:
            threads += len(os.listdir(f"/proc/{pid}/task"))
        except OSError:
            pass
print(json.dumps({"started": started, "refused": refused, "running": threads}))
"""


def python(program: str, *arguments: str) -> str:
    """The command that runs the program with the arguments, for a container's exec."""
    return shlex.join([*PYTHON_INSIDE, "-c", program, *arguments])
