# Contributing

Thanks for helping. Small, focused pull requests are easiest to review.

## Setup
```
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
pythonw src\app.py        # or tools\Run-Recaster.bat
python -m pytest tests
```
Windows 10/11 and Python 3.10 are required (the app uses COM, UI Automation and a named pipe).

## Guidelines
- Keep conversions 100% offline: no telemetry, and no network calls outside `src\updates.py` (a test checks this).
- Never overwrite user files; outputs get a new name next to the original.
- New dependencies need a licence compatible with MIT; add it to `THIRD_PARTY_NOTICES.md` and `licenses\`.
- Add or update tests in `tests\` for engine/prefs/IPC changes.
- Docs live in `docs\src`; regenerate the PDFs with `python tools\build_docs.py`.
- Do not include personal paths, user names or e-mail addresses in code, docs or issues.

By contributing you agree your work is released under the MIT licence of this project.
