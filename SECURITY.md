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
  engine from a location you control. A plain saved practice path is a
  suggestion for the file picker. Enabling **Start automatically on this
  display** authorizes future capture and execution. The automatic
  tracker stores the chosen path, SHA-256 and display identity together using
  [Windows per-user data protection](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata).
  It checks the file on restore and again before process creation. This
  checks continuity of an initial choice. It cannot verify the publisher or
  defend against malicious code running as the same user. Uncheck the
  option to remove this authorization. **Pause** suspends automatic startup.
  The Windows build checks the bundled engine against
  its expected SHA-256. Selecting another name for the same file, including
  a hard link, keeps the bundled path and digest across engine restarts.
  If a custom path becomes an alias of the packaged file, select it again.
  This check does not authenticate the whole program or prevent a local
  writer from replacing files between verification and process creation.
* The 1.0.0 EXE is **unsigned**. Check a package against independently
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

**Settings → Diagnostics folder** opens the per-user data directory.
`tracking.log` records local timestamps, status events, side to move,
ply count and analysis or visibility flags. It suppresses repeated events
for ten seconds and retains one previous log at about 64 KiB per file.
It omits board images, FENs, engine paths and user input. Review these
files before sharing. The single Windows EXE puts its versioned program
cache under `%LOCALAPPDATA%\OverlayLab\Portable`, separate from the logs.

On a normal close, automatic practice can store one Windows user-protected
record in Qt settings (`practice/lastGame`). It includes the position,
orientation, display and window identity, reference fingerprint, and a
link and digest for the local move log. It confers no permission to launch
an engine or capture a display. Reconnection requires fresh checks and
expires after 12 hours. **New game** clears the candidate while leaving
saved move logs intact.

Windows stores application data in `%LOCALAPPDATA%\OverlayLab\StockfishOverlay`
and per-user Qt settings. The practice tool can remember a path. Studies,
exports, backups and installer logs can identify people or their files.
Protect them separately from the application folder. A sync client may
upload files placed in a synchronized location. Back up important studies
before any upgrade or removal. Text saves use a temporary file and commit
the replacement after writing. Keep the previous copy if a save fails.
Imported files still pass through native and Python parsers. Only open
files from a trusted source.

## Dependency review on 27 December 2026

