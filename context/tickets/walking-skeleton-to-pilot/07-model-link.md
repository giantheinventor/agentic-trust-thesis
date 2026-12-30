# 07: Model link: a sealed container reaches the model through forwarder and relay

**What to build:** Each trial gets its own relay on the host, listening on a socket file mounted into the container. Inside the container, a forwarder from the bundle listens on `127.0.0.1` and passes requests through that socket file. The relay passes requests only to the two model servers named in the address files, many at once and streamed. It adds the API key and records the tokens of each request from the final usage chunk. The container never sees the key or the network. If the agent kills the forwarder, the backend restarts it.

**Blocked by:** 03, 04 (The OpenCode bundle runs offline in a sealed task container; Harbor's oracle agent passes tasks through the Enroot backend)

**Status:** done (2026-11-23)

- [x] From inside a sealed trial container, a streamed chat request to the forwarder gets an answer from a running Qwen server.
- [x] 3 simultaneous requests pass.
- [x] The relay's record lists each request with its tokens. No key appears in the container's environment or files.
- [x] A request to anything other than the two model servers is refused.
- [x] A killed forwarder is restarted.
- [x] Checked with a CPU job plus a Qwen server job you submit.

**Read first:**

- `decisions.md`: "What a container can reach", "One trial" step 5
- Address files and API key: `cluster/serve/README.md`

## Comments

**2026-11-22, built and tested on the laptop, waiting for the cluster run.** How it works, the settings and the job commands: `cluster/backend/README.md`, "The model link".

- **New:**
  - `cluster/backend/relay.py`, the relay;
  - `cluster/bundle/forwarder.py`, the forwarder;
  - `cluster/backend/model_link.py`, which starts both, restarts the forwarder and stops both;
  - in `enroot.py`, the two read-only mounts and the start and stop order;
  - `cluster/backend/processes.py`, the process helpers, moved out of `enroot.py`;
  - in the bundle, Python 3.12.16 from python-build-standalone, pinned in `sources.tsv`. `build-bundle.sh` can now install a whole folder.
- **Decided with you (2026-11-22):**
  - the forwarder is a standard-library Python script, run by the bundle's own Python rather than the image's, which the agent could change;
  - laptop tests at three seams: the relay over its socket file, the forwarder, and both as the backend runs them;
  - whether root in the container can make the read-only mounts writable is tested in this ticket's cluster job, without writing anything. If it can, a ticket follows.
- **Choices:**
  - routes by server name, `/glm/v1` and `/qwen/v1`, so the record says which server answered. For ticket 09, Qwen standing in for GLM means pointing the frontier provider at `/qwen/v1`;
  - forwarder port 18900;
  - only chat requests and model lists pass; every container header is dropped;
  - the relay is its own process, so its timing doesn't depend on Harbor;
  - the record holds what ticket 07 needs, plus the status, `[DONE]`, errors and refusals. Ticket 12 adds the rest.
- **Laptop:** 19 new tests (relay 10, forwarder 5, link 4), sharing one stand-in server; the whole suite and the type check pass. `build-bundle.sh` ran on the laptop into a scratch folder: all three archives matched their pins, and the manifest listed 3,490 files.
- **Now needed by every backend start, the ticket 04 and 06 checks too:** the rebuilt bundle and the key file.

**2026-11-22, code review (standards and spec, in two separate reviews), and what changed.**
- **Fixed:**
  - The forwarder's output used to be an open file on the project share. Anything in the container could write to it without limit through `/proc/<pid>/fd/1`. It now goes through a pipe only the backend reads, and only its first 1 MiB is kept. A restart no longer waits on that pipe (new test).
  - A relay whose start was cancelled halfway, by Harbor's time limit for instance, kept running. It is now killed (new test).
  - The cluster check also tries to take the mounts away (`umount`), not only to make them writable. The relay's mount goes first and the bundle's last, writing nothing.
  - Tidying:
    - one shared `folder` fixture in the tests;
    - one forwarder path in the tests;
    - the route pattern renamed `ALLOWED_ROUTE`;
    - the address file parsed in one place;
    - `ModelLink.start()` removed, so the tests start the relay and the forwarder separately, as the backend does;
    - cross-references corrected, and the jargon explained.
- **Corrected in the docs, not the code:** the bundled Python protects the forwarder against changes to the image's Python, not against root in the container. The forwarder still starts through the image's `env` and uses its C library. Root can also just kill it and listen on its port itself. Either way, whatever listens there reaches only the relay, which keeps the rules (`cluster/backend/README.md`, "The model link").
- **Laptop:** 40 tests pass (21 for ticket 07), and so does the type check.

**2026-11-23, checked on the cluster: done.** The bundle was rebuilt (job 3438351, cx20, `ALL OK`), Qwen served on gx35 (job 3438352, one RTX PRO 6000), and the check ran on cx20 (job 3438353): every check passed, `ALL OK`. Details: `context/cluster.md`, "Model link test". Raw output: `context/evidence/job-output/build-bundle-3438351.txt` and `model-link-3438353.txt`.
- **The criteria:**
  - a streamed request from inside got Qwen's answer, with the token counts in the last chunk;
  - 3 requests at once each took 0.1 s, and none ended before the last one had started;
  - the relay's record lists all four chat requests, with the same token counts the container got;
  - 7 other requests were refused with 403, and each refusal is in the record;
  - there was no direct way from inside to the Qwen server ("Network is unreachable");
  - after `kill -9`, the forwarder answered again 2.0 s later;
  - the key was in no container process and none of the container's files, and not in the record;
  - stop left no process and no socket folder.
- **The mounts (for information):** root inside could make both read-only mounts writable, and could take the relay's mount away. Taking the bundle's mount away was refused, because the forwarder runs from it. Nothing was written. For the bundle on the share this matters: it's the same for every trial. **Ticket 29** closes it; the pilot (24) now waits for it. The relay's folder only matters to the trial itself (ticket 29, Comments).
- **Also seen:**
  - The forwarder's restart took 1.0 s here, not 0.2 s. It had been running for only 2.8 s, and a forwarder that ends within 5 s of starting gets a growing wait. In a real trial it will have run longer.
  - The Python folder holds 3,487 files, not 3,486 as on the laptop. The laptop's disk doesn't tell upper from lower case, so `terminfo/E/Eterm` and `terminfo/e/eterm` became one file there. The bundle README now gives the cluster's number.
