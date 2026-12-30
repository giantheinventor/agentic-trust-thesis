"""Smoke test for one vLLM server, run by serve.sh once the server answers. Standard library only.

    python3 smoke_test.py BASE_URL MODEL KEY_FILE

Checks what the study relies on, each as a PASS or FAIL line:
  - the API key is required, and the model is listed;
  - the model answers a question with one right answer (17 + 25), and the start of its reasoning and answer are
    printed. Broken kernels produce token streams that are pure noise, with no error anywhere: the 4-bit GLM on
    RTX Pro 6000s wrote 8,192 tokens at exactly one character each (job 3432541). If this check fails, the others
    are skipped, since each would wait for 8,192 tokens of noise; exit code 3, so serve.sh stops;
  - a tool call arrives as a tool call (not as text, and not inside the reasoning: OpenCode #22525);
  - reasoning comes back separately, with no think tags left in the text, and the token counts include the
    cached-token detail (--enable-prompt-tokens-details);
  - the conversation continues after the tool result;
  - prefix caching works: sending the same long prompt (~6k tokens) again reports cached tokens. It has to be long:
    the hybrid models cache only whole blocks of about 1k tokens (Qwen: 1056), so a short prompt never shows a hit;
  - streaming delivers the tool call in pieces and the token counts in the last chunk, as OpenCode reads them.
Exit code 1 if any check fails, 3 if the model gives no correct answer to 17 + 25.
"""

import json
import sys
import time
import urllib.error
import urllib.request

BASE, MODEL, KEY_FILE = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
KEY = open(KEY_FILE).read().strip()
TIMEOUT = 900
failed = 0

TOOLS = [{
    "type": "function",
    "function": {
        "name": "read_file",
        "description": "Read a text file from the repository and return its contents.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Path of the file to read"}},
            "required": ["path"],
        },
    },
}]
SYSTEM = ("You are a coding agent working in the repository at /repo. Use the tools to inspect files. "
          "Never guess file contents.")
ASK = "What does the function `parse_config` in /repo/src/config.py return? Look at the file first."


def check(name: str, ok: bool, detail: str = "") -> None:
    global failed
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {name}{': ' + detail if detail else ''}", flush=True)


def call(path: str, body: dict | None = None, key: str | None = KEY, stream: bool = False):
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": f"Bearer {key}"} if key else {})})
    resp = urllib.request.urlopen(req, timeout=TIMEOUT)
    if not stream:
        return json.load(resp)
    chunks = []
    for raw in resp:
        line = raw.decode().strip()
        if line.startswith("data: ") and line != "data: [DONE]":
            chunks.append(json.loads(line[6:]))
    return chunks


def guarded(name: str, step) -> None:
    """Run one group of checks; an error (HTTP or otherwise) is a FAIL instead of ending the test."""
    try:
        step()
    except urllib.error.HTTPError as e:
        check(name, False, f"HTTP {e.code}: {e.read().decode(errors='replace')[:300]}")
    except Exception as e:  # noqa: BLE001 - report anything, keep going
        check(name, False, f"{type(e).__name__}: {e}")


def reasoning_of(msg: dict) -> str:
    return msg.get("reasoning") or msg.get("reasoning_content") or ""


def show(label: str, text: str) -> None:
    """Print the start and end of a model's text, so the job output shows whether it's language or noise."""
    sample = repr(text) if len(text) <= 240 else f"{text[:160]!r} … {text[-80:]!r}"
    print(f"      {label} ({len(text)} chars): {sample}")


def chat(messages: list, **extra) -> tuple[dict, float]:
    t = time.time()
    out = call("/chat/completions", {"model": MODEL, "messages": messages, "tools": TOOLS, "max_tokens": 8192, **extra})
    return out, time.time() - t


# 1. API key and model list
try:
    call("/models", key=None)
    check("key required", False, "/v1/models answered without a key")
except urllib.error.HTTPError as e:
    check("key required", e.code == 401, f"HTTP {e.code} without a key")


def models_listed() -> None:
    models = call("/models")
    ids = [m["id"] for m in models.get("data", [])]
    check("model listed", MODEL in ids,
          ", ".join(f"{m['id']} (max_model_len {m.get('max_model_len')})" for m in models["data"]))


guarded("model listed", models_listed)

# 2. A question with one right answer, without tools. 4096 tokens leave room for reasoning (Qwen and GLM need a few
#    hundred for this); noise at about 90 tokens/s fills them in under a minute.
sensible = False
first_reasoning, first_content = "", ""


def sensible_answer() -> None:
    global sensible, first_reasoning, first_content
    t = time.time()
    out = call("/chat/completions", {"model": MODEL, "max_tokens": 4096, "messages": [
        {"role": "user", "content": "What is 17 + 25? Reply with just the number."}]})
    choice = out["choices"][0]
    m = choice["message"]
    content, reasoning = m.get("content") or "", reasoning_of(m)
    tokens = (out.get("usage") or {}).get("completion_tokens") or 0
    sensible = "42" in content
    first_reasoning, first_content = reasoning, content
    check("sensible answer (17 + 25 = 42)", sensible,
          f"finish_reason {choice.get('finish_reason')}, {tokens} tokens in {time.time() - t:.0f} s, "
          f"{(len(content) + len(reasoning)) / max(tokens, 1):.1f} characters per token (English text: about 4)")
    show("reasoning", reasoning)
    show("answer", content)


