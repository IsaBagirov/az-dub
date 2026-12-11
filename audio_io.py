"""Audio I/O: WASAPI capture (incl. VB-Cable) and low-latency PCM playback."""
from __future__ import annotations

import ctypes
import threading
from collections import deque

import numpy as np
import soundcard as sc
import sounddevice as sd
import soxr

TARGET_RATE = 16000   # Live API input
OUTPUT_RATE = 24000   # Live API audio output


def _ensure_com() -> None:
    """WASAPI/soundcard needs COM initialized on the calling thread."""
    try:
        ctypes.windll.ole32.CoInitializeEx(None, 0x2)  # MTA, ignore RPC_E_CHANGED_MODE
    except Exception:
        pass


def list_output_devices() -> list[str]:
    """Output device names, preferring full WASAPI names over truncated MME ones."""
    devices = sd.query_devices()
    apis = sd.query_hostapis()
    order = sorted(
        range(len(devices)),
        key=lambda i: (
            0 if "WASAPI" in apis[devices[i]["hostapi"]]["name"] else 1,
            i,
        ),
    )
    names: list[str] = []
    for i in order:
        dev = devices[i]
        if dev["max_output_channels"] <= 0:
            continue
        name = dev["name"]
        # MME truncates names to 31 chars; skip a name that is a prefix of a full one
        if any(name.startswith(existing) for existing in names):
            continue
        names = [n for n in names if not n.startswith(name)]
        names.append(name)
    return names


def default_output_name() -> str:
    idx = sd.default.device[1]
    if idx is None or idx < 0:
        return ""
    return sd.query_devices(idx)["name"]


def resolve_output_index(name: str) -> int:
    devices = sd.query_devices()
    hostapis = sd.query_hostapis()
    matches = []
    if name:
        for i, dev in enumerate(devices):
            if dev["max_output_channels"] > 0 and dev["name"] == name:
                matches.append(i)
        if not matches:
            for i, dev in enumerate(devices):
                if dev["max_output_channels"] > 0 and name.lower() in dev["name"].lower():
                    matches.append(i)
    for i in matches:
        api = hostapis[devices[i]["hostapi"]]["name"]
        if "WASAPI" in api:
            return i
    if matches:
        return matches[0]
    idx = sd.default.device[1]
    return int(idx) if idx is not None and idx >= 0 else -1


def list_capture_devices() -> list[str]:
    """All recordable endpoints, including loopback monitors of playback devices."""
    _ensure_com()
    names: list[str] = []
    for mic in sc.all_microphones(include_loopback=True):
        label = mic.name
        if label not in names:
            names.append(label)
    return names


class LoopbackCapture(threading.Thread):
    """Captures a device and emits 100 ms 16 kHz mono s16le chunks."""

    def __init__(self, device_name: str, on_chunk, chunk_ms: int = 100, native_rate: int = 48000,
                 on_error=None):
        super().__init__(daemon=True, name="capture")
        self.device_name = device_name
        self.on_chunk = on_chunk
        self.chunk_ms = chunk_ms
        self.native_rate = native_rate
        self.on_error = on_error
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        _ensure_com()
        try:
            self._run()
        except Exception as e:  # noqa: BLE001
            if self.on_error:
                self.on_error(f"{type(e).__name__}: {e}")

    def _run(self) -> None:
        mic = sc.get_microphone(id=self.device_name, include_loopback=True)
        frames = int(self.native_rate * self.chunk_ms / 1000)
        resampler = soxr.ResampleStream(
            self.native_rate, TARGET_RATE, 1, dtype="float32", quality="HQ"
        )
        channels = 2
        try:
            recorder = mic.recorder(samplerate=self.native_rate, channels=2, blocksize=frames)
            recorder.__enter__()
        except Exception:
            channels = 1
            recorder = mic.recorder(samplerate=self.native_rate, channels=1, blocksize=frames)
            recorder.__enter__()
        try:
            while not self._stop.is_set():
                data = recorder.record(numframes=frames)
                if data is None or len(data) == 0:
                    continue
                mono = data.mean(axis=1) if data.ndim > 1 else data
                out = resampler.resample_chunk(mono.astype(np.float32))
                pcm = np.clip(out, -1.0, 1.0)
                self.on_chunk((pcm * 32767.0).astype(np.int16).tobytes())
        finally:
            try:
                recorder.__exit__(None, None, None)
            except Exception:
                pass


class PcmPlayer:
    """Plays 24 kHz mono s16le with a bounded buffer (drops oldest when lagging)."""

    def __init__(self, device_name: str, max_buffer_sec: float = 3.0):
        self.device_name = device_name
        self._chunks: deque[np.ndarray] = deque()
        self._buffered = 0
        self._max = int(OUTPUT_RATE * max_buffer_sec)
        self._stream: sd.OutputStream | None = None
        self.underruns = 0
        self.peak = 0
        self._device_rate = OUTPUT_RATE
        self._resampler = None
        self.volume = 1.0

    def start(self) -> None:
        idx = resolve_output_index(self.device_name)
        if idx < 0:
            raise RuntimeError("Çıxış audio cihazı tapılmadı")
        try:
            self._device_rate = int(sd.query_devices(idx)["default_samplerate"])
        except Exception:
            self._device_rate = 48000
        if self._device_rate <= 0:
            self._device_rate = 48000
        self._resampler = soxr.ResampleStream(
            OUTPUT_RATE, self._device_rate, 1, dtype="int16", quality="HQ"
        )
        self._max = int(self._device_rate * 3.0)
        self._stream = sd.OutputStream(
            device=idx,
            samplerate=self._device_rate,
            channels=1,
            dtype="int16",
            blocksize=max(256, int(self._device_rate * 0.05)),
            callback=self._callback,
        )
        self._stream.start()

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None

    def push(self, pcm: bytes) -> None:
        arr = np.frombuffer(pcm, dtype=np.int16)
        if arr.size == 0:
            return
        if self._resampler is not None and self._device_rate != OUTPUT_RATE:
            arr = self._resampler.resample_chunk(arr)
        if arr.size == 0:
            return
        self._chunks.append(arr)
        self._buffered += arr.size
        while self._buffered > self._max and self._chunks:
            old = self._chunks.popleft()
            self._buffered -= old.size

    def clear(self) -> None:
        self._chunks.clear()
        self._buffered = 0

    def _callback(self, outdata, frames, time_info, status) -> None:  # pragma: no cover
        need = frames
        written = 0
        while written < need and self._chunks:
            head = self._chunks[0]
            take = min(need - written, head.size)
            outdata[written : written + take, 0] = head[:take]
            written += take
            if take == head.size:
                self._chunks.popleft()
            else:
                self._chunks[0] = head[take:]
            self._buffered -= take
        if written < need:
            outdata[written:, 0] = 0
            if self._buffered == 0:
                self.underruns += 1
        if written:
            self.peak = max(self.peak, int(np.abs(outdata[:written]).max()))
            if self.volume != 1.0:
                scaled = outdata[:written, 0].astype(np.float32) * self.volume
                outdata[:written, 0] = np.clip(scaled, -32768, 32767).astype(np.int16)
