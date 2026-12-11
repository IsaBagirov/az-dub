"""End-to-end check: English clip -> VB-Cable -> engine -> Azerbaijani dub (debug wav)."""
import os
import sys
import time

import numpy as np
import sounddevice as sd
import soundfile as sf

from engine import DubEngine

KEY = os.environ["GEMINI_API_KEY"]
CABLE = "CABLE Input (VB-Audio Virtual Cable)"
SPEAKERS = "Speakers (2- High Definition Audio Device)"


def cable_output_index() -> int:
    devices = sd.query_devices()
    apis = sd.query_hostapis()
    for i, d in enumerate(devices):
        if d["name"] == CABLE and d["max_output_channels"] > 0 and "WASAPI" in apis[d["hostapi"]]["name"]:
            return i
    raise RuntimeError("CABLE input tapılmadı")


def main() -> int:
    events: list[tuple[str, object]] = []
    engine = DubEngine(
        {
            "api_key": KEY,
            "model": "gemini-4-live-translate",
            "target_language": "az",
            "capture_device": "CABLE Output (VB-Audio Virtual Cable)",
            "output_device": SPEAKERS,
            "debug_wav": "e2e_az.wav",
        },
        on_event=lambda k, d: events.append((k, d)),
    )
    engine.start()
    deadline = time.time() + 25
    while time.time() < deadline:
        if engine.status == "live":
            break
        if engine.status == "error" and engine.last_error:
            print("ERROR:", engine.last_error)
            engine.stop()
            return 2
        time.sleep(0.25)
    print("status:", engine.status)
    if engine.status != "live":
        print("Live session açılmadı")
        engine.stop()
        return 3

    data, sr = sf.read("en_test.mp3", dtype="float32")
    if data.ndim > 1:
        data = data[:, 0]
    cab = cable_output_index()
    cab_rate = int(sd.query_devices(cab)["default_samplerate"])
    if sr != cab_rate:
        import soxr as _soxr

        data = _soxr.resample(data, sr, cab_rate)
        sr = cab_rate
    print(f"playing {len(data)/sr:.1f}s English into VB-Cable ...")
    sd.play(data, sr, device=cab, blocking=True)
    print("playback done, waiting for translation tail ...")
    time.sleep(10)
    engine.stop()

    ins = "".join(d[1] for k, d in events if k == "text" and d[0] == "in")
    az = "".join(d[1] for k, d in events if k == "text" and d[0] == "az")
    print("\nINPUT :", ins[:300])
    print("AZ    :", az[:400] or "(boş)")

    if os.path.exists("e2e_az.wav"):
        pcm, rate = sf.read("e2e_az.wav", dtype="int16")
        peak = int(np.abs(pcm).max()) if len(pcm) else 0
        voiced = float(np.mean(np.abs(pcm) > 200)) if len(pcm) else 0
        print(f"dub wav: {len(pcm)/rate:.1f}s @ {rate}Hz peak={peak} voiced={voiced:.0%}")
    ok = bool(az.strip()) and os.path.exists("e2e_az.wav") and os.path.getsize("e2e_az.wav") > 100000
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