The [latest check](docs/evidence/osv-exact-2026-12-27.json) used the
[OSV batch endpoint](https://google.github.io/osv.dev/post-v1-querybatch/)
with 16 public PyPI name and version pairs. The original matches were
unchanged. The two additional build tools, Cython 3.3.2 and
shiboken6-generator 6.12.1, returned no IDs. The 12 IDs per affected
pip version represent two aliases per advisory. The check only covers
known matches for the submitted versions.

The [25 December OSV review](docs/evidence/osv-pip-review.json) includes
14 Python package and version pairs. The tested Python 3.11.9 and 3.12.10
environments initially included pip 24.0 and 25.0.1. Each matched the
same six advisories about [tar handling](https://github.com/advisories/GHSA-4xh5-x5gv-qwph),
[archive interpretation](https://github.com/advisories/GHSA-58qw-9mgm-455v),
[path handling](https://github.com/advisories/GHSA-6vgw-5pg2-w6jp),
[untrusted inputs](https://github.com/advisories/GHSA-jp4c-xjxw-mgf9),
[index URLs](https://github.com/advisories/GHSA-qwm4-qh6w-59xr) and
[installed scripts](https://github.com/advisories/GHSA-wf93-45jw-7689).
The package matches do not establish that our inputs triggered any of
these issues. OSV returned no IDs for the other 12 pairs.

Source setup uses the interpreter's bundled pip to install only two
hash-pinned wheels into a new private environment. The pinned
[pip 26.3.1](https://pypi.org/project/pip/26.3.1/) then handles the runtime
inputs including the chess source archive. Prefer a serviced interpreter
and a trusted index or verified local package directory. The initial pip
still processes wheel and index data. Use a trusted local source for
older interpreters and avoid untrusted mirrors. Reuse requires an empty
[pip installation plan](https://pip.pypa.io/en/stable/reference/installation-report/)
for the build and runtime pins. The plan uses pip version matching rules,
which can accept a private build with a local suffix. Neither the plan
nor import checks can certify file integrity in an existing environment.
The standalone runtime omits pip.

### OpenSSL in the embedded Python distribution

The Windows CPython 3.15.3 archive identifies OpenSSL 3.5.10. The
[22 December advisory](https://openssl-library.org/news/secadv/20261222.txt)
covers DTLS message handling (CVE-2026-95690) and certificate validation
with a callback that accepts verification errors (CVE-2026-120664).
We found no use of those features in this offline application. The
[rc.5 comparison](docs/evidence/digest-comparison.json) confirmed both
OpenSSL DLLs were loaded during its offscreen self-test.

The new standalone recipe omits `_ssl.pyd`, `_hashlib.pyd`,
`libssl-3.dll` and `libcrypto-3.dll`. It uses Windows for SHA-256 with
[Python's built-in implementation](https://docs.python.org/3.15/library/hashlib.html)
available for read-only frames. The self-test checks that the Windows
provider comes from the system directory and the four omitted modules
are absent. Always extract to a new folder. Leftover files in an older
folder can still be imported.

The original CPython inventory covers more files than this runtime.
Python sockets remain available for the local event loop. The change
does not sandbox third-party engines or change Python source setup,
the build downloader or an installed system Python. Keep these separate
environments serviced.

### Calibration profiles and image libraries

The [native component review](docs/evidence/native-and-profile-review.json)
records two local Qt build configurations, component source versions
and a damaged profile reproduction. A corrupted LZMA member in a
repacked profile raised a decoder error. The reader now checks every
member before decompression and accepts only stored or Deflate data.
These cover the legacy NumPy format and the
[compressed writer](https://numpy.org/doc/stable/reference/generated/numpy.savez_compressed.html).
Study and automatic practice also require the reference marker written
by explicit calibration. This marker records intent and cannot authenticate
a user-writable file. Older unmarked caches and unsupported formats are
ignored. If necessary, import the original starting image again.
The standalone build also omits Python's native
LZMA, bzip2 and Zstandard extensions. See the
[XZ advisories](https://tukaani.org/xz/) for upstream version context.
The observed error does not establish exposure to an upstream advisory.

The Windows x64 Qt 6.12.1 recipe uses its bundled codecs. On 27 December
we checked the following upstream notices against the build settings.

* The [libpng issue](https://github.com/pnggroup/libpng/security/advisories/GHSA-qvg3-h654-xq3j)
  covers versions through 1.6.58. The source reports 1.6.59.
* The [PCRE2 notice](https://github.com/PCRE2Project/pcre2/security/advisories/GHSA-v3wh-xwxv-7vgr)
  includes 10.49 and describes a 32-bit process condition. Only x64
  processes are supported.
* The Qt JPEG plugin uses libjpeg-turbo 3.2.1. Review the
  [3.2.2 fixes](https://github.com/libjpeg-turbo/libjpeg-turbo/blob/3.2.2/ChangeLog.md)
  before distribution. The reader uses the standard scanline interface
  one row at a time. The application does not request decoder scaling
  and checks both dimensions before decoding. We did not identify the
  unusual upscaling, two-pass quantization or TurboJPEG API paths
  discussed in those fixes.

These are targeted checks. Keep image inputs trusted, track upstream
updates and repeat this review before shipping binaries.

### Qt font advisory and native release checks

The Python advisory scan does not cover all native components.
**The Python setup and the earlier rc.1 Windows build use unpatched
Qt 6.12.1.** This falls within the affected
range of [Qt's font loading advisory CVE-2026-124650](https://www.qt.io/blog/security-advisory-cve-2026-124650-qt).
Study does not import user fonts. The Windows offscreen fallback loads
specific system font files only. These precautions do not fix Qt.

The Windows 1.0.0 recipe builds Qt and the Python bindings from pinned
sources. It checks the [official 6.12 diff](https://download.qt.io/official_releases/qt/6.12/CVE-2026-124650-qtbase-6.12.diff.mirrorlist),
applies its five production changes, verifies a reverse check and compares
each changed source digest before and after compilation. The upstream test
fonts are excluded. The resulting libraries still report 6.12.1. Verify
the build receipt and the complete package hashes against independent
records. A version string cannot distinguish these builds.

Review on 27 December 2026 also covered the other Qt Base entries in the
[official 6.12 directory](https://download.qt.io/official_releases/qt/6.12/).
The affected 6.12 ranges for [XML stream state](https://www.qt.io/blog/security-advisory-cve-2026-131915-qt),
[CBOR conversion](https://www.qt.io/blog/security-advisory-cve-2026-105924)
and [HTTP resource use](https://www.qt.io/blog/security-issue-cve-2026-116337)
end at 6.12.0. The remaining December updates for CVE-2026-134946 and
CVE-2026-105943 target Qt Network or its tests. The standalone recipe
disables that module. This scope assessment does not cover other Qt
installations, arbitrary plugins or all third-party libraries.

The Windows package carries this patch. The source setup still uses the
upstream wheels. Keep input files trusted. The six app-local Microsoft
runtime DLLs and the private Qt libraries require servicing by the
distributor. Review upstream notices, update affected pins and receipts,
rebuild and publish replacement packages and checksums for security updates.
See the [current checkpoint](docs/development-status.md) and
[Windows build procedure](docs/windows.md).
