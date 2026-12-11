"""Glue: capture -> Gemini Live Translate -> speaker output."""
from __future__ import annotations

import asyncio
import threading
import time
import wave

import numpy as np

from audio_io import LoopbackCapture, PcmPlayer, default_output_name
from gemini_live import LiveTranslateClient


class DubEngine:
    def __init__(self, cfg: dict, on_event=None):
        self.cfg = cfg
        self.on_event = on_event or (lambda kind, data: None)
        self.status = "idle"
        self.last_error = ""
        self._loop: asyncio.AbstractEventLoop | None = None
        self._loop_thread: threading.Thread | None = None
        self._capture: LoopbackCapture | None = None
        self._player: PcmPlayer | None = None
        self._client: LiveTranslateClient | None = None
        self._wav: wave.Wave_write | None = None
        self._running = False
        self.latency_ms = 0
        self._last_input_at = 0.0
        self._last_audio_at = 0.0
        self._last_loud_input_at = 0.0
        self._burst_started_at = 0.0

    # ------------------------------------------------------------------ utils
    def _emit(self, kind: str, data) -> None:
        try:
            self.on_event(kind, data)
        except Exception:
            pass

    def _on_status(self, status: str) -> None:
        client = self._client
        if client is not None and client.last_error:
            self.last_error = client.last_error
        if status == "live":
            self.last_error = ""
        self.status = status
        self._emit("status", status)

    # ------------------------------------------------------------------ life
    def start(self) -> None:
        if self._running:
            return
        cfg = self.cfg
        api_key = (cfg.get("api_key") or "").strip()
        if not api_key:
            raise RuntimeError("API açarı boşdur")
        out_name = (cfg.get("output_device") or "").strip() or default_output_name()
        self._player = PcmPlayer(out_name)
        self._player.start()

        if cfg.get("debug_wav"):
            self._wav = wave.open(cfg["debug_wav"], "wb")
            self._wav.setnchannels(1)
            self._wav.setsampwidth(2)
            self._wav.setframerate(24000)

        self._loop = asyncio.new_event_loop()
        self._loop_thread = threading.Thread(
            target=self._loop_main, daemon=True, name="live-loop"
        )
        self._loop_thread.start()

        self._client = LiveTranslateClient(
            api_key=api_key,
            model=cfg.get("model") or "gemini-4-live-translate",
            target_lang=cfg.get("target_language") or "az",
            on_audio=self._on_audio,
            on_text=lambda kind, text: self._emit("text", (kind, text)),
            on_status=self._on_status,
            echo_target=bool(cfg.get("echo_target", True)),
        )
        self._call_soon(self._client.start, self._loop)

        capture_name = (cfg.get("capture_device") or "").strip() or default_output_name()
        self._capture = LoopbackCapture(
            capture_name, self._on_pcm, on_error=self._on_capture_error
        )
        self._capture.start()
        self._running = True
        self._emit("status", "starting")

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        if self._capture:
            self._capture.stop()
            self._capture = None
        if self._loop and self._client:
            try:
                fut = asyncio.run_coroutine_threadsafe(self._shutdown_live(), self._loop)
                fut.result(timeout=4)
            except Exception:
                pass
        self._client = None
        if self._loop:
            try:
                self._loop.call_soon_threadsafe(self._loop.stop)
            except Exception:
                pass
        if self._loop_thread:
            self._loop_thread.join(timeout=3)
            self._loop_thread = None
        self._loop = None
        if self._player:
            self._player.stop()
            self._player = None
        if self._wav:
            try:
                self._wav.close()
            except Exception:
                pass
            self._wav = None
        self._on_status("idle")

    async def _shutdown_live(self) -> None:
        """Cancel the websocket loop and wait for it before the loop is stopped."""
        client = self._client
        if client is None:
            return
        task = client._task
        if task is None:
            return
        task.cancel()
        try:
            await asyncio.wait_for(task, timeout=3)
        except (asyncio.CancelledError, asyncio.TimeoutError, Exception):
            pass

    # --------------------------------------------------------------- internals
    def set_volume(self, value: float) -> None:
        if self._player:
            self._player.volume = max(0.0, min(2.0, float(value)))

    def take_level(self) -> float:
        """Peak level since the last call, 0..1."""
        if not self._player:
            return 0.0
        peak = self._player.peak
        self._player.peak = 0
        return min(1.0, peak / 32768.0)

    def _loop_main(self) -> None:
        assert self._loop is not None
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def _call_soon(self, fn, *args) -> None:
        if self._loop:
            self._loop.call_soon_threadsafe(fn, *args)

    def _on_pcm(self, pcm: bytes) -> None:
        now = time.monotonic()
        self._last_input_at = now
        try:
            samples = np.frombuffer(pcm, dtype=np.int16)
            loud = float(np.abs(samples).mean()) > 350.0 if samples.size else False
        except Exception:
            loud = False
        if loud:
            if now - self._last_loud_input_at > 0.6:
                self._burst_started_at = now
            self._last_loud_input_at = now
        if self._client:
            self._client.submit(pcm)

    def _on_capture_error(self, message: str) -> None:
        self.last_error = message
        self._on_status("error")

    def _on_audio(self, pcm: bytes) -> None:
        now = time.monotonic()
        # first dub audio after a pause = how long the speech start took to come back
        if now - self._last_audio_at > 0.4 and self._burst_started_at:
            lag = now - self._burst_started_at
            if 0.2 <= lag <= 8.0:
                self.latency_ms = int(lag * 1000)
                self._emit("latency", self.latency_ms)
            self._burst_started_at = 0.0
        self._last_audio_at = now
        if self._player:
            self._player.push(pcm)
        if self._wav:
            try:
                self._wav.writeframes(pcm)
            except Exception:
                pass
