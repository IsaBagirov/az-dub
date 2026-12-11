"""Canlı Azərbaycan dublu — desktop app (tkinter).

Windows default playback -> "CABLE Input (VB-Audio Virtual Cable)"
This app captures "CABLE Output" and plays the Azerbaijani dub on real speakers.
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from audio_io import list_capture_devices, list_output_devices
from engine import DubEngine

APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
ROUTE_SCRIPT = os.path.join(APP_DIR, "route_audio.ps1")
AUTO_OUT = "Avtomatik (default cihaz)"
CREATE_NO_WINDOW = 0x08000000

DEFAULTS = {
    "api_key": "",
    "model": "gemini-4-live-translate",
    "target_language": "az",
    "capture_device": "",
    "output_device": "",
    "volume": 1.0,
    "echo_target": True,
}

BG = "#0b0d12"
CARD = "#161a23"
CARD_2 = "#1e2330"
TEXT = "#e9edf5"
MUTED = "#8d96a8"
ACCENT = "#34a07a"
DANGER = "#c95555"
WARN = "#d8a13f"

LANG_NAMES = {
    "az": "Azərbaycan",
    "tr": "Türk",
    "en": "İngilis",
    "ru": "Rus",
    "de": "Alman",
    "fr": "Fransız",
    "es": "İspan",
    "it": "İtalyan",
    "pt": "Portuqal",
    "nl": "Niderland",
    "pl": "Polyak",
    "uk": "Ukrayna",
    "el": "Yunan",
    "sv": "İsveç",
    "no": "Norveç",
    "da": "Danimarka",
    "fi": "Fin",
    "cs": "Çex",
    "ro": "Rumın",
    "hu": "Macar",
    "bg": "Bolqar",
    "sr": "Serb",
    "hr": "Xorvat",
    "sk": "Slovak",
    "ar": "Ərəb",
    "fa": "Fars",
    "he": "İvrit",
    "hi": "Hind",
    "ur": "Urdu",
    "bn": "Benqal",
    "id": "İndoneziya",
    "ms": "Malay",
    "th": "Tay",
    "vi": "Vyetnam",
    "ja": "Yapon",
    "ko": "Koreya",
    "zh": "Çin (Mandarin)",
}

STATUS_VIEW = {
    "idle": ("Dayanıb", MUTED),
    "starting": ("Başlayır…", WARN),
    "connecting": ("Qoşulur…", WARN),
    "live": ("CANLI", ACCENT),
    "reconnecting": ("Yenidən qoşulur…", WARN),
    "error": ("Xəta", DANGER),
    "fatal": ("Xəta", DANGER),
}


def friendly_error(text: str) -> str:
    low = (text or "").lower()
    if "api key not valid" in low or "api key expired" in low:
        return "API açarı etibarsızdır — ⚙ bölməsində yeni açar daxil edin"
    if "permission_denied" in low or "unauthenticated" in low:
        return "İcazə yoxdur — açar məhdudlaşdırılıb və ya layihəyə bağlanmayıb"
    if "resource_exhausted" in low or "quota" in low or "429" in low:
        return "API kvotası bitib — bir az sonra yenidən cəhd edin"
    if "timeout" in low or "timed out" in low:
        return "Şəbəkə cavab vermir — interneti yoxlayın"
    if not text:
        return "Bağlantı xətası"
    return text[:140]


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    cfg["api_key"] = (os.environ.get("GEMINI_API_KEY") or cfg.get("api_key") or "").strip()
    return cfg


def save_config(cfg: dict) -> None:
    data = {k: cfg.get(k, v) for k, v in DEFAULTS.items()}
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def pick_default(items: list[str], needle: str) -> str:
    for item in items:
        if needle.lower() in item.lower():
            return item
    return items[0] if items else ""


def run_route(mode: str, name: str = "") -> tuple[str, str]:
    """Switch the Windows default playback device. Returns (previous, current)."""
    cmd = [
        "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", ROUTE_SCRIPT, "-Mode", mode,
    ]
    if name:
        cmd += ["-Name", name]
    res = subprocess.run(
        cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=90,
        creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if res.returncode != 0:
        raise RuntimeError((res.stderr or res.stdout or "yönləndirmə alınmadı").strip()[:400])
    prev = current = ""
    for line in res.stdout.splitlines():
        line = line.strip()
        if line.startswith("PREV="):
            prev = line[len("PREV="):].strip()
        elif line.startswith("DEFAULT="):
            current = line[len("DEFAULT="):].strip()
    return prev, current


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.cfg = load_config()
        self.engine: DubEngine | None = None
        self.events: queue.Queue = queue.Queue()
        self.capture_list: list[str] = []
        self.output_list: list[str] = []
        self.orig_text = ""
        self.az_text = ""
        self.level = 0.0
        self._prev_default = ""
        self._dub_output = ""
        self._fatal_handled = False

        self.title("Canlı Azərbaycan Dublu")
        self.geometry("620x660")
        self.minsize(560, 600)
        self.configure(bg=BG)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        self._init_style()
        self._build_ui()
        self.refresh_devices()
        self.after(80, self._poll_events)
        self.after(120, self._poll_level)

    # ------------------------------------------------------------------ style
    def _init_style(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(
            "Dark.TCombobox",
            fieldbackground=CARD_2,
            background=CARD_2,
            foreground=TEXT,
            arrowcolor=TEXT,
            bordercolor=CARD_2,
            lightcolor=CARD_2,
            darkcolor=CARD_2,
            padding=6,
        )
        style.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", CARD_2)],
            foreground=[("readonly", TEXT)],
            selectbackground=[("readonly", CARD_2)],
            selectforeground=[("readonly", TEXT)],
        )
        style.configure(
            "Dark.Horizontal.TScale",
            background=CARD,
            troughcolor=CARD_2,
            bordercolor=CARD,
            lightcolor=ACCENT,
            darkcolor=ACCENT,
        )
        self.option_add("*TCombobox*Listbox.background", CARD_2)
        self.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.option_add("*TCombobox*Listbox.selectForeground", "#08120d")

    # --------------------------------------------------------------------- ui
    def _card(self, parent) -> tk.Frame:
        frame = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground="#242a36")
        return frame

    def _build_ui(self) -> None:
        pad = 18
        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=pad, pady=(pad, 10))

        tk.Label(
            head, text="Canlı Azərbaycan Dublu", bg=BG, fg=TEXT,
            font=("Segoe UI Semibold", 17),
        ).pack(side="left")

        self.status_chip = tk.Label(
            head, text="Dayanıb", bg=MUTED, fg="#0b0d12",
            font=("Segoe UI Semibold", 9), padx=12, pady=4,
        )
        self.status_chip.pack(side="right")

        # devices -------------------------------------------------------
        dev = self._card(self)
        dev.pack(fill="x", padx=pad, pady=(0, 10))
        inner = tk.Frame(dev, bg=CARD)
        inner.pack(fill="x", padx=14, pady=12)
        inner.columnconfigure(1, weight=1)

        tk.Label(inner, text="Mənbə (tutulan səs)", bg=CARD, fg=MUTED,
                 font=("Segoe UI", 9)).grid(row=0, column=0, sticky="w", pady=(0, 4))
        self.capture_var = tk.StringVar()
        self.capture_box = ttk.Combobox(
            inner, textvariable=self.capture_var, state="readonly",
            style="Dark.TCombobox", font=("Segoe UI", 9),
        )
        self.capture_box.grid(row=1, column=0, columnspan=2, sticky="we", pady=(0, 10))

        tk.Label(inner, text="Çıxış (dub dinamiki)", bg=CARD, fg=MUTED,
                 font=("Segoe UI", 9)).grid(row=2, column=0, sticky="w", pady=(0, 4))
        self.output_var = tk.StringVar()
        self.output_box = ttk.Combobox(
            inner, textvariable=self.output_var, state="readonly",
            style="Dark.TCombobox", font=("Segoe UI", 9),
        )
        self.output_box.grid(row=3, column=0, sticky="we", pady=(0, 2))

        refresh = tk.Button(
            inner, text="↻", command=self.refresh_devices, bg=CARD_2, fg=TEXT,
            relief="flat", font=("Segoe UI", 11), width=3, cursor="hand2",
            activebackground="#2a3040", activeforeground=TEXT, bd=0,
        )
        refresh.grid(row=3, column=1, sticky="e", padx=(8, 0), pady=(0, 2))

        vol_row = tk.Frame(dev, bg=CARD)
        vol_row.pack(fill="x", padx=14, pady=(0, 12))
        tk.Label(vol_row, text="Səs", bg=CARD, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="left")
        self.volume_var = tk.DoubleVar(value=float(self.cfg.get("volume", 1.0)))
        scale = ttk.Scale(
            vol_row, from_=0.0, to=1.5, variable=self.volume_var,
            orient="horizontal", style="Dark.Horizontal.TScale", command=self._on_volume,
        )
        scale.pack(side="left", fill="x", expand=True, padx=10)
        self.vol_label = tk.Label(vol_row, text="100%", bg=CARD, fg=MUTED,
                                  font=("Segoe UI", 9), width=5)
        self.vol_label.pack(side="left")

        # start button --------------------------------------------------
        self.start_btn = tk.Button(
            self, text="Dublu başlat", command=self.toggle,
            bg=ACCENT, fg="#06110c", relief="flat",
            font=("Segoe UI Semibold", 13), cursor="hand2",
            activebackground="#3fb489", activeforeground="#06110c",
            bd=0, padx=20, pady=12,
        )
        self.start_btn.pack(fill="x", padx=pad, pady=(0, 10))

        # subtitles -----------------------------------------------------
        subs = self._card(self)
        subs.pack(fill="both", expand=True, padx=pad, pady=(0, 10))
        tk.Label(subs, text="ORİJİNAL", bg=CARD, fg=MUTED,
                 font=("Segoe UI Semibold", 8)).pack(anchor="w", padx=14, pady=(10, 0))
        self.orig_label = tk.Label(
            subs, text="—", bg=CARD, fg="#9aa4b8", font=("Segoe UI", 10),
            wraplength=540, justify="left", anchor="nw",
        )
        self.orig_label.pack(fill="x", padx=14, pady=(2, 8))

        tk.Frame(subs, bg="#242a36", height=1).pack(fill="x", padx=14)

        tk.Label(subs, text="AZƏRBAYCAN", bg=CARD, fg=ACCENT,
                 font=("Segoe UI Semibold", 8)).pack(anchor="w", padx=14, pady=(8, 0))
        self.az_label = tk.Label(
            subs, text="Dubl mətni burada görünəcək…", bg=CARD, fg=TEXT,
            font=("Segoe UI", 13), wraplength=540, justify="left", anchor="nw",
        )
        self.az_label.pack(fill="both", expand=True, padx=14, pady=(2, 12))

        # footer --------------------------------------------------------
        foot = tk.Frame(self, bg=BG)
        foot.pack(fill="x", padx=pad, pady=(0, 12))

        self.hint_label = tk.Label(
            foot, text="Windows səsi “CABLE Input” cihazına yönəlməlidir",
            bg=BG, fg=MUTED, font=("Segoe UI", 8), anchor="w",
        )
        self.hint_label.pack(side="left")

        self.level_canvas = tk.Canvas(foot, width=90, height=6, bg=CARD_2,
                                      highlightthickness=0)
        self.level_canvas.pack(side="right")
        self.level_bar = self.level_canvas.create_rectangle(0, 0, 0, 6, fill=ACCENT, width=0)

        self.latency_label = tk.Label(foot, text="", bg=BG, fg=MUTED,
                                      font=("Segoe UI", 8))
        self.latency_label.pack(side="right", padx=(0, 10))

        gear = tk.Button(
            foot, text="⚙", command=self.open_settings, bg=BG, fg=MUTED, bd=0,
            relief="flat", font=("Segoe UI", 11), cursor="hand2",
            activebackground=BG, activeforeground=TEXT,
        )
        gear.pack(side="right", padx=(0, 12))

    # ----------------------------------------------------------------- helpers
    def refresh_devices(self) -> None:
        try:
            self.capture_list = list_capture_devices()
            self.output_list = list_output_devices()
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Audio cihazları", f"Cihazlar oxunmadı:\n{exc}")
            return

        self.capture_box["values"] = self.capture_list
        self.output_box["values"] = [AUTO_OUT] + self.output_list

        cap = self.cfg.get("capture_device") or pick_default(
            self.capture_list, "CABLE Output"
        )
        if cap not in self.capture_list:
            cap = pick_default(self.capture_list, "CABLE Output")
        self.capture_var.set(cap)
        self.cfg["capture_device"] = cap

        out = self.cfg.get("output_device") or ""
        if out not in self.output_list:
            out = AUTO_OUT
        self.output_var.set(out)

    def _on_volume(self, _value=None) -> None:
        try:
            value = float(self.volume_var.get())
        except Exception:
            return
        self.cfg["volume"] = value
        self.vol_label.configure(text=f"{int(value * 100)}%")
        if self.engine:
            self.engine.set_volume(value)

    def _set_status(self, status: str) -> None:
        text, color = STATUS_VIEW.get(status, (status, MUTED))
        self.status_chip.configure(text=text, bg=color)

    # ------------------------------------------------------------------ engine
    def toggle(self) -> None:
        if self.engine is None:
            self.start()
        else:
            self.stop()

    def start(self) -> None:
        if not (self.cfg.get("api_key") or "").strip():
            if not self.open_settings(first_run=True):
                return

        self._fatal_handled = False
        self._set_status("starting")
        self.update_idletasks()

        choice = (self.output_var.get() or "").strip()
        try:
            prev, _ = run_route("cable")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(
                "Səs yönləndirməsi",
                "Windows-un default səs cihazı CABLE-ə keçirilə bilmədi.\n"
                f"{exc}\n\nVB-Cable quraşdırılıbmı?",
            )
            self._set_status("idle")
            return

        self._prev_default = prev if prev and "CABLE" not in prev.upper() else ""
        if choice and choice != AUTO_OUT and "CABLE" not in choice.upper():
            out = choice
        elif self._prev_default:
            out = self._prev_default
        else:
            out = self.cfg.get("output_device") or pick_default(self.output_list, "Speakers")
        self._dub_output = out
        if not self._prev_default and "CABLE" not in out.upper():
            # default was already CABLE; restore to the dub device after stop
            self._prev_default = out

        self.cfg["capture_device"] = self.capture_var.get()
        self.cfg["output_device"] = "" if choice in ("", AUTO_OUT) else out
        try:
            save_config(self.cfg)
        except Exception:
            pass

        self.orig_text = ""
        self.az_text = ""
        self.orig_label.configure(text="—")
        self.az_label.configure(text="Dinlənir…")
        self.hint_label.configure(
            text=f"Dub → {out}  •  orijinal səs CABLE-də qalır (eşidilmir)",
            fg=MUTED,
        )

        cfg = dict(self.cfg)
        cfg["capture_device"] = self.capture_var.get()
        cfg["output_device"] = out
        engine = DubEngine(cfg, on_event=self._on_engine_event)
        try:
            engine.start()
            engine.set_volume(float(self.cfg.get("volume", 1.0)))
        except Exception as exc:  # noqa: BLE001
            engine.stop()
            self._restore_default()
            messagebox.showerror("Başlatma alınmadı", str(exc))
            self._set_status("error")
            return

        self.engine = engine
        self.start_btn.configure(
            text="Dayandır", bg=DANGER, activebackground="#d96a6a",
            fg="#160505", activeforeground="#160505",
        )

    def _restore_default(self) -> None:
        if not self._prev_default:
            return
        target, self._prev_default = self._prev_default, ""
        try:
            _, current = run_route("restore", target)
            if "CABLE" in current.upper():
                run_route("speakers")
        except Exception:
            # a naming mismatch must never leave the PC silent on the virtual cable
            try:
                run_route("speakers")
            except Exception:
                pass

    def _handle_fatal(self) -> None:
        message = friendly_error(self.engine.last_error) if self.engine else "Bağlantı xətası"
        self.stop()
        self._fatal_handled = False
        messagebox.showerror("Bağlantı xətası", message)

    def stop(self) -> None:
        engine, self.engine = self.engine, None
        if engine:
            try:
                engine.stop()
            except Exception:
                pass
        self._restore_default()
        self.level = 0.0
        self._set_status("idle")
        self.start_btn.configure(
            text="Dublu başlat", bg=ACCENT, activebackground="#3fb489",
            fg="#06110c", activeforeground="#06110c",
        )
        self.latency_label.configure(text="")
        self.hint_label.configure(
            text="Windows səsi “CABLE Input” cihazına yönəlməlidir", fg=MUTED
        )

    def _on_engine_event(self, kind, data) -> None:
        self.events.put((kind, data))

    # -------------------------------------------------------------------- poll
    def _poll_events(self) -> None:
        try:
            while True:
                kind, data = self.events.get_nowait()
                if kind == "status":
                    self._set_status(data)
                    if data in ("error", "fatal") and self.engine:
                        self.hint_label.configure(
                            text=friendly_error(self.engine.last_error), fg=DANGER
                        )
                    if data == "fatal" and self.engine and not self._fatal_handled:
                        self._fatal_handled = True
                        self.after(60, self._handle_fatal)
                elif kind == "text":
                    which, text = data
                    if which == "in":
                        self.orig_text = (self.orig_text + text)[-260:]
                        self.orig_label.configure(text=self.orig_text.strip() or "—")
                    else:
                        self.az_text = (self.az_text + text)[-420:]
                        self.az_label.configure(text=self.az_text.strip())
                elif kind == "latency":
                    self.latency_label.configure(text=f"gecikmə ~{int(data)} ms")
        except queue.Empty:
            pass
        self.after(80, self._poll_events)

    def _poll_level(self) -> None:
        if self.engine:
            level = self.engine.take_level()
            self.level = max(level, self.level * 0.75)
        else:
            self.level = 0.0
        width = 90 * min(1.0, self.level * 1.6)
        self.level_canvas.coords(self.level_bar, 0, 0, width, 6)
        self.after(120, self._poll_level)

    # ---------------------------------------------------------------- settings
    def open_settings(self, first_run: bool = False) -> bool:
        dlg = tk.Toplevel(self)
        dlg.title("Parametrlər")
        dlg.configure(bg=BG)
        dlg.geometry("560x420")
        dlg.transient(self)
        dlg.grab_set()
        dlg.resizable(False, False)

        body = tk.Frame(dlg, bg=BG)
        body.pack(fill="both", expand=True, padx=20, pady=18)

        # --- API key (ön planda) ------------------------------------------
        key_card = tk.Frame(body, bg=CARD_2, highlightthickness=1, highlightbackground=ACCENT)
        key_card.pack(fill="x", pady=(0, 14))
        key_inner = tk.Frame(key_card, bg=CARD_2)
        key_inner.pack(fill="x", padx=12, pady=10)

        tk.Label(
            key_inner, text="1) Gemini API açarını yapışdırın (məcburi)",
            bg=CARD_2, fg=TEXT, font=("Segoe UI Semibold", 10),
        ).pack(anchor="w")
        tk.Label(
            key_inner,
            text="Açarı burada alın:  aistudio.google.com/apikey   (Google hesabı ilə, pulsuz)",
            bg=CARD_2, fg="#8fd9bf", font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(2, 6))
        key_var = tk.StringVar(value=self.cfg.get("api_key", ""))
        key_entry = tk.Entry(
            key_inner, textvariable=key_var, show="•", bg="#0f131b", fg=TEXT,
            insertbackground=TEXT, relief="flat", font=("Consolas", 10),
        )
        key_entry.pack(fill="x", ipady=7, pady=(0, 2))

        tk.Label(body, text="2) Hədəf dil (səs hansı dilə çevrilsin)", bg=BG, fg=MUTED,
                 font=("Segoe UI", 9)).pack(anchor="w")
        lang_names = list(LANG_NAMES.values())
        lang_codes = list(LANG_NAMES.keys())
        cur = self.cfg.get("target_language", "az")
        lang_var = tk.StringVar(value=LANG_NAMES.get(cur, LANG_NAMES["az"]))
        ttk.Combobox(
            body, textvariable=lang_var, values=lang_names, state="readonly",
            style="Dark.TCombobox", font=("Segoe UI", 9),
        ).pack(fill="x", pady=(4, 12))

        echo_var = tk.BooleanVar(value=bool(self.cfg.get("echo_target", True)))
        tk.Checkbutton(
            body, text="Danışanın öz dilini də eşit (echo)", variable=echo_var,
            bg=BG, fg=TEXT, selectcolor=CARD_2, activebackground=BG,
            activeforeground=TEXT, font=("Segoe UI", 9), bd=0,
        ).pack(anchor="w", pady=(0, 6))

        def open_key_page() -> None:
            import webbrowser
            webbrowser.open("https://aistudio.google.com/apikey")

        link = tk.Button(
            body, text="🔑 API açarı səhifəsini aç", command=open_key_page,
            bg=BG, fg="#8fd9bf", relief="flat", font=("Segoe UI", 9, "underline"),
            cursor="hand2", activebackground=BG, activeforeground="#b8ffe8", bd=0,
        )
        link.pack(anchor="w", pady=(0, 10))

        result = {"saved": False}

        def save() -> None:
            self.cfg["api_key"] = key_var.get().strip()
            self.cfg["target_language"] = lang_codes[lang_names.index(lang_var.get())]
            self.cfg["echo_target"] = bool(echo_var.get())
            try:
                save_config(self.cfg)
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("Yadda saxlanmadı", str(exc), parent=dlg)
                return
            result["saved"] = True
            dlg.destroy()

        row = tk.Frame(body, bg=BG)
        row.pack(fill="x", pady=(4, 0))
        tk.Button(
            row, text="Yadda saxla", command=save, bg=ACCENT, fg="#06110c",
            relief="flat", font=("Segoe UI Semibold", 10), padx=18, pady=8,
            cursor="hand2", activebackground="#3fb489", activeforeground="#06110c",
            bd=0,
        ).pack(side="right")
        tk.Button(
            row, text="Ləğv et", command=dlg.destroy, bg=CARD_2, fg=TEXT,
            relief="flat", font=("Segoe UI", 10), padx=16, pady=8,
            cursor="hand2", activebackground="#2a3040", activeforeground=TEXT, bd=0,
        ).pack(side="right", padx=(0, 8))

        key_entry.focus_set()
        self.wait_window(dlg)
        return result["saved"]

    # ------------------------------------------------------------------- close
    def on_close(self) -> None:
        try:
            self.stop()
        except Exception:
            pass
        self.destroy()


def main() -> int:
    app = App()
    if not (app.cfg.get("api_key") or "").strip():
        app.after(300, lambda: app.open_settings(first_run=True))
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
