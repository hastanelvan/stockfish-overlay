# Windows review builds

## Run an extracted build

Use only a trusted local build. No public 1.0.0 binary has been published by
this work. The review files are unsigned. If Windows blocks a file, keep the
protection enabled and stop. Check the supplier and artifact independently.
An adjacent checksum detects damage. A malicious replacement could also
replace its checksum.

Target a serviced Windows 10 or 11 x64 desktop with the inbox
[ICU library](https://learn.microsoft.com/en-us/windows/win32/intl/international-components-for-unicode--icu-)
required by Qt. Extract the whole portable ZIP into a new, short, local folder. Launch
**Stockfish Overlay.exe** for offline study. It includes Stockfish 19,
a private CPython 3.15.3 runtime, Qt and the application. There is no Python,
Rust, account or network prerequisite for study. See
[the bilingual user guide](../windows/README.txt) for modes and data locations.
The program is portable. Settings and practice histories are per-user data.
Back up studies and personal files before replacing a copy.

The optional `--self-test` command exercises only private temporary data,
a generated image, the included example, three candidate moves and engine
shutdown with offscreen Qt. Wait for its exit code. For a JSON diagnostic
run the interpreter directly in a PowerShell session in the extracted folder.

```powershell
& '.\runtime\python.exe' -I -B -X utf8 -m desktop_start --self-test
if ($LASTEXITCODE) { throw 'Offline package check failed' }
```

This cannot validate the Windows desktop plugin, real DPI changes, screen
readers, visible window placement, capture, Start menu or native installation.

## Maintainer build

Use Windows x64, a trusted, clean checkout or a verified, fully extracted
source companion. Build in new private directories outside OneDrive. The
source companion records its revision and pins. Do not modify the companion
in place, put a virtual environment inside it or extract upstream archive
contents over its files. Build tools are separate from the installed product.

The reference environment uses CPython 3.15.2 x64, standard ABI, headers
and python315.lib, the project's pinned source environment with NumPy 2.5.5
and Qt 6.12.1, Visual Studio 2026 Build Tools x64 toolset 14.52.37025 and
Windows SDK 10.0.26100.0. The build selects the installed Microsoft compiler,
linker and resource compiler in a process-local environment. Check the exact
locations in [tools/msvc.py](../tools/msvc.py). It uses the locked CMake
4.5.2 x64 archive in a private build directory. No global hooks or persistent
PATH changes are required.

The following PowerShell example defaults to a checkout with its own prepared
`.venv`. For an unpacked companion first set `$buildPython` to a matching
external environment's `python.exe`, then run the commands from `project`.

```powershell
$ErrorActionPreference = 'Stop'
if (-not (Get-Variable -Name buildPython -ErrorAction SilentlyContinue)) {
    $buildPython = '.venv\Scripts\python.exe'
}
$python = (Resolve-Path -LiteralPath $buildPython).Path
$work = Join-Path ([IO.Path]::GetTempPath()) ('sfo-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
$cache = Join-Path $work 'cache'
& $python -I -B tools/windows_fetch.py --cache $cache
if ($LASTEXITCODE) { throw 'Verify downloads and pins' }
& $python -I -B tools/windows_vision.py --cache $cache --work "$work\cv"
if ($LASTEXITCODE) { throw 'See cv\configure.log and cv\compile.log' }
& $python -I -B tools/windows_bundle.py --cache $cache --vision "$work\cv" --work "$work\bundle"
if ($LASTEXITCODE) { throw 'See bundle\native and bundle\checks' }
Get-Content -LiteralPath "$work\bundle\artifacts\SHA256SUMS"
```

Only the separate cache preparation command can download build inputs.
It verifies the SHA-256 of each file against
[windows/inputs.json](../windows/inputs.json) and fails on a conflicting
existing file. Review URLs, source changes, scripts, native terms and hashes
before changing the pins. For air-gapped builds supply the complete matching
cache in advance. `upstream` in the source companion holds the application
dependency sources. The pinned wheels, Python embedded ZIP, engine release
and build tool archives must be supplied separately.

### Build boundaries

* The CMake/NMake build compiles OpenCV Core, Imgproc and Python bindings from
  the locked source. IPP, FFmpeg, OpenCL and optional modules are excluded.
  Qt decodes supported images. The build stops on unpinned downloads or
  unexpected native features. It also normalizes host paths, maps long and
  short Windows directory names, and removes upstream's forced debug linker
  option. The pinned generator warns when creating optional type stubs for
  the excluded Feature2D class. No type stubs are packaged. Retain the full
  logs and investigate any new diagnostic or changed binary hash.
* The Windows entry point accepts only the documented modes. It starts
  `runtime/pythonw.exe` without a shell and with a private module search
  path. A [Windows process job](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)
  contains the interpreter and its children. Study uses the same Stockfish
  process for the evaluation bar, candidates and principal variations.
* The builder stages six hash-locked VC145.CRT files from the installed
  Visual Studio redistributable directory. The [app-local deployment](https://learn.microsoft.com/en-us/cpp/windows/choosing-a-deployment-method)
  avoids a machine-wide prerequisite and makes the distributor responsible
  for servicing these DLLs. Recheck the [supported toolset versions](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist)
  before each release. The build uses MSVC DUMPBIN to check ordinary and
  delayed imports against packaged files and an explicit Windows list.
  The embedded diagnostic checks actual load locations for all six DLLs.
  These checks cannot establish coverage of every dynamic import at runtime.
* The builder checks the staged files before and after two successful
  offscreen entries and one rejected argument. It exports the official
  network, verifies its own digest, then writes and rereads portable and
  source ZIPs with fixed timestamps, relative paths, sorted SHA-256 lists
  and exclusive destinations. It never installs the application.
* Keep `bundle/review.json`, `bundle/checks`, `cv` logs, both ZIPs and
  `artifacts/SHA256SUMS`. Compare two separate clean builds using the same
  source revision and toolchain. A reproducibility result applies only to
  the tested inputs, outputs and environment.

### Matching engine source

The source companion includes Stockfish release sources and scripts with
`nn-1a298aa575a0.nnue` in `stockfish/src`. See the bundled Stockfish
README, COPYING terms, AUTHORS, Makefile and upstream
[compilation instructions](https://github.com/official-stockfish/Stockfish/wiki/Compiling-Stockfish).
ZIP extraction can lose Unix executable bits. Restore them for trusted
build scripts when needed. Keep the matching network in place before
building. The app ships the unmodified upstream Windows executable and
does not claim to reproduce that binary with a different compiler.

### Release gates

Review [third-party software](../THIRD_PARTY_NOTICES.md) and preserve the
corresponding source access. Validate user installation, upgrade, repair,
interruption recovery and removal on disposable Windows systems, including
Unicode paths and spaces. Keep settings and user sessions outside the
program tree. Verify signatures when available. No release approval follows
from the offscreen diagnostic or archive checks alone.
