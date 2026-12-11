"""Feasibility test: Gemini Live Translate, English audio -> Azerbaijani speech."""
import asyncio, base64, json, os, sys, time, wave
import numpy as np
import soxr
from google import genai
from google.genai import types
import websockets

KEY = os.environ["GEMINI_API_KEY"]
MODEL = "gemini-4-live-translate"
WS_URL = (
    "wss://generativelanguage.googleapis.com/ws/"
    "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
    f"?key={KEY}"
)

EN_TEXT = (
    "Hello everyone and welcome back to the channel. Today we are looking at a completely "
    "new technology that will change how we work with computers. Let me show you the first "
    "demo, and then we will talk about the results."
)


def gen_english_pcm() -> bytes:
    import soundfile as sf

    data, sr = sf.read("en_test.mp3", dtype="int16")
    if data.ndim > 1:
        data = data[:, 0]
    if sr != 24000:
        data = soxr.resample(data.astype(np.float32), sr, 24000)
        data = np.clip(data, -32768, 32767).astype(np.int16)
    print("english clip:", len(data) / 24000, "s @", 24000)
    return data.tobytes()


def write_wav(path: str, pcm: bytes, rate: int) -> None:
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)


async def main() -> None:
    en24 = gen_english_pcm()
    write_wav("en_input.wav", en24, 24000)
    # 24k -> 16k for the Live API input
    x = np.frombuffer(en24, dtype=np.int16).astype(np.float32)
    en16 = soxr.resample(x, 24000, 16000)
    en16_pcm = np.clip(en16, -32768, 32767).astype(np.int16).tobytes()
    print(f"input: {len(en24)/2/24000:.1f}s @24k -> {len(en16_pcm)/2/16000:.1f}s @16k")

    out_chunks: list[bytes] = []
    in_transcript: list[str] = []
    out_transcript: list[str] = []
    done = asyncio.Event()

    async with websockets.connect(WS_URL, max_size=None, open_timeout=20) as ws:
        setup = {
            "setup": {
                "model": f"models/{MODEL}",
                "inputAudioTranscription": {},
                "outputAudioTranscription": {},
                "generationConfig": {
                    "responseModalities": ["AUDIO"],
                    "translationConfig": {
                        "targetLanguageCode": "az",
                        "echoTargetLanguage": True,
                    },
                },
            }
        }
        await ws.send(json.dumps(setup))
        first = json.loads(await asyncio.wait_for(ws.recv(), timeout=20))
        if "setupComplete" not in first:
            print("SETUP RESPONSE:", json.dumps(first)[:1500])
            return
        print("setup OK")

        async def receiver():
            try:
                async for raw in ws:
                    msg = json.loads(raw)
                    sc = msg.get("serverContent")
                    if sc:
                        it = sc.get("inputTranscription")
                        if it and it.get("text"):
                            in_transcript.append(it["text"])
                        ot = sc.get("outputTranscription")
                        if ot and ot.get("text"):
                            out_transcript.append(ot["text"])
                        mt = sc.get("modelTurn")
                        if mt:
                            for p in mt.get("parts", []):
                                d = p.get("inlineData") or p.get("inline_data")
                                if d and d.get("data"):
                                    out_chunks.append(base64.b64decode(d["data"]))
                        if sc.get("turnComplete"):
                            done.set()
            except Exception as e:  # noqa: BLE001
                print("receiver ended:", type(e).__name__, e)

        recv_task = asyncio.create_task(receiver())

        chunk = 3200  # 100 ms @ 16 kHz mono s16
        t0 = time.time()
        for i in range(0, len(en16_pcm), chunk):
            part = en16_pcm[i : i + chunk]
            await ws.send(
                json.dumps(
                    {
                        "realtimeInput": {
                            "audio": {
                                "data": base64.b64encode(part).decode(),
                                "mimeType": "audio/pcm;rate=16000",
                            }
                        }
                    }
                )
            )
            await asyncio.sleep(0.1)
        print(f"sent in {time.time()-t0:.1f}s; waiting for translation...")

        # Wait for output to finish (or at most 25 s)
        for _ in range(50):
            if done.is_set():
                break
            await asyncio.sleep(0.5)
        recv_task.cancel()
        try:
            await recv_task
        except asyncio.CancelledError:
            pass

    az = b"".join(out_chunks)
    write_wav("az_output.wav", az, 24000)
    print("STT (input):", "".join(in_transcript)[:400])
    print("AZ  (output):", "".join(out_transcript)[:600])
    print(f"AZ audio: {len(az)/2/24000:.1f}s, {len(az)} bytes -> az_output.wav")
    if not az:
        print("!! NO AUDIO RETURNED")


if __name__ == "__main__":
    asyncio.run(main())
