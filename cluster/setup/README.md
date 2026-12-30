# One-time setup jobs

One-time jobs that put everything the study needs onto the project share, `/sc/projects/sci-group/swe-bench/agentic-trust/`. The three in step 2 don't depend on each other, so submit them at once. The vLLM image import is submitted together with the GLM test (`serve/README.md`). You submit them yourself; AI tools may not allocate compute.

| Script | What it does | Result on the project share | Rough time |
|---|---|---|---|
| `install-harbor.sh` | Installs Harbor (pinned in `pyproject.toml` and `uv.lock`) into a Python 3.12 environment, then downloads the SWE-rebench dataset, pinned by digest | `venv/`, `tasks/swe-rebench-leaderboard/` (860 task folders) | 5–10 min |
| `import-images.sh` | Imports the 110 task images from `tasks/swe-rebench-2026_03.tsv`, each pinned by digest, logged in to Docker Hub | `images/<task>.sqsh` (about 3.2 GB each, ~350 GB total), `images/import-log.tsv` | 1–7 h, depending on the Docker Hub limit |
| `import-vllm.sh` | Imports the vLLM server images, pinned by digest: 0.34.0 (what `serve.sh` uses), and 0.32.0 in its CUDA 13 and CUDA 12.9 builds. Retries a layer that Docker Hub refuses once the login token has expired. Submitted together with the GLM test (`serve/README.md`) | `images/vllm/` (~63 GB) | 5–30 min per image |
| `download-models.sh` | Downloads GLM-5.3-Flash, Qwen3.6-35B-A3B-FP8 and the 4-bit GLM (`nvidia/GLM-5.3-Flash-NVFP4`, added 2026-11-20) at fixed revisions, then checks every file's checksum. `ONLY=<repo>` handles just that one; the 4-bit GLM's command is in `serve/README.md` | `hf/hub/models--*` (~341 GiB, plus 190 GiB for the 4-bit GLM). The 8-bit GLM's weights (~306 GiB) were deleted on 2026-11-23, once the 4-bit became the frontier model; its small files stay, because the 4-bit takes its chat template from there. A run without `ONLY=` downloads them again | 1–4 h |
| `build-bundle.sh` | Builds the OpenCode bundle that every trial's container gets its own read-only copy of: OpenCode 1.19.5, ripgrep 15.1.0 and a self-contained Python 3.12 for the forwarder, from their GitHub releases, each checked against the checksums in `bundle/sources.tsv`, plus the offline flags and the forwarder. Submitted together with its test (`bundle/README.md`; since ticket 07 also `backend/README.md`, "The model link") | `bundle/` (~330 MB) | 1–2 min |

All three are safe to resubmit: finished parts are skipped.

Together they download about 0.5 TB. The wiki's data-transfer page asks for downloads like this to run on compute nodes, not the login node, and without flooding the shared uplink. Both download scripts use fewer parallel connections than the tools' defaults.

## Step 0: copy the `cluster/` folder to the cluster

Only the repo's `cluster/` folder goes to the cluster. Its contents land in `~/agentic-trust/` there, so `cluster/setup/` becomes `~/agentic-trust/setup/`. From the laptop:

```
rsync -a /path/to/agentic-trust/cluster/ cluster:~/agentic-trust/
```

- Re-run it whenever something in `cluster/` changes. It copies only what changed.
- Every job's output goes to `~/job-output/` (`-o ~/job-output/…` in all the commands). Slurm doesn't create that folder, and a job whose output folder is missing fails at once without any output. So create it once, in the cluster session: `mkdir -p ~/job-output`.
- The jobs install uv themselves (`ensure-uv.sh`): version 0.11.6, into `~/.local/uv-0.11.6/`. The cluster's own uv isn't available in batch jobs.

## Step 1: Docker Hub login file (once)

This asks for your Docker Hub user name and access token. The token isn't shown while you type or paste it, so it never lands in your shell history or this chat:

```
ssh -t cluster 'read -rp "Docker Hub user name: " U; read -rsp "Docker Hub access token (hidden): " T; echo; umask 077; mkdir -p ~/.config/enroot; printf "machine registry-1.docker.io login %s password %s\nmachine auth.docker.io login %s password %s\n" "$U" "$T" "$U" "$T" > ~/.config/enroot/.credentials && echo saved'
```

- It writes `~/.config/enroot/.credentials`, readable only by you.
- Enroot needs both lines: the first tells it the login exists, and the second is where the token is actually sent.
- The task containers can't see this file. They have no home directory (sealed-start check `no-host-storage-mounts`), and the sealed config points Enroot at the empty `enroot/user/` folder instead.

## Step 2: submit the three jobs

```
ssh cluster 'sbatch -A sci-group-swe-bench -p pot-hpi-cpu-batch -c 2 --mem=8G --time=00:30:00 -J harbor-install -o ~/job-output/install-harbor.txt --wrap "bash ~/agentic-trust/setup/install-harbor.sh"'
ssh cluster 'sbatch -A sci-group-swe-bench -p pot-hpi-cpu-batch -c 8 --mem=120G --time=12:00:00 -J image-import -o ~/job-output/import-images.txt --wrap "bash ~/agentic-trust/setup/import-images.sh"'
ssh cluster 'sbatch -A sci-group-swe-bench -p pot-hpi-cpu-batch -c 4 --mem=16G --time=1-00:00:00 -J model-download -o ~/job-output/download-models.txt --wrap "bash ~/agentic-trust/setup/download-models.sh"'
```

Each prints `Submitted batch job <number>`.

- The image import holds up to 4 images at once in node RAM, each about 2.5 times its final size at peak: 6–12 GB for most, about 20 GB for the three keras images (8 GB each). That's why it asks for `--mem=120G`. With 80G, three keras images at once were too much: one import was killed for lack of memory (job 3425192, 2026-11-19), and the resubmit then imported it alone.

## Step 3: check on them

```
ssh cluster 'squeue --me; tail -n 4 ~/job-output/install-harbor.txt ~/job-output/import-images.txt ~/job-output/download-models.txt'
```

- A job that is no longer in `squeue` has finished. Its output file then ends with `ALL OK`, or with `PROBLEM` and the reason.
- In `~/job-output/import-images.txt`, the second line shows how many Docker Hub pulls the account has left and its limit. If it says `logged in as …`, the login works.
- `waiting 10 min` lines in the import are normal: the job waits for Docker Hub to allow more pulls.
