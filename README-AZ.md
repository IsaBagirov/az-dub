# Canlı Azərbaycan Dublu (AZ-Dub)

Kompüterdə açılan istənilən xarici dilli videonun səsini **real vaxtda seçdiyiniz dilə
(canlı dublaj)** çevirir. Defolt hədəf dil: **Azərbaycan**.

- Tərcümə + səsləndirmə: **Google Gemini Live Translate** (`gemini-4-live-translate`)
- Giriş: bütün sistem səsi (brauzer, VLC, Zoom, oyunlar…)
- Çıxış: dub səsi qulaqlıq/dinamikdə
- Gecikmə: təxminən **0,3–1,5 saniyə**
- Altyazı: proqramda orijinal və tərcümə mətni görünür

> **Vacib:** işləməsi üçün öz **Gemini API açarınız** lazımdır (pulsuz almaq olar). Açar
> proqramın Parametrlər pəncərəsində **ən yuxarıda** daxil edilir və yalnız sizin kompüterinizdə
> (`config.json`) saxlanılır — repo-ya yüklənmir.

---

## Tez qurulum (ilk yükləyənlər üçün)

1. **VB-Cable** quraşdırın (virtual audio kabel): https://vb-audio.com/Cable/
2. Python 3.10+ quraşdırın.
3. Repo-nu yükləyin və qovluğa keçin:
   ```bat
   git clone <REPO_URL>
   cd az-dub
   ```
4. Virtual mühit və asılılıqlar:
   ```bat
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
5. Konfiq nümunəsini kopyalayın:
   ```bat
   copy config.example.json config.json
   ```
6. Proqramı açın:
   ```bat
   .venv\Scripts\python app.py
   ```
   (və ya `Dublu_baslat.bat`)

### Gemini API açarını almaq (pulsuz)
1. https://aistudio.google.com/apikey səhifəsinə daxil olun (Google hesabı ilə).
2. **Create API key** düyməsinə basın, açarı kopyalayın.
3. Proqramda **⚙ Parametrlər** açın → yuxarıdakı **“Gemini API açarı”** qutusuna yapışdırın → **Yadda saxla**.

> Açarı heç kimlə paylaşmayın. `config.json` artıq `.gitignore`-dadır, GitHub-a getməyəcək.

---

## Necə işləyir

```
Video/proqram ──▶ Windows default çıxış: "CABLE Input"
                        │
                        ▼
             "CABLE Output" (virtual mikrofon)
                        │
                        ▼
              Gemini Live Translate (seçilmiş dil)
                        │
                        ▼
          Dub səsi ──▶ dinamik / qulaqlıq
```

"Dublu başlat" düyməsi Windows-un default səs çıxışını avtomatik **CABLE Input**-a keçirir,
dublu isə əvvəl istifadə etdiyiniz dinamik/qulaqlığa verir. **"Dayandır"** basanda hər şey
geri qayıdır.

---

## İstifadə

1. `Dublu_baslat.bat` (və ya `python app.py`) ilə proqramı açın.
2. İlk açılışda **⚙ Parametrlər**-də API açarını yapışdırın və **Hədəf dil** seçin.
3. **Dublu başlat** basın — status **CANLI** olana qədər gözləyin (~1–2 san).
4. İstənilən videonu oynadın. Səs seçdiyiniz dildə gələcək.
5. Bitəndə **Dayandır** basın.

Səs "itərsə": **`Sesi_qaytar.bat`** işlədin.

---

## Dəstəklənən dillər (seçim)

Parametrlərdə hədəf dil kimi seçmək olar: **Azərbaycan**, Türk, İngilis, Rus, Alman, Fransız,
İspan, İtalyan, Portuqal, Niderland, Polyak, Ukrayna, Yunan, İsveç, Norveç, Danimarka, Fin,
Çex, Rumın, Macar, Bolqar, Serb, Xorvat, Slovak, Ərəb, Fars, İvrit, Hind, Urdu, Benqal,
İndoneziya, Malay, Tay, Vyetnam, Yapon, Koreya, Çin (Mandarin) və s. (Gemini Live Translate
dəstəklədiyi dillər).

---

## Parametrlər (⚙)

- **Gemini API açarı** — ən yuxarıda, ön plandadır (məcburi).
- **Hədəf dil** — dub hansı dilə çevrilsin.
- **Echo** — danışan artıq hədəf dildə danışırsa, onu təkrar səsləndir.

---

## Problemlər və həll

| Əlamət | Səbəb / həll |
|---|---|
| "API açarı etibarsızdır" | ⚙ bölməsində açarı yoxlayın; aistudio.google.com/apikey-dən yenisini alın. |
| Status **Xəta** / kvota | API kvotası/limit bitib və ya internet yoxdur. Bir az sonra yenidən cəhd edin. |
| Səs heç yerdən gəlmir | Windows default cihazı **CABLE Input** olmalıdır. `Sesi_qaytar.bat` → yenidən **Dublu başlat**. |
| Orijinal səs eşidilir | Hansısa proqram öz çıxışını əl ilə dinamikə təyin edib. Həmin proqramda çıxışı "Default" edin. |
| Dub gecikir | İnternet ləngliyi/model yüklənməsi. 10–15 saniyə gözləyin. |

---

## Fayllar

| Fayl | Nə üçün |
|---|---|
| `app.py` | Proqram interfeysi (dil seçimi + API açar qutusu) |
| `engine.py` | Səs axını: tutma → Gemini → çıxış |
| `gemini_live.py` | Gemini Live Translate WebSocket |
| `audio_io.py` | WASAPI giriş/çıxış, resampling |
| `route_audio.ps1` | Windows default cihazını dəyişir |
| `config.example.json` | Konfiq nümunəsi (açar boş) — bunu kopyalayıb `config.json` edin |
| `config.json` | Sizin lokal konfiqiniz (API açar) — **git-ə getmir** |
| `Dublu_baslat.bat` | Proqramı açır |
| `Sesi_qaytar.bat` | Səsi normal vəziyyətə qaytarır |

---

## Qeyd (məxfilik)

- API açarınız yalnız sizin cihazınızda `config.json`-da qalır; onu paylaşmayın.
- Repo paylaşılarkən `.gitignore` sayəsində `config.json`, `.venv/` və keş faylları yüklənmir.
