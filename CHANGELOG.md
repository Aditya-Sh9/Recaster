# Changelog

## 1.0.0
- A PDF with 5 or more pages converted to PNG/JPG is saved in a new folder named after the file (`report`, then `report (1)`, ...) instead of loose files; Show in folder opens it. Shorter PDFs behave as before.
- The done card now stays 0.75 s shorter (3 s, or 4.5 s after an error).
- Named Recaster. New "Frame + Shift" icon; graphite look with green for progress/success and red for cancel/errors; follows the Windows light/dark theme.
- Quick picks (Shift+1..9), size saved (`48.2 MB → 6.1 MB`), time-left estimate, optional "move original to the Recycle Bin" setting (off by default).
- First public release: Shift-hover popup for File Explorer and the Desktop with image, video, audio, document, PDF and data conversions and actions.
- Multi-selection, trim, optional right-click "Convert to" menu, tray menu, settings, welcome window.
- Fully offline, no telemetry. PDF handling via pypdfium2 (replaced PyMuPDF), so the project is MIT licensed.
- Per-user installer (no admin), portable zip, bundled FFmpeg, offline Friendly and Technical guides (PDF).
