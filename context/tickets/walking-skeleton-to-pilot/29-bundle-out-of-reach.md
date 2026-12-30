# 29: The shared bundle can't be changed from inside a trial

**What to build:** Ticket 07's cluster check (job 3438353, 2026-11-22) showed that root inside a trial container can switch off the read-only flag of the bundle's mount at `/opt/bundle`. The check wrote nothing. But the bundle is the one folder on the project share that every trial uses. Its files belong to you, and inside the container root counts as you. So an agent could change OpenCode, ripgrep, the Python or the forwarder for every trial running at that time and every later one, and nobody would notice. Close this, so that whatever an agent does inside its container, the other trials run the bundle as built.

**Blocked by:** 07 (Model link: a sealed container reaches the model through forwarder and relay)

**Status:** done (2026-11-30)

- [x] From inside a trial, root tries everything ticket 07's check tried: switch the read-only flag off, take the mount away, then write a file into the bundle. Afterwards, the bundle the other trials use is unchanged, by every checksum in `MANIFEST.tsv`.
- [x] If the chosen way still lets a trial change its own bundle, that trial is flagged as an infrastructure failure.
- [x] Ticket 07's model-link check still passes.
- [x] Checked on the cluster with a job you submit.
- [x] `decisions.md`, "What a container can reach", and `technical-notes.md`, "The model link", describe the result.

**Read first:**

- `context/cluster.md`, "Model link test", and the raw output in `context/evidence/job-output/model-link-3438353.txt`
- `technical-notes.md`, "The model link", the bullet on the read-only mounts
- `cluster/backend/README.md`, "The model link"

## Comments

**2026-11-23, written after ticket 07's cluster check.** Why it works: inside the container, root has every one of root's special powers ("capabilities") over the container's own view of the system (its "user namespace"). Enroot makes the bind mounts itself, inside that view, so the kernel doesn't lock them. What else the check found:
- **The relay's folder** (`/run/at-relay`): root can make it writable or take it away. That only cuts off the trial's own model link, and the files it could write there use node RAM like the container's other files. No other trial is affected, so it isn't what this ticket is for.
- **Taking the bundle's mount away** was refused ("busy"), because the forwarder runs from it. With the forwarder killed first, or with a "lazy" unmount, it would probably work too. That too would harm only the trial itself.

Ways to close it, to be chosen when this ticket is picked up:
- **A private copy per trial** (my recommendation). The backend copies the bundle into the trial's folder in node RAM and mounts that copy instead of the share. At stop, it compares the copy with `MANIFEST.tsv`; a changed copy flags the trial. An agent then reaches only its own copy, and a change shows. Costs about 320 MB of RAM per running trial (OpenCode 214 MB, Python 99 MB, ripgrep 5 MB) and a copy at every start, both to be measured. Copying once per job from the share and then per trial within node RAM keeps the start fast. It doesn't depend on details of how the kernel treats mounts.
- **Locked mounts.** The backend starts every process inside (Harbor's commands, OpenCode, the forwarder) in a second user and mount namespace below the container's own. [A detail about the cluster was removed here.] In such a namespace, the kernel locks the mounts it inherited: the read-only flag can't be switched off, and a mount can't be taken away on its own (`man 7 mount_namespaces`). This would also keep the agent from breaking its own trial. Open: how every `enroot exec` command joins the same namespace, and showing that no process outside it, pid 1 first, can be taken over from inside (for instance by tracing it, the way a debugger does).
- **Checksums after every trial, alone**, aren't enough: they would only find a change after other trials had already run with it.

**2026-11-30, built; the two cluster checks are still to run.**

- **The way:** a private copy per trial (your choice). The first trial of a Slurm job copies the bundle into node RAM and holds every file against `MANIFEST.tsv`; each trial's copy is made from that one and mounted read-only (`cluster/backend/bundle_copy.py`; README, "The bundle copy").
- **A trial that changed its own copy:** the copy is compared with itself as it was made and with its checksums, and the mount with the one at the start (`bundle_mount.py`), after grading and again at stop. The verifier raises `BundleChangedError`; the trial gets no reward. Every trial has the result in `bundle.json`, which is what ticket 21 reads, since Harbor keeps a trial's first error.
- **Locked mounts, not taken:** a simpler form than this ticket's was found. With the share's bundle mounted read-only one level above the container, the kernel refuses to switch the flag off inside. It would have cost no RAM. But [a detail about the cluster was removed here] the mount could still be taken away or covered, so the flagging was needed anyway (`technical-notes.md`).
- **What isn't seen** (it reaches only the trial itself): the flag switched off and on with nothing written; a file changed and changed back through a memory mapping that was read first; a mount put over the bundle and taken away again; a program with its own list of mounts. The second was found in the review: on Linux 7.0 such a write moves none of the file's times.
- **Seams** (agreed 2026-11-30): the copy (`test_bundle_copy.py`), the mount comparison (`test_bundle_mount.py`), the verifier (`test_verifier.py`), 73 tests. The cluster check (`check-bundle-copy.sh`) was rehearsed on the laptop with ticket 20's stand-in for Enroot: every check passed but `no-process-left-in-job`, which there finds Docker's own init process. With the protection taken out, the check stopped before it wrote anything, as it should.
- **The review** (two reviewers, 2026-11-30) found, and it's fixed: a mount at a path that isn't text stopped `stop` before it killed the container; mounts that couldn't be read hid changes of the files; the check read files while the tests' processes could still swap them; a mount over the whole container wasn't seen; a container gone early was recorded as unchanged; a copy still being made when Harbor gave up on a start was left behind; the cluster check covered no trial that ends otherwise (an error, a time-out, a cap, a failed start).

**2026-11-30, done: both cluster checks end with `ALL OK`.** The bundle check is job 3487537 on cx16, ticket 07's check job 3487539 on cx12 with the Qwen server job 3487538, all three with the code of commit `5fb3399`. Outputs: `context/evidence/job-output/bundle-copy-3487537.txt`, `model-link-3487539.txt`, `qwen-link-3487538.txt`.

- **The other trials' bundle (box 1):** in container A, root switched the read-only flag off, changed the plugin and OpenCode, added two files, deleted ripgrep and took the mount away. Taking it away was refused at first ("busy", as in ticket 07's check), and worked lazily. Afterwards all 3,509 checksums in `MANIFEST.tsv` held inside B, which ran next to it, inside C, started afterwards, in the job's copy and on the share. Both containers had a folder in node RAM at `/opt/bundle` before anything was tried.
- **A changed copy is flagged (box 2):** the seven changes ended with `BundleChangedError` and no reward. An agent that failed, one that timed out, one at its disk cap and one that covered the container's root ended with their own errors, and `bundle.json` named the change in each. The trial that left its bundle alone got reward 1. It and the failed start have no change on record. On the nodes' Linux 6.8 the write through a mapping showed only by its checksum, as on the laptop.
- **Ticket 07's check (box 3)** passes, now also that the trial's own copy is mounted.
- **The cost:** 313 MiB of node RAM per trial and once more per job; 3.2 s for the job's copy, 0.4 s for a trial's (1.0 s for the first two at once), and 0.9 s per check, of which a graded trial has two.
- **Not shown yet:** a whole agent's run from the copy. OpenCode ran only for `--version` and ripgrep the same. Ticket 30's plugin check, or the next trial, is the first with a real run.
- **Found on the way:** once root inside has mounted something over `/`, `enroot exec` can't enter the container any more, so grading ends with `GradingDidNotRunError` (an infrastructure failure either way).
