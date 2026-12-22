# HMI Language Test Framework

Automated HMI language testing over ADB.  
Record once → replay on every language → get a full PASS/FAIL report.

---

## How it works

```
FOR each language:
  1. Replay setup/<Language>.txt   → select language on device
  2. FOR each view in views/:
       a. Home reset                → back to known starting point
       b. Replay view navigation    → reach the screen
       c. After EVERY tap/swipe:
            screenshot → crop content zone → EasyOCR → langdetect → PASS/FAIL
       d. Final end-of-view check
3. Generate HTML report (matrix: rows=views, columns=languages)
```

---

## Install

```bash
pip install -r requirements.txt
```

No separate system installs needed. EasyOCR downloads its models automatically on first run.

---

## File structure

```
hmi_v2/
├── config.py                  ← All settings — edit this first
├── record.py                  ← Record gestures (views + language setups)
├── run_language_tests.py      ← Main test runner
├── lang_checker.py            ← EasyOCR + langdetect engine
├── replayer.py                ← Gesture replay + dynamic screen-stable wait
├── device.py                  ← ADB screenshot + auto content zone detection
├── reporter.py                ← HTML report generator
├── requirements.txt
│
├── records/
│   ├── views/                 ← one .txt per screen to test
│   │   ├── home.txt
│   │   ├── settings.txt
│   │   └── ...
│   └── setup/                 ← one .txt per language + home_reset.txt
│       ├── home_reset.txt     ← REQUIRED: gestures to return to home screen
│       ├── English.txt
│       ├── French.txt
│       └── ...
│
├── reports/                   ← generated HTML reports (auto-created)
└── baselines/                 ← reference screenshots (auto-created)
```

---

## Step-by-step setup

### 1 — Edit config.py

Set the languages you want to test:
```python
LANGUAGES = {
    "English": "en",
    "French":  "fr",
    "Arabic":  "ar",
    "German":  "de",
}
```
The name must exactly match your setup recording filename.

---

### 2 — Record the home reset (do this FIRST)

```bash
python record.py setup home_reset
```
Press the home button (or whatever returns your device to the main screen).  
Press **Ctrl+C**. This runs automatically before every view replay.

---

### 3 — Record your views (once per screen)

```bash
python record.py view home
python record.py view settings
python record.py view media
python record.py view climate
```

Navigate to the target screen, then press **Ctrl+C**.  
No checks needed — OCR checks happen automatically after every gesture.

---

### 4 — Record language setups (once per language)

```bash
python record.py setup English
python record.py setup French
python record.py setup Arabic
python record.py setup German
```

Perform the full sequence to open the language menu and select that language.  
Press **Ctrl+C** once the UI has changed to the new language.

---

### 5 — Run the tests

```bash
# All languages × all views
python run_language_tests.py

# Specific languages only
python run_language_tests.py --lang French Arabic

# Specific views only
python run_language_tests.py --view home settings

# Both combined
python run_language_tests.py --lang French --view home settings media
```

---

### 6 — Open the HTML report

Saved to `reports/lang_test_YYYYMMDD_HHMMSS.html`

- **Summary bar** — total / pass / fail / low-confidence / error
- **Per-language cards** — pass rate bar per language
- **Matrix table** — rows = views, columns = languages
- **Click any cell** → expand per-step results with screenshot, detected language, confidence

---

## How detection works

```
Screenshot after each gesture
        ↓
Auto-crop (remove top status bar + bottom nav buttons)
        ↓
EasyOCR — extract all text from the content zone
        ↓
langdetect — identify language of extracted text
        ↓
Compare top result to expected ISO code
        ↓
PASS            — correct language, confidence ≥ 80%
FAIL            — wrong language detected
LOW_CONFIDENCE  — correct language but confidence < 80%,
                  OR screen had < 25 chars (icons/graphics only)
ERROR           — missing recording file, or OCR/langdetect not installed
```

---

## Understanding results

| Status | Meaning | Action |
|---|---|---|
| ✅ PASS | Correct language, high confidence | Nothing |
| ❌ FAIL | Wrong language on screen | Bug in HMI |
| ⚠️ LOW_CONFIDENCE | Right language, low confidence OR too few words | Check screenshot manually |
| 💥 ERROR | Missing file or setup problem | Fix setup |

**LOW_CONFIDENCE is not a failure.** It means the screen had mostly icons, numbers,
or very short words — not enough text for reliable language detection.
Inspect the screenshot in the report.

---

## config.py reference

| Setting | Default | What it does |
|---|---|---|
| `LANGUAGES` | see file | Language name → ISO 639-1 code |
| `EASYOCR_LANG_MAP` | see file | ISO code → EasyOCR language list |
| `TOP_CROP_RATIO` | 0.08 | Ignore top 8% of screen (status bar) |
| `BOTTOM_CROP_RATIO` | 0.12 | Ignore bottom 12% (nav buttons) |
| `MIN_OCR_CHARS` | 25 | Minimum chars to attempt language detection |
| `MIN_LANG_CONFIDENCE` | 0.80 | Minimum langdetect confidence for PASS |
| `OCR_RETRY_COUNT` | 2 | Retries if screen still loading |
| `DYNAMIC_MAX_WAIT` | 6.0 | Max seconds to wait for screen to stabilize |
| `DYNAMIC_STABLE_THRESHOLD` | 0.005 | Pixel diff fraction to declare screen stable |
| `POST_STABLE_DELAY` | 0.3 | Extra pause after screen stabilizes |
| `HOME_RESET_FILE` | records/setup/home_reset.txt | Path to home reset recording |

---

## Tips

- **GPU acceleration**: in `lang_checker.py` change `gpu=False` to `gpu=True` if you have an Nvidia GPU — OCR will be 3-5x faster.
- **Arabic**: EasyOCR handles Arabic natively, no extra downloads needed.
- **Screens with only icons**: these will always be LOW_CONFIDENCE — expected behaviour.
- **Slow animations**: increase `DYNAMIC_MAX_WAIT` in config if screens take longer to settle.
- **Adding a new language**: add it to `LANGUAGES` and `EASYOCR_LANG_MAP` in config.py, then record `python record.py setup <LanguageName>`.


## ERRORS FIX:
ADB fix:
You need to add ADB.exe PATH under Environnement variable system PATH 
---------
Fixing [WARN] paddleocr not installed on Windows (GUI & CLI)

When the test runner displays:
[WARN] paddleocr not installed — run: pip install paddlepaddle paddleocr

it means the Python interpreter executing the script failed on import paddleocr. On Windows, this happens for one of four reasons:
1. The GUI is launching a different python.exe than the one where you installed paddleocr.
2. Windows is missing the Microsoft Visual C++ Redistributable (ImportError: DLL load failed while importing libpaddle).
3. Python 3.12 is missing setuptools (ModuleNotFoundError: No module named 'setuptools').
4. numpy 2.x or scipy 1.14+ was installed, breaking compatibility with paddleocr / opencv-python (AttributeError: module 'numpy' has no attribute 'long').

step1 to fix:
Open Command Prompt (cmd.exe) and run:
py -0p


step2:Run this single command using the exact <GUI_PYTHON> path found in Step 1:

"<GUI_PYTHON>" -m pip install setuptools paddlepaddle==2.6.2 paddleocr==2.7.3 "numpy==1.26.4" "scipy<1.14" "opencv-python<4.10" "opencv-contrib-python<4.10"


step3:install microsoft visual c++ on the pc if missing fixing the dll problems
