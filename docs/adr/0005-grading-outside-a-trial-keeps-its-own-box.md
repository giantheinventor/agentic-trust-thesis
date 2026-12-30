# Grading outside a trial keeps its own sealed box

Three places make a sealed Enroot container from a task image, run commands in it and remove it afterwards:
- **the backend** (`cluster/backend/enroot.py`), for each trial's own container;
- **regrading** (`cluster/regrade/boxes.py`), for each run of the hidden or contract tests after the trials;
- **the oracle check** (`cluster/oracle/oracle-check.sh`), which checked that each task's official fix passes its hidden tests.

The architecture review of 2026-12-02 proposed one sealed-box module for regrading and the oracle check to share: make the box, run in it, remove it, and read the hidden tests' verdict. It said the steps were written out more than once and had drifted apart. We didn't build it (2026-12-06), for three reasons:
- **It would have one user.** The oracle check ran once, on 2026-11-20, to pick the tasks (job 3425842: 101 of 110 kept). It won't run again, and its script stays as it ran. Regrading's box already has two adapters behind one interface: `Box` in `regrade/runs.py`, with `EnrootBox` on the cluster and `FolderBox` in the laptop tests. So its seam is real, and it is where its only user is.
- **The trial's container differs on purpose.** It has the trial's limits and cores, the bundle copy, the model link, the watchdogs and the self-check. Grading after a trial needs none of them.
- **The copies agree.**
  - **`_JAVA_OPTIONS`:** regrading and the oracle check set it empty. The backend takes it from the task's Dockerfile, and every task Dockerfile has `ENV _JAVA_OPTIONS=""`; the image import refuses one without it (`cluster/tasks/README.md`).
  - **The hidden tests' verdict:** regrading reads it with the trial's own `check_test_output` (`backend/grading.py`), since ticket 32.
  - **Limits:** regrading runs without the trial's memory and CPU limits. Its tables compare each trial's final code with the trial's own grading (`final_agrees`), and they have agreed in every regrading so far (P3 and P4 in job 3494571). Under the trial's limits, the oracle used at most 2.5 of 16 GiB of memory on all 101 kept tasks (`context/decisions.md`, "Limits").

What was left is one leak: regrading took the conda switch-on by importing the backend's container module and cutting off its last line by its text. Ticket `context/tickets/deepening/11` moves that text into a module of its own.

Reopen this if the oracle check must run again (new tasks or new images), or if regrading needs the trial's limits.
