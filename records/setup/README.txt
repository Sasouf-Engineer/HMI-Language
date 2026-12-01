Record your language setup files here.
Each file = the gestures to open language menu and select that language.
Filename must exactly match the language name in config.py LANGUAGES dict.

Command:
  python record.py setup <LanguageName>

Examples:
  python record.py setup English
  python record.py setup French
  python record.py setup Arabic
  python record.py setup home_reset   ← IMPORTANT: record this too

home_reset.txt = gestures to return device to home screen.
It runs automatically before every view replay.
