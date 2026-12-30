"""The shell text that switches a task's conda environment on, in two parts.

The images switch their environment on only in /root/.bashrc ("conda activate <name>"; the 110 tasks: testbed), which
`bash -c` never reads, so whoever runs a command in a task container switches it on first:
- The backend's start (backend/enroot.py) runs SWITCH_ON_AND_PRINT once, and adds what `conda activate` set to every
  command of the trial.
- Regrading (regrade/boxes.py) puts SWITCH_ON before the contract's tests in each contract and baseline run, as its
  box's prelude.

Both run with bash. Neither needs anything of the container besides the image.
"""

# Reads the environment's name from the image's .bashrc (testbed if none), runs `conda activate`, and checks
# CONDA_DEFAULT_ENV. Exits with 3 if conda can't switch it on, with 4 if it's then another one. Starts with a newline
# and ends without one, as it always has: the trials and gradings so far ran exactly these bytes.
SWITCH_ON = r"""
name=$(sed -n 's/.*conda activate[[:space:]]\{1,\}\([[:alnum:]_.-]\{1,\}\).*/\1/p' "${HOME:-/root}/.bashrc" 2> /dev/null | tail -n 1)
name=${name:-testbed}
eval "$(conda shell.bash hook)" && conda activate "$name" || { echo "could not activate conda environment $name" >&2; exit 3; }
[ "${CONDA_DEFAULT_ENV-}" = "$name" ] || { echo "CONDA_DEFAULT_ENV is '${CONDA_DEFAULT_ENV-}', not $name" >&2; exit 4; }"""

# The environment after the switch-on, as NUL-separated KEY=VALUE entries (read by parse_environ in backend/enroot.py).
PRINT_ENVIRONMENT = "env -0"

# What the backend's start runs: it compares the printed environment with the image's own, to see what conda set.
SWITCH_ON_AND_PRINT = f"{SWITCH_ON}\n{PRINT_ENVIRONMENT}\n"
