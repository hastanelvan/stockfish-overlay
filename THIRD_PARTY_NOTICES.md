# Third-party software and artwork

## Windows 1.0.0 distribution

This application includes **python-chess under GPLv3**, **Stockfish 19
under GPLv3** as a separate process, and **Qt and Qt for Python under
LGPLv3**. These components come without warranty to the extent permitted
by law. Read the respective license texts for your rights. Separate
[Microsoft runtime terms](#microsoft-runtime-components) apply only to
Microsoft components.

The [release files](https://github.com/hastanelvan/stockfish-overlay/releases/tag/v1.0.0)
include [corresponding source](https://github.com/hastanelvan/stockfish-overlay/releases/download/v1.0.0/Stockfish-Overlay-1.0.0-sources.zip)
and the [portable ZIP](https://github.com/hastanelvan/stockfish-overlay/releases/download/v1.0.0/Stockfish-Overlay-1.0.0-windows-x64-portable.zip).
The separate source archive includes the exact project revision, build
scripts, selected upstream source archives, patches and engine network.
Use `project/docs/windows.md` to build or install a modified version.
The automatic GitHub source archives cover the repository alone.

The single EXE contains the portable files and notices. It verifies the
extracted files under `%LOCALAPPDATA%\OverlayLab\Portable\<inventory prefix>`
at launch. The root of that folder and the ZIP both contain `LICENSE`,
`THIRD_PARTY_NOTICES.md`, `licenses`, `engine` and `REVISION`. Use the ZIP
for replacement of compatible libraries as described below.

## Project and chess rules

The original Stockfish Overlay code is © 2026 Utku Yiğit Güneş and contributors.
Retain the [MIT license](LICENSE), contributor history and notices, including
the contributions of omuratlihan and hastanelvan. No contributor license has
been changed.

The app imports [python-chess](https://github.com/niklasf/python-chess/blob/v1.11.2/README.rst)
by Niklas Fiekas and contributors, distributed as `chess` 1.11.2 under
GPL-3.0-or-later. The complete package accompanies the build in the source
archive. The Windows package includes the GPL text at
`licenses/chess/GPL-3.0.txt`. The combined application with python-chess
is conveyed under GPLv3. The MIT permission for the original project
files remains in force. The independent libraries and separate runtime
components retain their respective terms.
See the [GNU GPLv3](https://www.gnu.org/licenses/gpl-3.0.html).

The study board and recognition templates use Colin M. L. Burnett's Cburnett
chess pieces from `chess.svg`. The [piece credits](https://python-chess.readthedocs.io/en/v1.11.2/svg.html)
describe the GFDL, BSD and GPL options. Use the GPL-2.0-or-later option for
the embedded pieces under GPLv3. See `licenses/chess/artwork.rst` and the
[original piece files](https://commons.wikimedia.org/wiki/Category:SVG_chess_pieces/Standard_transparent).
The legacy project preview `docs/overlay-preview.png` adds an example board
and arrows to the pieces. Its existing [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/)
credit and terms remain separate. New study screenshots show the application
rendering the pieces on an offline board with example moves.

## Separate engine

[Stockfish 19](https://github.com/official-stockfish/Stockfish/releases/tag/sf_19)
runs as a separate UCI process under GPLv3. The upstream Windows x86-64
universal executable is unchanged and renamed to `engine/stockfish.exe`.
Its SHA-256 is `45bc8e4969147db9c2eb533810637994619bff0eacc81ccfd9854394901bcbd0`.
Read `engine/AUTHORS`, `engine/README.md`
and `engine/Copying.txt`. The source companion contains the release's
`stockfish/src`, `stockfish/scripts`, authors, license, original instructions,
and the embedded `nn-1a298aa575a0.nnue` exported byte-for-byte for rebuilding.
The network SHA-256 is `1a298aa575a085434d29027978dc36867fe9c5bcea9376654b7a8eba1e52dfc2`.
The [Stockfish networks project](https://github.com/official-stockfish/networks)
records the CC0 grant for distributed networks. Stockfish acknowledges training
data provided by [Leela Chess Zero](https://storage.lczero.org/files/training_data)
under the [Open Database License](https://opendatacommons.org/licenses/odbl/1-0/).
Maintain access to the matching sources alongside any public binary.

## Qt and Qt for Python

The Windows 1.0.0 recipe builds Qt Base, SVG and Image Formats 6.12.1
plus PySide6 and Shiboken6 6.12.1 from source. These libraries are by
The Qt Company and other contributors. This product uses Qt and Qt for
Python under the **GNU Lesser General Public License version 3** for
applicable shared components. See `licenses/qt/LGPL-3.0-only.txt` and
`licenses/qt/GPL-3.0-only.txt`. The libraries load dynamically. Individual
third-party files retain the licenses listed in their own notices.

**Local modifications dated 27 December 2026.** The build applies the
five production font changes from Qt's
[CVE-2026-124650 patch](https://www.qt.io/blog/security-advisory-cve-2026-124650-qt)
to Qt Base. It also changes Shiboken's
`libshiboken/embed/embedding_generator.py` in the private build tree to
pack the original support sources in deterministic order without compiled
Python caches. The source companion preserves the original archives,
complete upstream patch and exact edits in `project/tools/windows_qt_inputs.py`.
See `project/tools/windows_qt.py` for the selected modules, build options
and adjustments to generated resource compiler rules. Local builds do
not carry Qt's vendor signatures.

Users may modify the LGPL-covered libraries, replace compatible shared
libraries and reverse engineer the application to debug those changes.
Close the application, extract the full portable ZIP and replace the relevant
ABI-compatible DLLs, bindings or plugins in `runtime/Lib/site-packages/PySide6`
or `shiboken6`, and keep the relative filenames. The diagnostic command in
`README.txt` can exercise the replacement. Expected hashes will differ for
modified copies. Start the extracted `Stockfish Overlay.exe --tracking`
for automatic practice or omit the argument for Study. This folder
launcher accepts modified libraries. The single EXE checks its cache
against embedded originals and will reject changes there.

In the portable and installed copies, `licenses/qt` contains upstream
license texts, attributions and referenced notices for selected and
optional components. The PySide bundle retains its historical COPYING
text together with the current source license declaration. Check the
actual file-level terms. See `licenses/native/qt.json` for the build
inputs, modification digests and selected output files. Historical wheel
checks in `project/docs/evidence/qt-sdk.json` apply only to those wheels.
The prebuilt Shiboken generator is used at build time only.

See [Qt's LGPL guidance](https://www.qt.io/development/open-source-lgpl-obligations)
and [third-party notices](https://doc.qt.io/qt-6/licenses-used-in-qt.html).

This software is based in part on the work of the Independent JPEG Group.
The JPEG plugin uses libjpeg-turbo. See its [license summary](https://libjpeg-turbo.org/About/License).
This software is based in part on the work of the FreeType Team.
Qt's gray rasterizer incorporates FreeType code. See
[FreeType](https://freetype.org/) and the FTL in `licenses/qt/qtbase.txt`.

## Runtime and computing libraries

* **CPython 3.15.3 x64** comes from the official Windows embedded distribution.
  See `runtime/LICENSE.txt` and `licenses/python`. The build selects files,
  restricts the module path and disables user site initialization. It includes
  third-party libraries such as libffi, Expat and zlib-ng.
  Credits for HACL* and the Python copy of macholib are included.
  The upstream archive includes OpenSSL 3.5.10. The standalone recipe
  omits both OpenSSL DLLs and the Python native SSL, OpenSSL hashing,
  LZMA, bzip2 and Zstandard extensions. Retain the upstream OpenSSL, xz,
  bzip2 and zstd sources and notices with the corresponding CPython
  records. Earlier builds through rc.5 included those seven files.
  The PSF inventory describes the full upstream distribution. The file
  inventory at the package root identifies the selected files.
  See [Python license and history](https://docs.python.org/3.15/license.html).
* **NumPy 2.5.5** is built from its source distribution with the
  [internal BLAS and LAPACK routines](https://numpy.org/doc/stable/building/blas_lapack.html).
  The Windows recipe normalizes paths in the generated configuration
  module. See `licenses/native/numpy.json` and `licenses/numpy.txt` for
  the BSD terms and third-party texts, including LAPACK, PocketFFT,
  Highway, the UTF-8 implementation, math routines and random generators.
  The LAPACK-lite source incorporates functions from
  [Netlib's libf2c](https://netlib.org/f2c/). Preserve
  `licenses/libf2c.txt`, including the copyright, permission notice and
  warranty disclaimer. `licenses/cython.txt` credits the build tool.
  The source companion includes the Cython, Ninja and NumPy archives.
  This recipe excludes the wheel's OpenBLAS and private Microsoft DLL.
* **OpenCV 4.14.0** uses the source in `opencv_python_headless-4.14.0.94`.
  The Windows build compiles Core, Imgproc and Python bindings with the bundled
  zlib. It disables optional backends including Intel IPP and FFmpeg. See
  `licenses/opencv.txt` for the source wrapper, Apache-2.0 license, copyright,
  SoftFloat, DLPack and zlib notices. Project scripts block unpinned downloads,
  remove the forced debug path, set build options and normalize generated
  build paths. The upstream archive is preserved in full.

## Microsoft runtime components

The x64 build includes the native launcher's statically linked runtime
and six unmodified VC145.CRT files from the Visual Studio 2026 x64
redistributable directory. Those files are `concrt140.dll`, `msvcp140.dll`,
`msvcp140_1.dll`, `msvcp140_2.dll`, `vcruntime140.dll` and
`vcruntime140_1.dll`. The build excludes the copies from the Python archive.
The files are copyright Microsoft Corporation. They are separate compiler
runtime components and are excluded from the open-source license grants.

Before using these Microsoft components, read and agree to the
[Microsoft Visual C++ V14 Redistributable and Runtime terms](https://visualstudio.microsoft.com/license-terms/vs2026-ga-visualcpp-v14-redist-runtime/).
The Microsoft code linked into CPython is also covered by the Microsoft
distribution section of `runtime/LICENSE.txt`. Preserve its copyright,
patent and trademark notices. Do not imply Microsoft endorsement. Use that
code on the specified Microsoft platforms and only for lawful purposes.
Redistribution requires applicable rights under
the [Visual Studio license terms](https://visualstudio.microsoft.com/license-terms/)
and the [2026 distributable list](https://learn.microsoft.com/en-us/visualstudio/releases/2026/redistribution).
Require distributors and end users to agree to the applicable protections
for Microsoft code. Keep unmodified runtime files with the application.
These conditions concern Microsoft components only. They impose no
additional restriction on the GPL, LGPL or MIT components. For servicing,
use a verified updated application package.

## Redistributing a build

Check the pinned inputs in `windows/inputs.json` (also packaged as
`licenses/input-lock.json`) and both archive inventories. Retain all
applicable notices, provide the matching corresponding source with
equivalent access for as long as binaries are offered, and preserve a
working route to run modified compatible libraries. Separate permissions
may be needed for proprietary runtime components. The checksums identify
files and cannot establish a distributor's license or publisher identity.
