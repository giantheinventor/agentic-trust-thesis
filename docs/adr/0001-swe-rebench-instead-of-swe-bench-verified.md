# SWE-rebench 2026_03 instead of SWE-bench Verified

The summary the advisor approved planned 100 SWE-bench Verified tasks (70 medium, 30 hard). The study uses the Python split `2026_03` of the SWE-rebench leaderboard instead: about 110 tasks created between March and May 2026. There are three reasons:
- **Ceiling.** Verified is near its ceiling for this frontier model (92.0 on Vals).
- **Memorization.** Verified's 2023 tasks are known to be memorized; models can name the files to change from the issue text alone.
- **Task size.** The 2026 tasks are larger (median 36 changed lines in 2 files), which leaves more work to delegate.

The new tasks are less exposed, not clean: every one of them predates the frontier model's release, so contamination stays a named threat to validity. The summary's medium/hard split is replaced by each task's official fix size.
