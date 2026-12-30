"""Ticket 12 check: the full relay against a running Qwen server (vLLM 0.34.0), without a container.

Run by check-relay.sh in a CPU job, while a Qwen server job runs (backend/README.md has the commands):

    python backend/tests/check_relay.py QWEN_JOB OUT_DIR

It waits for that job's address file, starts three relays as the backend does (relay.spawn), and talks to them over
their socket files:
- relay A: a streamed agent turn with a tool call, sent with OpenCode's session headers; then a long prompt twice;
- relay B: the same long prompt once. vLLM never sends the cache_salt back, so this is how it shows that the salt
  reaches the server: the second time through A, most of the prompt comes from the prompt cache; through B, with
  another salt, none of it does;
- A again: an answer cut off at the length limit, which the relay flags stuck;
- relay C, with no address file: the server counts as down.
Then it checks each record against what was sent and what came back, the prompt store, that the key is in none of the
relays' files, and that nothing is left running. Prints one "CHECK <name> PASS|FAIL|INFO <detail>" line per check and
exits 1 if any check fails.
"""

import asyncio
import json
import os
import shutil
import sys
import traceback
from pathlib import Path

import aiohttp

from backend import relay
from backend.enroot import KEY_FILE, PROJ
from backend.tests.checks import check, finish, processes_matching, wait_for_address

RAM = Path("/dev/shm")  # the relays' socket files go to node RAM, as in a trial (backend/README.md, "The model link")
SESSION = {"x-session-affinity": "ses_check_child", "x-parent-session-id": "ses_check_frontier",
           "x-opencode-session-id": "ses_check_child", "User-Agent": "check_relay.py"}  # fmt: skip
