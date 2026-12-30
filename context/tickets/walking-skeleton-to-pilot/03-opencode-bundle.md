# 03: The OpenCode bundle runs offline in a sealed task container

**What to build:** A read-only bundle on the project share, mounted into every trial container. It holds OpenCode 1.19.5 and ripgrep, each pinned by checksum. Later tickets add the forwarder, the plugin and the variant configs. Inside a sealed task container (our Enroot config: no network, no home), OpenCode starts from the bundle, finds `rg` on `PATH`, and tries to download nothing.

**Blocked by:** None (can start immediately)

**Status:** done (2026-11-21)

- [x] A one-time setup job fetches the OpenCode 1.19.5 build that runs on the task images, and ripgrep, checks both against recorded checksums, and puts them into the bundle folder.
- [x] In a sealed task container with the bundle mounted read-only, `opencode --version` prints 1.19.5 and `rg --version` works.
- [x] With the offline flags set, an OpenCode command that needs no model (for example printing its resolved config) returns promptly, with no attempt to reach models.dev or to download anything.
- [x] This holds on at least 2 different task images.
- [x] Checked with a short CPU job you submit.

**Read first:**

- `technical-notes.md`: "Running offline, and what OpenCode picks up from the repo"
- `decisions.md`: "Where things live"

## Comments

**2026-11-21, built, waiting for the cluster run.**

- New: `cluster/bundle/` (pins in `sources.tsv`, `offline.env`, README, test job in `tests/`) and `cluster/setup/build-bundle.sh`. Commands in `cluster/bundle/README.md`.
- OpenCode build: `opencode-linux-x64-baseline.tar.gz` (glibc, no AVX2 needed), so it runs on any x86-64 node. ripgrep: the static musl build of 15.1.0, the same file OpenCode would download. Both pinned by the archive's SHA-256 (GitHub's release record) and the program's SHA-256.
- From the v1.19.5 source: OpenCode installs the npm package `@opencode-ai/plugin` into its config folder in the background at every start. That would reach registry.npmjs.org, so `offline.env` adds `npm_config_offline=true` to the two flags from `technical-notes.md` (and `OPENCODE_DISABLE_AUTOUPDATE=1`, which only matters in the TUI).
- The test logs every name lookup inside the container with a stand-in DNS server. Two controls show it catches lookups (one from Python, and OpenCode's own ripgrep download when `rg` is off `PATH`). Then five OpenCode runs, including 30 s of an idle loaded session, must cause none. Images: the first two pilot tasks.

**2026-11-21, done.** Build job 3432794 (cx31) and test job 3432795 (cx18): **28 PASS, 0 FAIL, 14 INFO** on `vprusso__toqito-1538` and `raullenchai__rapid-mlx-227`. Summary in `context/cluster.md` ("OpenCode bundle test"), raw output in `context/evidence/job-output/build-bundle.txt` and `bundle-check.txt`.

- Both checks on the detector passed: Python's lookup reached the DNS log, and so did OpenCode's own lookup of github.com when `rg` was off `PATH`. So "no lookups" means OpenCode didn't try.
- With the offline flags: `--version` took 0.5 s, `debug config` 1.0 s, `models vllm` 1.6 s, and `debug rg search` found matches through the bundle's `rg`. Across all five runs, including 30 s of an idle loaded session, OpenCode made no lookup and nothing was downloaded. The bundle was unchanged afterwards.
- `npm_config_offline` is needed: without it, the same idle session looked up `registry.npmjs.org`.
- Not settled: OpenCode printed no warning about the failed npm install, although the source logs one at warning level. The test reads only stderr, not the log file in `~/.local/share/opencode/log/`. This doesn't affect the result, since nothing was looked up or installed.
- For ticket 09: the backend has to put `/opt/bundle/bin` first on `PATH` and add the lines of `/opt/bundle/offline.env` to every command. Harbor's OpenCode install has to be skipped (`--ak skip_install=true`), because it would download OpenCode.
