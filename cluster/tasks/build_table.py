# /// script
# requires-python = ">=3.12"
# dependencies = ["pyarrow==21.0.0"]
# ///
"""Build tasks/swe-rebench-2026_03.tsv: the 110 tasks of split 2026_03 with their image and image digest.

Run on the laptop from the repo's cluster/ folder (no cluster needed):

    harbor download swe-rebench/swe-rebench-leaderboard@sha256:ebe7444e313a0d8db94fa541139826eaebe2b0abcd4900c6f73e750494910dca -o <dir>
    uv run tasks/build_table.py <dir>/swe-rebench-leaderboard

It stops if a task has no Harbor folder, or if a Dockerfile has any line other than the four expected ones
(FROM, ENV _JAVA_OPTIONS="", the uv install, mkdir -p /logs). Digests are resolved with HEAD requests, which
Docker Hub doesn't count against its pull limit. Re-running later gives new digests if an image tag was moved;
the committed table is the pin.
"""

import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pyarrow.parquet as pq

HF_REVISION = "34d5a58864acf91613740a09ec5d205228dcfa39"  # nebius/SWE-rebench-leaderboard, 2026-07-28
SPLIT = "2026_03"
PARQUET_URL = (
    f"https://huggingface.co/datasets/nebius/SWE-rebench-leaderboard/resolve/{HF_REVISION}/data/{SPLIT}-00000-of-00001.parquet"
)
OUT = Path(__file__).with_name(f"swe-rebench-{SPLIT}.tsv")

DOCKERFILE_LINES = [
    r'^FROM (\S+)$',
    r'^ENV _JAVA_OPTIONS=""$',
    r"^ARG UV_URL=https://astral\.sh/uv/[0-9.]+/install\.sh$",
    r'^RUN \(curl -fsSL "\$UV_URL" 2>/dev/null \|\| wget -qO- "\$UV_URL"\) \| UV_INSTALL_DIR=/usr/local/bin sh$',
    r"^RUN mkdir -p /logs$",
]
ACCEPT = ", ".join([
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.docker.distribution.manifest.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
])


def resolve_digest(image: str) -> tuple[str, str]:
    repo, tag = image.rsplit(":", 1)
    token_url = f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{repo}:pull"
    token = json.load(urllib.request.urlopen(token_url, timeout=30))["token"]
    req = urllib.request.Request(
        f"https://registry-1.docker.io/v2/{repo}/manifests/{tag}",
        method="HEAD",
        headers={"Authorization": f"Bearer {token}", "Accept": ACCEPT},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.headers["Docker-Content-Digest"], resp.headers["Content-Type"]


def main(harbor_dir: Path) -> None:
    local = Path(__file__).with_name(f"{SPLIT}.parquet")
    urllib.request.urlretrieve(PARQUET_URL, local)
    rows = pq.read_table(local).to_pylist()
    local.unlink()

    problems, table = [], []
    for r in rows:
        task = r["instance_id"]  # the Harbor folder has the same name
        if not (harbor_dir / task).is_dir():
            problems.append(f"{task}: no Harbor folder")
            continue
        lines = [l.strip() for l in (harbor_dir / task / "environment/Dockerfile").read_text().splitlines()]
        lines = [l for l in lines if l and not l.startswith("#")]
        unexpected = [l for l in lines if not any(re.match(p, l) for p in DOCKERFILE_LINES)]
        froms = [m.group(1) for l in lines if (m := re.match(DOCKERFILE_LINES[0], l))]
        if unexpected or froms != [r["docker_image"]]:
            problems.append(f"{task}: unexpected Dockerfile lines {unexpected}, FROM {froms}, dataset says {r['docker_image']}")
            continue
        # The HF "interface" column holds two kinds of text: an interface spec (tasks named "..._interface")
        # or "## Additional acceptance criteria" (other tasks). Both are already part of instruction.md.
        text = (r["interface"] or "").strip()
        kind = "none" if not text else ("criteria" if text.startswith("## Additional acceptance criteria") else "spec")
        table.append({
            "task": task, "repo": r["repo"], "created_at": str(r["created_at"]),
            "interface": kind, "image": r["docker_image"],
        })

    if problems:
        sys.exit("Stopped:\n  " + "\n  ".join(problems))

    with ThreadPoolExecutor(8) as ex:
        resolved = list(ex.map(resolve_digest, [t["image"] for t in table]))
    for t, (digest, media_type) in zip(table, resolved):
        if media_type != "application/vnd.oci.image.manifest.v1+json":
            sys.exit(f"{t['image']}: expected a single-platform image, got {media_type}")
        t["digest"] = digest

    table.sort(key=lambda t: t["task"])
    cols = ["task", "repo", "created_at", "interface", "image", "digest"]
    with OUT.open("w") as f:
        f.write("\t".join(cols) + "\n")
        for t in table:
            f.write("\t".join(t[c] for c in cols) + "\n")
    kinds = {k: sum(t["interface"] == k for t in table) for k in ("spec", "criteria", "none")}
    print(f"{len(table)} tasks written to {OUT.name}; interface: {kinds}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
