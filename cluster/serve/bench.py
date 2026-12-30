"""Rough throughput check for one vLLM server, run by serve.sh in test mode (TEST=1). Standard library only.

    python3 bench.py BASE_URL MODEL KEY_FILE [CONCURRENCY ...]

For each concurrency level C (default 1 4 8 16), sends 2*C requests, C at a time. Each request has its own random
prompt of about 16k tokens, so nothing comes from the prefix cache, and generates exactly 1024 tokens (ignore_eos),
streamed. Prints per level: output tokens per second in total, time to the first token, and the generation speed one
request sees.

This is synthetic. Real agent sessions reuse long prefixes and prefill much less, so treat it as "how does speed per
trial fall as more run at once", not as the final number; the pilot sets the trials at once (decisions.md).
"""

import json
import random
import statistics
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE, MODEL, KEY_FILE = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
LEVELS = [int(x) for x in sys.argv[4:]] or [1, 4, 8, 16]
INPUT_WORDS = 12000      # about 16k tokens; the server's count is printed
OUTPUT_TOKENS = 1024
KEY = open(KEY_FILE).read().strip()
VOCAB = ("time year people way day man thing woman life child world school state family student group country problem "
         "hand part place case week company system program question work government number night point home water room "
         "mother area money story fact month lot right study book eye job word business issue side kind head house "
         "service friend father power hour game line end member law car city community name president team minute idea "
         "kid body information back parent face others level office door health person art war history party result "
         "change morning reason research girl guy moment air teacher force education").split()


def one_request(seed: int) -> dict:
    rng = random.Random(seed)
    text = " ".join(rng.choice(VOCAB) for _ in range(INPUT_WORDS))
    body = {"model": MODEL, "messages": [{"role": "user", "content": f"Request {seed}. Summarize this text:\n{text}"}],
            "max_tokens": OUTPUT_TOKENS, "ignore_eos": True, "stream": True, "stream_options": {"include_usage": True}}
    req = urllib.request.Request(BASE + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {KEY}"})
    t0 = time.time()
    first = None
    usage = {}
    try:
        with urllib.request.urlopen(req, timeout=1800) as resp:
            for raw in resp:
                line = raw.decode().strip()
                if not line.startswith("data: ") or line == "data: [DONE]":
                    continue
                chunk = json.loads(line[6:])
                if first is None and chunk.get("choices"):
                    d = chunk["choices"][0].get("delta") or {}
                    if d.get("content") or d.get("reasoning") or d.get("reasoning_content"):
                        first = time.time()
                usage = chunk.get("usage") or usage
    except Exception as e:  # noqa: BLE001 - count it, keep going
        return {"error": f"{type(e).__name__}: {e}"}
    end = time.time()
    out = usage.get("completion_tokens", 0)
    return {"start": t0, "end": end, "ttft": (first or end) - t0, "in": usage.get("prompt_tokens", 0), "out": out,
            "speed": (out - 1) / (end - first) if first and end > first and out > 1 else 0.0}


print(f"throughput check {MODEL}: prompts of ~16k tokens, 1024 output tokens each, 2 requests per slot", flush=True)
one_request(-1)  # warm-up, not counted
print(f"{'at once':>8} {'requests':>8} {'errors':>6} {'out tok/s total':>15} {'in tok/s total':>14} "
      f"{'first token s (mean)':>20} {'tok/s per request':>17}", flush=True)
seed = 0
for c in LEVELS:
    n = 2 * c
    with ThreadPoolExecutor(max_workers=c) as pool:
        results = list(pool.map(one_request, range(seed, seed + n)))
    seed += n
    ok = [r for r in results if "error" not in r]
    errors = [r["error"] for r in results if "error" in r]
    if ok:
        wall = max(r["end"] for r in ok) - min(r["start"] for r in ok)
        print(f"{c:>8} {n:>8} {len(errors):>6} {sum(r['out'] for r in ok) / wall:>15.0f} "
              f"{sum(r['in'] for r in ok) / wall:>14.0f} {statistics.mean(r['ttft'] for r in ok):>20.1f} "
              f"{statistics.mean(r['speed'] for r in ok):>17.1f}", flush=True)
    else:
        print(f"{c:>8} {n:>8} {len(errors):>6}  all failed", flush=True)
    if errors:
        print(f"         first error: {errors[0][:300]}", flush=True)
