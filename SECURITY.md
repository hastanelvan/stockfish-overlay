# Security and privacy

## Report a concern

Check the repository's **Security** tab for **Report a vulnerability**.
GitHub [private reporting](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately)
was disabled when checked on 25 December 2026. If the button is absent,
open a public issue asking only for a private security contact. Wait for a
maintainer to provide a private channel before sharing technical details.

Include the revision or archive hash, affected Windows and Python versions,
what you expected, what happened and the smallest safe offline reproduction.
Use generated positions and disposable data. Remove usernames, credentials,
paths, game records and screen contents from reports and logs. Keep real
screenshots, suspicious executables and affected personal files private.
Older betas and local candidates have no guaranteed support period.

## What runs on the computer

* A source install uses Python, pip and the packages in the pinned requirement
  files. Use a trusted checkout, interpreter, local environment and working
  directory. Source setup and a Windows build may need network access.
  The study program performs no automatic update checks and sends no telemetry.
* Selecting a UCI engine runs a local executable with your permissions. It
  receives the position and can receive the move history. A third-party
  executable can access other files or the network. Select only a verified
  engine from a location you control. A saved practice path is a suggestion
  for the file picker. The private build checks the bundled engine against
  its expected SHA-256. This check does not authenticate the whole program.
* Review builds are **unsigned**. Check a package against independently
  trusted hashes before extracting it into a new local folder. Stop on a
  warning, a mismatch or a missing component. Keep Smart App Control,
  Defender and other system protections enabled.
* Use an ordinary account. Avoid shared writable, network or synchronized
  application directories. Source setup rejects several forms of path
  aliasing and supports rollback. A writable environment can contain code.
  These checks cannot defend against a process concurrently replacing files
  under the same account.

## Personal data

Study works with a local board and files you open. The optional practice
tools process a selected region or display in memory. A display can include
other windows and notifications. Keep unrelated content off the source.
The program does not save desktop captures. Custom calibration stores
derived piece features. Tracking writes local game histories.

Windows stores application data in `%LOCALAPPDATA%\OverlayLab\StockfishOverlay`
and per-user Qt settings. The practice tool can remember a path. Studies,
exports, backups and installer logs can identify people or their files.
Protect them separately from the application folder. A sync client may
upload files placed in a synchronized location. Back up important studies
before any upgrade or removal. Text saves use a temporary file and commit
the replacement after writing. Keep the previous copy if a save fails.
Imported files still pass through native and Python parsers. Only open
files from a trusted source.

## Open security findings for this candidate

On 25 December 2026 an OSV batch query for 12 Python package and version
pairs returned no advisory IDs. That check does not cover all native
components. The application uses Qt 6.12.1, which falls within the affected
range of [Qt's font loading advisory CVE-2026-124650](https://www.qt.io/blog/security-advisory-cve-2026-124650-qt).
Study does not import user fonts. The Windows offscreen fallback loads
specific system font files only. This limits exposure. **Qt itself is
unpatched in this build.** The [6.12 release directory](https://download.qt.io/official_releases/qt/6.12/)
listed a patch and no 6.12.2 release at review time.

Keep public distribution on hold. Prefer a matching vendor-fixed runtime
and bindings. Verify sources, licenses and hashes again, rebuild the
packages and repeat affected tests. Record any residual risk for an explicit
release decision. See the [current checkpoint](docs/development-status.md)
and [Windows build procedure](docs/windows.md) for other gates.
