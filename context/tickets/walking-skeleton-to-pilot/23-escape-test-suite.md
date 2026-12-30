# 23: Escape-test suite

**What to build:** The escape-test suite from `decisions.md`, "Proof of isolation", run in real task containers, with the results kept for the method chapter. The scope is to be discussed again before anything is built, and it runs only once the helpdesk has agreed (ticket 8).

**Blocked by:** 08, 20, 22 (Helpdesk email; Per-container limits; Per-trial isolation self-check)

**Status:** wontfix

- [ ] The scope is agreed with you.
- [ ] The helpdesk has agreed.
- [ ] The suite runs, and its results are recorded for the method chapter.

**Read first:**

- `decisions.md`: "Proof of isolation"
- `context/helpdesk-email.md`, point 3

## Comments

**2026-11-22: dropped as a separate suite** (your call, grilling on the frontier model). The proof of isolation for the method chapter now comes from three places (`decisions.md`, "Proof of isolation"):
- the sealed-start test (2026-11-19, 37 PASS): no network beyond the container, no home, project share, scratch or Slurm paths, a clean environment;
- ticket 20: the limit tests in constructed trials, including the two-container process test (no fork bomb), a memory blow-up, a disk fill and a 6 GB file;
- ticket 22: the self-check at the start of every trial.

Several requests at once through the relay are exercised by the pilot. The pilot (ticket 24) now waits on 20 and 22 instead of this ticket.
