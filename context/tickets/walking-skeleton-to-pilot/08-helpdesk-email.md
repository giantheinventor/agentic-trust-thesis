# 08: Helpdesk email

**What to build:** One email to the cluster helpdesk, sent by you. It asks for a GPU reservation for the main-run window, using the numbers from ticket 5, and whether autonomous coding agents in sealed containers are fine. It also asks for permission to run the escape tests, and about `/dev/shm` and planned maintenance. The content is still to be discussed: the draft predates the server tests and the possible split into two server jobs.

**Blocked by:** 05 (Model servers: fit and throughput tests)

**Status:** needs-info

- [ ] The content is agreed with you, starting from `context/helpdesk-email.md`, updated with the numbers and setup from ticket 5.
- [ ] Sent by you; the answer is recorded in `cluster.md`.

**Read first:**

- `context/helpdesk-email.md`
- `cluster.md`: "Deadline reservations" (the admins do grant them)

## Comments

**2026-11-20:** The B200 queue now makes the reservation question real. `decisions.md` says to ask "only if the queue blocks the runs", and the queue snapshot in `cluster.md` ("B200 queue") suggests it will: for about a week, 2 B200s at a time are realistic and 4 at once are rare. Put that snapshot into the email, together with the GPU count that `glm-check.sh` settles: 2 or 4 B200s for GLM.
