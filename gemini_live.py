"""Gemini Live Translate websocket client with auto-reconnect."""
from __future__ import annotations

import asyncio
import base64
import json
import time

import websockets

WS_TEMPLATE = (
    "wss://generativelanguage.googleapis.com/ws/"
    "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key={key}"
)


class LiveTranslateClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        target_lang: str,
        on_audio,
        on_text,
        on_status,
        echo_target: bool = True,
    ):
        self.api_key = api_key
        self.model = model
        self.target_lang = target_lang
        self.on_audio = on_audio
        self.on_text = on_text
        self.on_status = on_status
        self.echo_target = echo_target
        self._loop: asyncio.AbstractEventLoop | None = None
        self._queue: asyncio.Queue[bytes] | None = None
        self._task: asyncio.Task | None = None
        self._stopped = False
        self.last_error = ""

    # ---- called from any thread -------------------------------------------
    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._queue = asyncio.Queue(maxsize=120)
        self._task = loop.create_task(self._run())

    def submit(self, pcm: bytes) -> None:
        if self._loop is None or self._queue is None:
            return
        self._loop.call_soon_threadsafe(self._enqueue, pcm)

    def stop(self) -> None:
        if self._loop and self._task:
            self._loop.call_soon_threadsafe(self._task.cancel)

    def _enqueue(self, pcm: bytes) -> None:
        q = self._queue
        if q is None:
            return
        if q.full():  # drop oldest so live audio never lags behind
            try:
                q.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            q.put_nowait(pcm)
        except asyncio.QueueFull:
            pass

    # ---- connections -------------------------------------------------------
    def _setup_message(self, model: str) -> dict:
        return {
            "setup": {
                "model": f"models/{model}",
                "inputAudioTranscription": {},
                "outputAudioTranscription": {},
                "generationConfig": {
                    "responseModalities": ["AUDIO"],
                    "translationConfig": {
                        "targetLanguageCode": self.target_lang,
                        "echoTargetLanguage": self.echo_target,
                    },
                },
            }
        }

    async def _run(self) -> None:
        backoff = 1.0
        first = True
        while not self._stopped:
            try:
                self.on_status("connecting")
                async with websockets.connect(
                    WS_TEMPLATE.format(key=self.api_key),
                    max_size=None,
                    open_timeout=20,
                    ping_interval=20,
                    ping_timeout=20,
                ) as ws:
                    await ws.send(json.dumps(self._setup_message(self.model)))
                    ack = json.loads(await asyncio.wait_for(ws.recv(), timeout=20))
                    if "setupComplete" not in ack:
                        self.last_error = json.dumps(ack)[:400]
                        self.on_status("error")
                        raise RuntimeError(self.last_error)
                    self.on_status("live")
                    backoff = 1.0
                    await self._drain(ws)
                    first = False
            except asyncio.CancelledError:
                break
            except Exception as e:  # noqa: BLE001
                self.last_error = f"{type(e).__name__}: {e}"
                lowered = self.last_error.lower()
                if "api key not valid" in lowered or "api key expired" in lowered \
                        or "permission_denied" in lowered or "unauthenticated" in lowered:
                    self.on_status("fatal")
                    break
                self.on_status("error")
            if self._stopped:
                break
            if first:
                first = False
            self.on_status("reconnecting")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 1.7, 8.0)

    async def _drain(self, ws) -> None:
        assert self._queue is not None
        send_task = asyncio.create_task(self._sender(ws))
        try:
            async for raw in ws:
                msg = json.loads(raw)
                sc = msg.get("serverContent")
                if not sc:
                    continue
                it = sc.get("inputTranscription")
                if it and it.get("text"):
                    self.on_text("in", it["text"])
                ot = sc.get("outputTranscription")
                if ot and ot.get("text"):
                    self.on_text("az", ot["text"])
                turn = sc.get("modelTurn")
                if turn:
                    for part in turn.get("parts", []):
                        inline = part.get("inlineData") or part.get("inline_data")
                        if inline and inline.get("data"):
                            self.on_audio(base64.b64decode(inline["data"]))
        finally:
            send_task.cancel()
            # don't replay stale speech after a reconnect
            while not self._queue.empty():
                try:
                    self._queue.get_nowait()
                except asyncio.QueueEmpty:
                    break

    async def _sender(self, ws) -> None:
        assert self._queue is not None
        while True:
            pcm = await self._queue.get()
            payload = {
                "realtimeInput": {
                    "audio": {
                        "data": base64.b64encode(pcm).decode(),
                        "mimeType": "audio/pcm;rate=16000",
                    }
                }
            }
            await ws.send(json.dumps(payload))
            await asyncio.sleep(0.01)
