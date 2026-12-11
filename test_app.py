"""Drive the real GUI: start dubbing, play English into the default device,
read back the Azerbaijani subtitle, then stop. Prints a structural report."""
import threading
import time

import sounddevice as sd
import soundfile as sf
import soxr

from app import AUTO_OUT, App


def play_default() -> None:
    idx = sd.query_devices(kind="output")["index"]
    info = sd.query_devices(idx)
    data, sr = sf.read("en_test.mp3", dtype="float32")
    if data.ndim > 1:
        data = data[:, 0]
    rate = int(info["default_samplerate"])
    if sr != rate:
        data = soxr.resample(data, sr, rate)
        sr = rate
    sd.play(data, sr, device=idx, blocking=True)


def geometry(app, widget) -> str:
    widget.update_idletasks()
    x = widget.winfo_rootx() - app.winfo_rootx()
    y = widget.winfo_rooty() - app.winfo_rooty()
    return f"{widget.winfo_width()}x{widget.winfo_height()} @ {x},{y}"


def main() -> int:
    app = App()
    app.update()
    print("window:", app.winfo_width(), "x", app.winfo_height())
    print("status chip:", app.status_chip.cget("text"))
    print("capture:", app.capture_var.get())
    print("output:", app.output_var.get())
    print("gear/buttons:", [w.cget("text") for w in app.winfo_children() if isinstance(w, __import__("tkinter").Button)])
    print("az label:", geometry(app, app.az_label))
    print("orig label:", geometry(app, app.orig_label))
    print("start button:", geometry(app, app.start_btn))

    assert "CABLE Output" in app.capture_var.get(), "capture default wrong"
    assert app.output_var.get() in ("", AUTO_OUT) or "Speakers" in app.output_var.get()

    app.start()
    app.update()
    assert app.engine is not None, "engine did not start"
    print("started, chip:", app.status_chip.cget("text"), "| dub ->", app._dub_output)

    t0 = time.time()
    while time.time() - t0 < 25 and app.engine.status not in ("live", "error"):
        app.update()
        time.sleep(0.05)
    print("engine status:", app.engine.status, app.engine.last_error or "")
    if app.engine.status != "live":
        app.destroy()
        return 2

    threading.Thread(target=play_default, daemon=True).start()

    t0 = time.time()
    while time.time() - t0 < 50:
        app.update()
        if len(app.az_text.strip()) > 40:
            break
        time.sleep(0.05)

    app.update()
    print("orig  :", app.orig_text.strip()[:200] or "(boş)")
    print("az    :", app.az_text.strip()[:300] or "(boş)")
    print("chip  :", app.status_chip.cget("text"))
    print("latency:", app.latency_label.cget("text"))
    print("az label now:", geometry(app, app.az_label))
    print("level bar width:", app.level_canvas.coords(app.level_bar)[2])

    ok = len(app.az_text.strip()) > 40
    app.stop()
    app.update()
    print("after stop chip:", app.status_chip.cget("text"), "engine:", app.engine)
    app.destroy()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
