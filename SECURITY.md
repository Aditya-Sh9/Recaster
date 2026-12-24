# Security policy

## Supported versions
Only the latest release receives security fixes (currently 1.1.x).

## Reporting a vulnerability
Please do not open a public issue. Use GitHub's **private vulnerability reporting**: open the repository's
**Security** tab, then **Report a vulnerability**. Include the version, steps to reproduce and the impact.
You can expect an acknowledgement within a week.

## Scope notes
Recaster converts 100% offline. Its only network use is an optional check for new versions, off by default, in
`src\updates.py`. It removes web links from documents before
Office or Pandoc open them (old binary .doc and .ppt files cannot be cleaned this way). It writes only to the output folder of the
converted file, `%LOCALAPPDATA%\Recaster`, and (when you opt in) per-user `HKCU` keys for the right-click menu
and autostart. See the Technical Guide in `docs\` for the trust-boundary diagram.