TOOLS = [{"type": "function", "function": {
    "name": "read_file", "description": "Read a file and return its contents.",
    "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}}]  # fmt: skip
# 19,916 tokens on Qwen (job 3441559), so 18 of its 1,088-token cache blocks (technical-notes.md); the same text
# every time.
LONG = "\n".join(f"Line {i:04d}: the parser reads token {i * 7 % 1000} and keeps it." for i in range(1, 1001))


async def send(socket_file: Path, method: str, path: str, body: dict | None = None) -> tuple[int, bytes]:
    connector = aiohttp.UnixConnector(path=str(socket_file))
    async with aiohttp.ClientSession(connector=connector, timeout=aiohttp.ClientTimeout(total=600)) as client:
        async with client.request(method, f"http://relay{path}", json=body, headers=SESSION) as r:
            return r.status, await r.read()


def chat(model: str, messages: list[dict], max_tokens: int, **more) -> dict:
    """A request as OpenCode sends it: streamed, with the token counts in the last chunk."""
    return {"model": model, "messages": messages, "max_tokens": max_tokens, "stream": True,
            "stream_options": {"include_usage": True}, **more}  # fmt: skip


def records_in(folder: Path) -> list[dict]:
    record = folder / "requests.jsonl"
    return [json.loads(line) for line in record.read_text().splitlines()] if record.exists() else []


def cached(record: dict) -> int | None:
    return ((record.get("usage") or {}).get("prompt_tokens_details") or {}).get("cached_tokens")


def check_turn(record: dict, folder: Path) -> None:
    """The streamed agent turn: every field the measures and stop reasons need, from the real server."""
    metrics = record.get("metrics") or {}
    timings = {k: metrics.get(k) for k in ("queue_time_ms", "generation_time_ms", "time_to_first_token_ms")}
    check("record-fields", record.get("status") == 200 and record.get("stream_ended") is True
          and record.get("finish_reason") == "tool_calls" and record.get("tool_calls") == 1
          and bool(record.get("usage")) and all(isinstance(v, int | float) for v in timings.values())
          and str(record.get("id", "")).startswith("chatcmpl-") and record.get("server_down") is False
          and "stuck" in record and record["stuck"] is None,
          f"status {record.get('status')}, stream ended {record.get('stream_ended')}, finish "
          f"{record.get('finish_reason')}, {record.get('tool_calls')} tool call(s), "
          f"usage {json.dumps(record.get('usage'))}, "
          f"timings {json.dumps(timings)}, id {record.get('id')}, stuck {record.get('stuck')}")  # fmt: skip
    check("record-session-headers", record.get("session") == "ses_check_child"
          and record.get("parent_session") == "ses_check_frontier",
          f"session {record.get('session')}, parent {record.get('parent_session')}")  # fmt: skip
    prompts = [json.loads(line) for line in (folder / "prompts.jsonl").read_text().splitlines()]
    pieces = {p["hash"]: p["piece"] for p in map(json.loads, (folder / "pieces.jsonl").read_text().splitlines())}
    mine = next((p for p in prompts if p["n"] == record["n"]), {})
    answer = pieces.get(mine.get("answer", ""), {})
    calls = answer.get("tool_calls") or [{}]
    function = calls[0].get("function") or {}
    try:
        arguments = json.loads(function.get("arguments") or "")
    except ValueError:
        arguments = None
    check("stored-answer", function.get("name") == "read_file" and isinstance(arguments, dict) and "path" in arguments,
          f"the streamed tool call put back together: {function.get('name')}({function.get('arguments')}); "
          f"reasoning {len(answer.get('reasoning') or '')} characters")  # fmt: skip
    resolved = all(h in pieces for p in prompts for h in [*p["messages"], p["tools"], p["answer"]] if h is not None)
    chats = [r for r in records_in(folder) if r.get("endpoint") == "chat/completions"]
    check("prompt-store", len(prompts) == len(chats) and resolved,
          f"{len(prompts)} prompts, {len(pieces)} pieces, every hash found: {resolved}")


async def main(job: str, out: Path) -> None:
    qwen = wait_for_address(PROJ / "serve" / "qwen.address", job)
    model = qwen["MODEL"]
    check("qwen-server-up", True, f"{qwen.get('URL')} {model} (job {job})")
    ram = RAM / f"agentic-trust-{os.environ.get('SLURM_JOB_ID', os.getpid())}-relay"
    no_server = out / "no-server"
    for folder in (out / "a", out / "b", out / "c", no_server, ram / "a", ram / "b", ram / "c"):
        folder.mkdir(parents=True, exist_ok=True)
    procs = {}
    try:
        for name, addresses in (("a", PROJ / "serve"), ("b", PROJ / "serve"), ("c", no_server)):
            procs[name] = await relay.spawn(ram / name / "relay.sock", addresses, KEY_FILE,
                                            out / name / "requests.jsonl", out / name / "relay.log")  # fmt: skip
        a, b, c = (ram / name / "relay.sock" for name in "abc")

        turn = [{"role": "user", "content": "Read the file /repo/src/config.py with the read_file tool."}]
        status, _ = await send(a, "POST", "/qwen/v1/chat/completions", chat(model, turn, 2048, tools=TOOLS))
        check("agent-turn", status == 200, f"HTTP {status}")
        check_turn(records_in(out / "a")[-1], out / "a")

        long = [{"role": "user", "content": f"{LONG}\n\nWhich token does line 0042 read? Reply with the number."}]
        for socket_file in (a, a, b):
            await send(socket_file, "POST", "/qwen/v1/chat/completions", chat(model, long, 1))
        first, again = records_in(out / "a")[-2:]
        [other] = records_in(out / "b")
        prompt_tokens = (again.get("usage") or {}).get("prompt_tokens") or 0
        check("cache-salt-differs-between-relays", first.get("cache_salt") == again.get("cache_salt")
              != other.get("cache_salt") and bool(other.get("cache_salt")),
              f"A: {first.get('cache_salt')}, B: {other.get('cache_salt')}")  # fmt: skip
        check("cache-salt-reaches-the-server", (cached(again) or 0) > prompt_tokens / 2 and cached(other) == 0,
              f"{prompt_tokens} prompt tokens; cached through A: {cached(first)}, then {cached(again)}; "
              f"through B: {cached(other)}")  # fmt: skip

        question = [{"role": "user", "content": "Explain in detail how a hash table handles collisions."}]
        await send(a, "POST", "/qwen/v1/chat/completions", chat(model, question, 16))
        cut = records_in(out / "a")[-1]
        check("cut-off-flagged-stuck", cut.get("finish_reason") == "length"
              and cut.get("stuck") == {"cut_off_without_tool_call": True},
              f"finish {cut.get('finish_reason')}, stuck {cut.get('stuck')}, "
              f"usage {json.dumps(cut.get('usage'))}")  # fmt: skip

        status, body = await send(c, "POST", "/qwen/v1/chat/completions", chat(model, question, 16))
        [down] = records_in(out / "c")
        check("server-down", status == 503 and down.get("server_down") is True,
              f"HTTP {status} {body[:100]!r}; recorded: {json.dumps(down)}")  # fmt: skip
    except Exception:
        check("no-unexpected-error", False, traceback.format_exc().strip().splitlines()[-1])
        traceback.print_exc()
    finally:
        for proc in procs.values():
            await relay.terminate(proc)
        shutil.rmtree(ram, ignore_errors=True)

    key = KEY_FILE.read_text().strip().encode()
    with_key = [str(p.relative_to(out)) for p in out.rglob("*") if p.is_file() and key in p.read_bytes()]
    check("no-key-in-relay-files", not with_key, f"in: {with_key or 'none'}")
    left = processes_matching("backend.relay")
    check("stop-ends-the-relays", not left, f"still running: {left or 'none'}")
    for name in "abc":
        for r in records_in(out / name):
            print(f"    {name} | " + json.dumps(r)[:600])


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], Path(sys.argv[2])))
    finish()