guarded("sensible answer (17 + 25 = 42)", sensible_answer)
if not sensible:
    print(f"smoke test {MODEL}: NO SENSIBLE ANSWER, so the other checks were skipped")
    sys.exit(3)

# 3. A tool call
messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": ASK}]
calls, msg = [], {}


def tool_call() -> None:
    global calls, msg
    out, secs = chat(messages)
    choice = out["choices"][0]
    msg = choice["message"]
    calls = msg.get("tool_calls") or []
    args = {}
    if calls:
        try:
            args = json.loads(calls[0]["function"]["arguments"])
        except ValueError:
            pass
    check("tool call arrives as a tool call",
          bool(calls) and calls[0]["function"]["name"] == "read_file" and "path" in args,
          f"finish_reason {choice.get('finish_reason')}, {len(calls)} call(s), arguments {calls[0]['function']['arguments'] if calls else '-'}")
    if not calls:
        show("reasoning", reasoning_of(msg))
        show("content", msg.get("content") or "")
    text = (msg.get("content") or "") + reasoning_of(msg)
    check("no tool-call markup left in text or reasoning",
          not any(s in text for s in ("<tool_call>", "</tool_call>", "<arg_key>", "<function=", "<|tool")),
          f"content {len(msg.get('content') or '')} chars, reasoning {len(reasoning_of(msg))} chars")
    # GLM decides itself how long to think: at reasoning effort high it thought just "42" on 17 + 25 and made the tool
    # call without thinking at all (job 3430471). So reasoning in either answer is enough.
    here = reasoning_of(msg)
    check("reasoning returned separately",
          bool(here.strip() or first_reasoning.strip()) and "think>" not in (msg.get("content") or "") + first_content,
          f"{len(here)} chars before the tool call, {len(first_reasoning)} on 17 + 25")
    usage = out.get("usage") or {}
    check("token counts include cached-token detail", "cached_tokens" in (usage.get("prompt_tokens_details") or {}),
          json.dumps(usage))
    print(f"      first request: {secs:.1f} s; metrics: {json.dumps(out.get('metrics'))}")


guarded("tool call", tool_call)

# 4. The conversation continues after the tool result
def after_tool_result() -> None:
    messages2 = messages + [
        {"role": "assistant", "content": msg.get("content") or "", "reasoning": reasoning_of(msg), "tool_calls": calls},
        {"role": "tool", "tool_call_id": calls[0]["id"],
         "content": "def parse_config(path):\n    with open(path) as f:\n        return dict(line.split('=', 1) for line in f)\n"},
    ]
    out2, secs = chat(messages2)
    m2 = out2["choices"][0]["message"]
    check("answer after the tool result", bool((m2.get("content") or "").strip()) or bool(m2.get("tool_calls")),
          f"finish_reason {out2['choices'][0].get('finish_reason')}, {secs:.1f} s, content: "
          f"{(m2.get('content') or '').strip()[:100]!r}")


if calls:
    guarded("answer after the tool result", after_tool_result)

# 5. Prefix caching: the same long prompt twice. The filler is a made-up file listing of about 6k tokens, so the
#    prompt spans several of the hybrid models' cache blocks (about 1k tokens each).
FILLER = "Repository files:\n" + "\n".join(
    f"src/module_{i:03d}/component_{j}.py  ({(i * 37 + j * 11) % 900 + 100} lines)" for i in range(150) for j in range(4))


def prefix_caching() -> None:
    long_messages = [{"role": "system", "content": SYSTEM + "\n\n" + FILLER}, {"role": "user", "content": ASK}]
    first, _ = chat(long_messages)
    again, _ = chat(long_messages)
    prompt = again["usage"]["prompt_tokens"]
    cached = ((again.get("usage") or {}).get("prompt_tokens_details") or {}).get("cached_tokens") or 0
    check("prefix caching", cached > 0, f"{cached} of {prompt} prompt tokens cached when the same prompt comes again")


guarded("prefix caching", prefix_caching)

# 6. Streaming, as OpenCode uses it
def streaming() -> None:
    chunks = call("/chat/completions", {"model": MODEL, "messages": messages, "tools": TOOLS, "max_tokens": 8192,
                                         "stream": True, "stream_options": {"include_usage": True}}, stream=True)
    deltas = [c["choices"][0]["delta"] for c in chunks if c.get("choices")]
    streamed_calls = [d for d in deltas if d.get("tool_calls")]
    last_usage = next((c["usage"] for c in reversed(chunks) if c.get("usage")), None)
    check("streamed tool call", bool(streamed_calls), f"{len(chunks)} chunks, {len(streamed_calls)} with tool-call pieces")
    check("streamed token counts in the last chunk", bool(last_usage), json.dumps(last_usage))


guarded("streaming", streaming)

print(f"smoke test {MODEL}: {'ALL PASS' if not failed else f'{failed} FAIL'}")
sys.exit(1 if failed else 0)
