# Windows builds

## Run the Windows application

Use the [1.0.0 release files](https://github.com/hastanelvan/stockfish-overlay/releases/tag/v1.0.0)
and check their hashes against `SHA256SUMS`. These files are unsigned.
If Windows blocks a file, keep the
protection enabled and stop. Check the supplier and artifact independently.
An adjacent checksum detects damage. A malicious replacement could also
replace its checksum.

Target a serviced Windows 10 or 11 x64 desktop with the inbox
[ICU library](https://learn.microsoft.com/en-us/windows/win32/intl/international-components-for-unicode--icu-)
required by Qt.

**Single-file EXE.** Double-click `Stockfish-Overlay-1.0.0-windows-x64.exe`
to launch automatic tracking. It carries the portable files as Windows
resources and prepares its own cache under
`%LOCALAPPDATA%\OverlayLab\Portable\<inventory prefix>` on a fixed drive.
Each launch compares the cache with the embedded bytes and refuses
unexpected entries or reparse points. If the cache was changed, close the
application and move just that cache directory aside before relaunching
the verified EXE. The separate settings and game history are unaffected.
Use `--study` or `--manual` for the other modes. Use the matching ZIP to
replace compatible libraries as described in the notices.

**Portable ZIP.** Extract the whole ZIP into a new, short, local folder. Launch
**Stockfish Overlay.exe** for offline study. It includes Stockfish 19,
a private CPython 3.15.3 runtime, Qt and the application. There is no Python,
Rust, account or network prerequisite for study. See
[the bilingual user guide](../windows/README.txt) for modes and data locations.
The program is portable. Settings and practice histories are per-user data.
Back up studies and personal files before replacing a copy.

The optional `--self-test` command exercises only private temporary data,
generated board images, the included example, three candidate moves,
automatic opening recognition, both turns, move history and engine shutdown
with offscreen Qt. Wait for its exit code. For a JSON diagnostic
run the interpreter directly in a PowerShell session in the extracted folder.

```powershell
& '.\runtime\python.exe' -I -B -X utf8 -m desktop_start --self-test
if ($LASTEXITCODE) { throw 'Offline package check failed' }
```

This cannot validate the Windows desktop plugin, real DPI changes, screen
readers, visible window placement, capture, Start menu or native installation.

### Check a portable or installed copy

Before first launch or after repair, close the application. Choose a private
local directory on a fixed or removable drive with no other writers.
Avoid mapped drives, substituted drives, aliases and synced folders.

Obtain the SHA-256 of the **inventory** from the top-level `inventory`
field in an independently verified `review.json` or `installer.json`. The
consolidated report uses `build.inventory`. The ZIP hash covers a different
file. This check reads all files, including hidden ones, refuses reparse
points and verifies the full set of regular file names against the
pinned list. Run it before the unrelated-file test below. The check
must fail while a test sentinel is present. Investigate a mismatch before
launching. Preserve any unexpected file for review.

The following PowerShell function works without Python. It cannot
authenticate a publisher, scan alternate data streams, protect a
directory against concurrent modification, detect empty extra folders
or qualify an installation. It checks the original build. A deliberate
library replacement needs its own trusted inventory.

```powershell
function Test-StockfishOverlayPayload {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][string] $Folder,
        [Parameter(Mandatory)][ValidatePattern('^[a-fA-F0-9]{64}$')][string] $ExpectedInventory
    )
    $ErrorActionPreference = 'Stop'
    if ($Folder -notmatch '^[A-Za-z]:[\\/]') { throw 'Use an absolute local path.' }
    $base = [IO.DirectoryInfo]::new([IO.Path]::GetFullPath($Folder))
    $kind = [IO.DriveInfo]::new($base.Root.FullName).DriveType
    if ($kind -notin @([IO.DriveType]::Fixed, [IO.DriveType]::Removable)) {
        throw 'Use a fixed or removable local drive.'
    }
    $link = [IO.FileAttributes]::ReparsePoint
    for ($part = $base; $null -ne $part; $part = $part.Parent) {
        if (!$part.Exists -or ($part.Attributes -band $link)) { throw 'Indirect or missing directory.' }
    }
    $list = [IO.FileInfo]::new([IO.Path]::Combine($base.FullName, 'SHA256SUMS'))
    if (!$list.Exists -or ($list.Attributes -band $link) -or $list.Length -gt 1MB) {
        throw 'Invalid inventory file.'
    }
    $raw = [IO.File]::ReadAllBytes($list.FullName)
    $sha = [Security.Cryptography.SHA256]::Create()
    try { $id = [BitConverter]::ToString($sha.ComputeHash($raw)).Replace('-', '') }
    finally { $sha.Dispose() }
    if ($id -ne $ExpectedInventory) { throw 'Untrusted inventory.' }
    $pending = [Collections.Generic.Dictionary[string,string]]::new([StringComparer]::Ordinal)
    $pending.Add('SHA256SUMS', $id)
    $utf8 = [Text.UTF8Encoding]::new($false, $true)
    foreach ($line in $utf8.GetString($raw).TrimEnd([char]10).Split([char]10)) {
        $record = [regex]::Match($line, '^([a-f0-9]{64})  (.+)$')
        if (!$record.Success) { throw 'Malformed inventory.' }
        $pending.Add($record.Groups[2].Value, $record.Groups[1].Value)
    }
    $count = $pending.Count
    $prefix = $base.FullName.TrimEnd([char]92).Length + 1
    $todo = [Collections.Generic.Queue[IO.DirectoryInfo]]::new()
    $todo.Enqueue($base)
    while ($todo.Count) {
        foreach ($item in $todo.Dequeue().GetFileSystemInfos()) {
            if ($item.Attributes -band $link) { throw 'Reparse point in package.' }
            if ($item -is [IO.DirectoryInfo]) { $todo.Enqueue($item); continue }
            $name = $item.FullName.Substring($prefix).Replace('\', '/')
            if (!$pending.ContainsKey($name)) { throw 'Unexpected file.' }
            $hash = Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256
            if ($hash.Hash -ne $pending[$name]) { throw 'Damaged file.' }
            $null = $pending.Remove($name)
        }
    }
    if ($pending.Count) { throw 'Missing files.' }
    [pscustomobject]@{ Files = $count; Inventory = $id.ToLowerInvariant() }
}
```

As a historical example, to inspect an extracted **rc.3** built from `86493cf`,
first compare the pin below with your trusted copy of the build record.
For another build use its own pin. Change the folder to the one containing
`Stockfish Overlay.exe` and `SHA256SUMS`.

```powershell
$pin = '809f5a5df9d11c0b4ebde8191e3a78b5e981c60ccf6bdd9d6b35077887688d7c'
Test-StockfishOverlayPayload -Folder 'C:\Review\Overlay' -ExpectedInventory $pin
```

The expected count for this exact build is 304 files including the
inventory. The folder must be local, without junctions in its path.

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
4.5.2 x64 archive in a private build directory. Install Git for Windows in
its default Program Files location for the Qt patch check. Verify the
standard Python installation has a short, accessible path, development
headers and import library. No global hooks or persistent PATH changes
are required.

Set `$nativeRoot` to the full path of an **existing, trusted, writable
local directory** outside your checkout and synchronized folders.
The Qt and NumPy build helpers require a short ASCII path. The two new
build destinations below must be at most 64 characters each, including
the generated suffix. Use only ASCII letters, digits, underscores and
hyphens in directory names. Do not enable short names, weaken directory
permissions or change the system TEMP variable. The restriction applies
to these compiler directories. The finished application supports spaces
and Unicode in its path.

The following PowerShell example defaults to a checkout with its own prepared
`.venv`. For an unpacked companion first set `$buildPython` to a matching
external environment's `python.exe`, then run the commands from `project`.

```powershell
$ErrorActionPreference = 'Stop'
if (-not (Get-Variable -Name buildPython -ErrorAction SilentlyContinue)) {
    $buildPython = '.venv\Scripts\python.exe'
}
$python = (Resolve-Path -LiteralPath $buildPython).Path
if (-not (Get-Variable -Name nativeRoot -ErrorAction SilentlyContinue)) {
    throw 'Choose a private local native build parent first'
}
$id = [guid]::NewGuid().ToString('N').Substring(0, 12)
$qtWork = Join-Path $nativeRoot "qt-$id"
$npWork = Join-Path $nativeRoot "np-$id"
$work = Join-Path ([IO.Path]::GetTempPath()) ('sfo-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
$cache = Join-Path $work 'cache'
& $python -I -B tools/windows_fetch.py --cache $cache
if ($LASTEXITCODE) { throw 'Verify downloads and pins' }
& $python -I -B tools/windows_vision.py --cache $cache --work "$work\cv"
if ($LASTEXITCODE) { throw 'See cv\configure.log and cv\compile.log' }
& $python -I -B -X utf8 tools/windows_qt.py --cache $cache --work $qtWork
if ($LASTEXITCODE) { throw "See $qtWork\logs" }
& $python -I -B -X utf8 tools/windows_numpy.py --cache $cache --work $npWork
if ($LASTEXITCODE) { throw "See $npWork\logs" }
& $python -I -B -X utf8 tools/windows_bundle.py --cache $cache --vision "$work\cv" --qt $qtWork --numpy $npWork --work "$work\bundle"
if ($LASTEXITCODE) { throw 'See bundle\native and bundle\checks' }
Get-Content -LiteralPath "$work\bundle\artifacts\SHA256SUMS"
& $python -I -B -X utf8 tools/windows_standalone.py --payload "$work\bundle\portable" --work "$work\single"
if ($LASTEXITCODE) { throw 'See single\native' }
Get-Content -LiteralPath "$work\single\artifacts\SHA256SUMS"
```

Only the separate cache preparation command can download build inputs.
It verifies the SHA-256 of each file against
[windows/inputs.json](../windows/inputs.json) and fails on a conflicting
existing file. Review URLs, source changes, scripts, native terms and hashes
before changing the pins. For air-gapped builds supply the complete matching
cache in advance. `upstream` in the source companion holds the application
dependency sources. Supply the Python embedded ZIP, engine release,
Shiboken generator and CMake kit separately. The reference wheels are
optional and never supply a DLL, binding or Python module to this package.

### Build boundaries

* The Qt and NumPy recipes use private, low-priority Windows process jobs
  with two compiler workers per job. They build Ninja from the locked
  source, isolate configuration and refuse an existing output directory.
  Keep their logs and `qt.json` and `numpy.json` receipts. Never edit an
  old receipt to approve a different binary.
* The Qt build applies the [font fix](../SECURITY.md#qt-font-advisory-and-native-release-checks)
  to Qt Base and builds shared GUI, widget, SVG and image libraries plus
  the selected PySide and Shiboken modules. It excludes Qt Network.
  NumPy uses the internal BLAS and LAPACK implementation, Cython and the
  sdist's Meson. All compiler inputs and source edits are recorded in
  the build scripts and [dependency notices](../THIRD_PARTY_NOTICES.md).
* Prior to running diagnostics, verify the native receipts, every selected
  module, the launcher and the runtime inventory against the reviewed
  hashes. Staging also binds the engine, config files and bundled credits.
  Compare every application file to the reviewed project before starting
  the interpreter. Both source and MSI checks require the exact project
  file set, revision, normalized bytes and the reviewed set of 20 upstream
  files with their roles. A file listed under a different role fails
  verification even if the archive still contains all its other files.
  A changed compiler or source pin may produce a different digest. Before
  updating any reviewed digest, compare independent builds and inspect
  the file lists, imports, permissions, notices and compiler diagnostics.
  The launcher embeds the release version. When it changes, rebuild the
  launcher twice from reviewed inputs in separate folders. Check the PE
  version resources and reproducible build metadata. Verify that the code
  and all other runtime files are unchanged for a version-only update.
  Recompute the fingerprint using the previously verified inventory with
  only the launcher hash replaced. Require a match with the staged tree
  before updating `RUNTIME_VERSION` and `RUNTIME_SHA256` together in
  [windows_runtime.py](../tools/windows_runtime.py). Investigate any other
  change independently. Keep the first failing build log.
  These maintainer checks do not constrain user modifications to the
  extracted portable libraries.
* For the change after rc.5, verify the [seven exclusions](evidence/native-and-profile-review.json)
  in both builds. Derive the new fingerprint from the previous
  inventory, excluding only those seven runtime entries and updating the
  launcher. The additional `app/content_digest.py` belongs to the project
  source check. Check the installed DLL imports, Windows provider and
  diagnostic receipt before packaging. Extract each ZIP into an empty
  folder. Reusing an existing directory can retain obsolete code.
* The CMake/NMake build compiles OpenCV Core, Imgproc and Python bindings from
  the locked source. It verifies the installed NumPy include tree against
  the 29 files under `numpy/_core/include` in the pinned Windows x64 wheel
  before and after configuration and at receipt creation. The receipt
  records this SHA-256 in `numpy_headers`. These build headers are separate
  from the NumPy runtime built from source.
  IPP, FFmpeg, OpenCL and optional modules are excluded.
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

## Per-user installer

The installer recipe is for separate maintainer testing. The 1.0.0
downloads use the standalone EXE and portable ZIP.

The MSI is an **unsigned local review artifact**. Use a disposable Windows
x64 system for installation tests. The install UI is English. Study supports
English and Turkish. The installer targets Windows 10 build 19041 or newer
with system ICU. It places the files in `%LOCALAPPDATA%\Stockfish Overlay`,
creates a per-user Start menu shortcut and uses private HKCU component
markers. It has no custom actions, downloads, application launch, service,
file association or PATH changes. Do not put a portable copy or personal
files in that location. Settings and saved studies belong outside it.

Close the app before maintenance. **Repair** in the full setup UI asks to
restore every packaged file, including locally replaced libraries of the
same version. Back up changes first. **Remove** asks for confirmation.
Uninstall targets only the listed files, shortcut, registry entries and
empty application folders. Setup requests no forced app closure or reboot.
If a file is in use, close the listed app and retry or exit. Ignoring the
warning may require a restart. Keep the original verified MSI for repair.
Use the ZIP for portable use. Administrative images, machine-wide
deployment and installation on demand are outside the supported scope.

### Build and inspect the database

Finish the portable build first. Use the **same clean revision** and a
separate Windows x64 standard CPython 3.11 build interpreter. The reference
test used 3.11.9. [msilib](https://docs.python.org/3.11/library/msilib.html)
is a deprecated build-only component removed in 3.13. The application runtime
does not need it. If short names are disabled, select a short ASCII build
path for the legacy cabinet writer. Do not change system policy. Point
`$msiPython` at the full path to that interpreter.

```powershell
& $msiPython -I -S -B -X utf8 tools/windows_msi.py --bundle "$work\bundle" --work "$work\msi"
if ($LASTEXITCODE) { throw 'See cabinet and installer build output' }
& $msiPython -I -S -B -X utf8 tools/windows_msi_audit.py --bundle "$work\bundle" --installer "$work\msi" --work "$work\audit"
if ($LASTEXITCODE) { throw 'Installer audit failed' }
Get-Content -LiteralPath "$work\msi\installer.json"
Get-Content -LiteralPath "$work\audit\verified.json"
```

These commands never run the installer. Both verify the two ZIPs, matching
source files, build recipes, input lock and engine network. Cabinet inputs
have fixed timestamps. The builder zeroes only the root modification time
in its new unsigned [compound file](https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-cfb/a94d7445-c4be-49cd-b6b9-2f4abc663817).
The reader checks action sequences, [standard dialogs](https://learn.microsoft.com/en-us/windows/win32/msi/ice20),
destinations, [per-user key paths](https://learn.microsoft.com/en-us/windows/win32/msi/ice38),
repair, file versions, Windows file metadata, icon and removal scope. It
extracts the internal cabinet into a new scratch folder, checks each file
in sequence against its portable SHA-256 and repeats the MSI digest check.
Retain `installer.json`, `tables.json`, `verified.json` and the raw logs.

Run the Windows SDK [consistency checks](https://learn.microsoft.com/en-us/windows/win32/msi/msival2-exe)
on a disposable copy using a trusted installed validator and its matching
`darice.cub`. Review all messages. An exit code alone is insufficient.
The reference host used [IValidate](https://learn.microsoft.com/en-us/windows/win32/msi/using-evalcom2)
with the SDK's DLL in a private activation context. No global COM
registration was made. The [ICE91 warnings](https://learn.microsoft.com/en-us/windows/win32/msi/ice91)
reflect per-user locations. The [ICE84 warnings](https://learn.microsoft.com/en-us/windows/win32/msi/ice84)
reflect explicit per-user guards in the advertising sequence. Keep these
warnings visible and review deployment scope again if that policy changes.

### Disposable Windows acceptance

The final version maps to Windows Installer version `1.0.0`. Historical
candidate labels such as `1.0.0-rc.8` map to lower versions such as
`0.99.8`. Product identity includes the payload
inventory. Two builds of the same version are unsuitable as upgrade peers.
For an upgrade rehearsal, use two independently verified packages with
increasing internal versions and the same upgrade code. Check a successful
upgrade, refusal of a downgrade and preservation of the prior install during
an interrupted upgrade. The [removal step](https://learn.microsoft.com/en-us/windows/win32/msi/removeexistingproducts-action)
runs within the transaction. A fresh install or upgrade requires
[rollback](https://learn.microsoft.com/en-us/windows/win32/msi/rollbackdisabled).

1. Snapshot a clean guest with no developer tools or previously installed
   product. Test a standard user, offline, including Unicode and spaces.
2. Verify artifact hashes from an independent trusted record. Check install,
   Start menu, Settings, launch, example analysis, save and reopen. Repeat
   with an unrelated file in the application folder and studies elsewhere.
3. Test cancel, insufficient disk space, files in use, missing files and
   damaged files with unchanged versions. Verify all packaged hashes after
   [full repair](https://learn.microsoft.com/en-us/windows/win32/msi/reinstallmode).
4. Test upgrade and rollback before removal. Confirm cleanup, personal data
   and unrelated files, then reinstall. Save guest configuration, snapshots,
   logs, exit codes and any reboot request. Treat the tests as pending until
   observed on the guest. Keep any logs with paths and user names private.
5. Upgrade from the independently verified rc.5 MSI. Check removal of
   the seven obsolete native modules and their per-user registry markers.
   Confirm repair does not restore them. In a separate rollback test
   verify the original seven files and markers return along with the
   original inventory. Preserve an unrelated file in both trials.

### Matching engine source

The source companion includes Stockfish release sources and scripts with
`nn-1a298aa575a0.nnue` in `stockfish/src`. See the bundled Stockfish
README, COPYING terms, AUTHORS, Makefile and upstream
[compilation instructions](https://github.com/official-stockfish/Stockfish/wiki/Compiling-Stockfish).
ZIP extraction can lose Unix executable bits. Restore them for trusted
build scripts when needed. Keep the matching network in place before
building. The app ships the unmodified upstream Windows executable and
does not claim to reproduce that binary with a different compiler.

### Optional Qt verification

This historical comparison applies to the reference wheels. The locally
compiled libraries do not have the wheel publisher's signatures.

The [Qt comparison record](evidence/qt-sdk.json) identifies three official
Windows SDK reference archives. This check does not use a Qt installer.
Use a separate trusted Windows SDK 10.0.26100.0 and the inbox `tar.exe`
with 7z support. Keep network access available for Windows certificate
verification. Download the three `kit_url` files into a separate directory
with their original names. The tool checks the public SHA-256 pins before
reading each archive. Use a short path and a fresh private output directory.

```powershell
& $python -I -B -X utf8 tools/windows_fetch.py --cache $cache --references
if ($LASTEXITCODE) { throw 'Verify optional reference inputs' }
& $python -I -B -X utf8 tools/qt_inventory.py --cache $cache --sdk "$work\reference" --work "$work\qt-check"
if ($LASTEXITCODE) { throw 'See signing logs and source comparison' }
Get-Content -LiteralPath "$work\qt-check\observed.json"
```

[SignTool](https://learn.microsoft.com/en-us/windows/win32/seccrypto/signtool)
verified the Qt publisher on all 20 selected wheel binaries and all 13 matching
native SDK files. The SDK and wheel whole-file SHA-256 hashes differ in each
pair. The [Authenticode hashes](https://learn.microsoft.com/en-us/windows/win32/secbp/understanding-pe-signatures)
match in all 13 pairs. Preserve the whole-file pins. The publisher check
covers only the signed content, which excludes fields such as the certificate
table. Seven Python binding files have no separate SDK counterpart here.
This does not sign the launcher, the installer or the release.

Qt supplies [software inventories](https://doc.qt.io/qt-6/sbom.html)
with kit configuration and source checksums. Check those against the tagged
source archives and PySide references. The following counts describe SDK
source records. SHA-1 is the vendor's per-file comparison field. The enclosing
archives use separate SHA-256 pins. A line ending match requires exactly
replacing LF with CRLF in the reference copy for comparison.

| Qt 6.12.1 module | Byte match | Line endings | Missing Git metadata | Changed tag file |
| --- | ---: | ---: | ---: | ---: |
| Base | 6,981 | 16,271 | 38 | 1 |
| SVG | 78 | 556 | 9 | 1 |
| Image Formats | 102 | 404 | 0 | 0 |

For Base and SVG, the source release's `.tag` equals the revision in the
binary inventory. Only `.gitignore` and `.gitattributes` were missing.
Qt Image Formats has a release version in the inventory and all 506 source
files matched. Additional files outside the source inventories comprised
219 license and notice files, 171 empty files, one release timestamp and
four CMake self-test files. Review the exact differences and any changes
on each upgrade. This compares the published materials and cannot establish
how a compiler was invoked or prove the absence of unpublished patches.

### Release gates

Review [third-party software](../THIRD_PARTY_NOTICES.md) and preserve the
corresponding source access. Validate user installation, upgrade, repair,
interruption recovery and removal on disposable Windows systems, including
Unicode paths and spaces. Keep settings and user sessions outside the
program tree. Verify signatures when available. No release approval follows
from the offscreen diagnostic or archive checks alone.
