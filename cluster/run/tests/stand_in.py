"""A stand-in for both model servers in the study's cluster check (check_study.py, ticket 21): no GPU. It can crash and
come back, as a server job does that dies and is followed by the next one.

It plays the frontier agent of a trial whose task text ends with "AT-STUDY {seconds}": its first answer is a shell call
that sleeps that long, its second the closing text. The agent then asks the server again after that many seconds, and
not before: whether it notices an outage depends on them alone."""

import asyncio
import re
from pathlib import Path

from aiohttp import web

from backend.tests.scripted_model import GLM_MODEL, QWEN_MODEL, stream
from parser.prompts import text_of

NAP = re.compile(r"AT-STUDY (\d+)")
MODELS = {"glm": GLM_MODEL, "qwen": QWEN_MODEL}


def nap_in(messages: list[dict]) -> int:
    first = next((text_of(m) for m in messages if m.get("role") == "user"), "")
    return int(hit[1]) if (hit := NAP.search(first)) else 1


class StandIn:
    def __init__(self, addresses: Path, job: str):
        self.naps = 0  # how many shell calls it has answered with
        self._addresses = addresses
        self._job = job  # the Slurm job its address files name
        self._runner: web.AppRunner | None = None

    async def _chat(self, request: web.Request) -> web.StreamResponse:
        body = await request.json()
        messages = body.get("messages") or []
        if not body.get("stream"):  # the runner asks whether the server answers (run/gate.py)
            return web.json_response({"choices": [{"message": {"role": "assistant", "content": "H"}}]})
        if any(m.get("role") == "assistant" for m in messages):
            text, calls = "Done.", []
        else:
            self.naps += 1
            nap = nap_in(messages)
            args = {"command": f"sleep {nap}", "description": f"Sleep {nap} seconds", "timeout": 600_000}
            text, calls = "", [(f"call_nap_{self.naps}", "bash", args)]
        response = web.StreamResponse(headers={"Content-Type": "text/event-stream; charset=utf-8"})
        await response.prepare(request)
        for piece in stream(body.get("model") or "", text, calls):
            await response.write(piece)
        await response.write_eof()
        return response

    async def _models(self, request: web.Request) -> web.Response:
        model = MODELS[request.match_info["server"]]
        return web.json_response({"object": "list", "data": [{"id": model, "object": "model"}]})

    async def start(self) -> None:
        """Listen on a new port, and write the address files, as serve/serve.sh does once its servers answer."""
        app = web.Application(client_max_size=64 * 2**20)
        app.router.add_post("/{server:glm|qwen}/v1/chat/completions", self._chat)
        app.router.add_get("/{server:glm|qwen}/v1/models", self._models)
        self._runner = web.AppRunner(app, access_log=None, shutdown_timeout=1)
        await self._runner.setup()
        await web.TCPSite(self._runner, "127.0.0.1", 0).start()
        self._addresses.mkdir(parents=True, exist_ok=True)
        for server, model in MODELS.items():
            lines = [f"JOB={self._job}", "NODE=127.0.0.1", f"MODEL={model}", "SMOKE_TEST=stand-in",
                     f"URL=http://127.0.0.1:{self._runner.addresses[0][1]}/{server}/v1"]  # fmt: skip
            (self._addresses / f"{server}.address").write_text("\n".join(lines) + "\n")

    async def crash(self) -> None:
        for server in MODELS:
            (self._addresses / f"{server}.address").unlink(missing_ok=True)
        if self._runner is not None:
            await self._runner.cleanup()
        self._runner = None

    async def wait_for_naps(self, naps: int, timeout: float) -> bool:
        """Wait until that many trials have had their first answer, and sleep."""
        for _ in range(round(timeout * 5)):
            if self.naps >= naps:
                return True
            await asyncio.sleep(0.2)
        return False
