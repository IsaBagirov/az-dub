"""Simulate a video: play English to the Windows DEFAULT device (CABLE Input),
capture CABLE Output, and check that Azerbaijani dub comes out."""
import os
import time

import numpy as np
import sounddevice as sd
import soundfile as sf
import soxr

from engine import DubEngine

KEY = os.environ["GEMINI_API_KEY"]


def main() -> int:
    events = []
    engine = DubEngine(
        {
            "api_key": KEY,
            "model": "gemini-4-live-translate",
            "target_language": "az",
            "capture_device": "CABLE Output (VB-Audio Virtual Cable)",
            "output_device": "Speakers (2- High Definition Audio Device)",
            "echo_target": True,
            "debug_wav": "default_route_az.wav",
        },
        on_event=lambda k, d: events.append((k, d)),
    )
    engine.start()
    engine.set_volume(1.0)

    deadline = time.time() + 25
    while time.time() < deadline and engine.status not in ("live", "error"):
        time.sleep(0.25)
    print("status:", engine.status)
    if engine.status != "live":
        print("error:", engine.last_error)
        engine.stop()
        return 2

    default_out = sd.default.device[1]
    info = sd.query_devices(default_out)
    print("default playback:", info["name"])

    data, sr = sf.read("en_test.mp3", dtype="float32")
    if data.ndim > 1:
        data = data[:, 0]
    target_rate = int(info["default_samplerate"])
    if sr != target_rate:
        data = soxr.resample(data, sr, target_rate)
        sr = target_rate

    print(f"playing {len(data)/sr:.1f}s English into the default device ...")
    sd.play(data, sr, device=default_out, blocking=True)
    time.sleep(12)
    engine.stop()

    ins = "".join(d[1] for k, d in events if k == "text" and d[0] == "in")
    az = "".join(d[1] for k, d in events if k == "text" and d[0] == "az")
    print("\nINPUT :", ins[:300] or "(boş)")
    print("AZ    :", az[:400] or "(boş)")

    ok = False
    if os.path.exists("default_route_az.wav"):
        pcm, rate = sf.read("default_route_az.wav", dtype="int16")
        peak = int(np.abs(pcm).max()) if len(pcm) else 0
        voiced = float(np.mean(np.abs(pcm) > 200)) if len(pcm) else 0
        print(f"dub wav: {len(pcm)/rate:.1f}s peak={peak} voiced={voiced:.0%}")
        ok = az.strip() != "" and peak > 2000 and os.path.getsize("default_route_az.wav") > 100000
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
