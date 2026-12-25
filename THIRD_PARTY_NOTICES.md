# Third-party software and artwork

This Windows review build is for local evaluation. Public redistribution is
on hold pending the checks below. A checksum is useful for comparing files.
It does not grant distribution rights or authenticate a publisher.

## Project and chess rules

The original Stockfish Overlay code is © 2026 Utku Yiğit Güneş and contributors.
Retain the [MIT license](LICENSE), contributor history and notices, including
the contributions of omuratlihan and hastanelvan. No contributor license has
been changed.

The app imports [python-chess](https://github.com/niklasf/python-chess/blob/v1.11.2/README.rst)
by Niklas Fiekas and contributors, distributed as `chess` 1.11.2 under
GPL-3.0-or-later. The complete package accompanies the build in the source
archive. The Windows package includes the GPL text at
`licenses/chess/GPL-3.0.txt`. Plan for GPLv3 obligations on the combined
application, including corresponding source, required notices and installation
information where applicable. Review any restrictions on downstream use,
modification and redistribution of all linked components before release.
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
runs as a separate UCI process under GPLv3. Its executable is unchanged and
renamed to `engine/stockfish.exe`. Read `engine/AUTHORS`, `engine/README.md`
and `engine/Copying.txt`. The source companion contains the release's
`stockfish/src`, `stockfish/scripts`, authors, license, original instructions,
and the embedded `nn-1a298aa575a0.nnue` exported byte-for-byte for rebuilding.
The [Stockfish networks project](https://github.com/official-stockfish/networks)
records the CC0 grant for distributed networks. Stockfish acknowledges training
data provided by [Leela Chess Zero](https://storage.lczero.org/files/training_data)
under the [Open Database License](https://opendatacommons.org/licenses/odbl/1-0/).
Maintain access to the matching sources alongside any public binary.

## Qt and Qt for Python

This product uses Qt 6.12.1, PySide6 Essentials and Shiboken6 6.12.1 by
The Qt Company and other contributors. Windows packages contain dynamically
loaded Core, Gui, Widgets, Svg, platform, style, icon and image-format plugins.
For the open-source LGPLv3 option, see the complete GPLv3 and LGPLv3 texts at
`licenses/qt/GPL-3.0-only.txt` and `licenses/qt/LGPL-3.0-only.txt`.
The commercial reference supplied in wheel metadata does not establish a
commercial grant.

Users may replace compatible shared libraries and reverse engineer the
application for debugging modifications to the LGPL-covered libraries.
Close the application, work on a separate portable copy, replace the relevant
ABI-compatible DLLs, bindings or plugins in `runtime/Lib/site-packages/PySide6`
or `shiboken6`, and keep the relative filenames. The diagnostic command in
`README.txt` can exercise the replacement. Expected hashes will differ for
modified copies. Preserve your changes before an installer repair or upgrade.
No launcher check locks these libraries to a particular binary.

The source archive includes Qt Base, Qt SVG, Qt Image Formats and PySide
Setup sources. The `licenses/qt` text bundles retain the upstream license
texts, attribution records and referenced notices, covering optional code
as well as the included files. Wheel metadata and component inventories
are under `licenses/wheels`. The accompanying project sources include
`docs/evidence/qt-sdk.json` with a comparison to Qt's Windows SDK. It records
the signed content of the thirteen matching Qt libraries and plugins and the
source inventory exceptions. The separate PySide and Shiboken binaries have
vendor signatures and the official 6.12.1 source release. Their binary build
inputs and any downstream patches still require independent confirmation.
Verify the source delivery arrangements against the final wheels.
See [Qt's LGPL guidance](https://www.qt.io/development/open-source-lgpl-obligations)
and [third-party notices](https://doc.qt.io/qt-6/licenses-used-in-qt.html).

This software is based in part on the work of the Independent JPEG Group.
The JPEG plugin uses libjpeg-turbo. See its [license summary](https://libjpeg-turbo.org/About/License).

## Runtime and computing libraries

* **CPython 3.15.3 x64** comes from the official Windows embedded distribution.
  See `runtime/LICENSE.txt` and `licenses/python`. The build selects files,
  restricts the module path and disables user site initialization. It includes
  third-party libraries such as OpenSSL, libffi, Expat, xz, zlib-ng, zstd and
  bzip2. Credits for HACL* and the Python copy of macholib are included.
  The PSF inventory describes the full upstream distribution. The file
  inventory at the package root identifies the selected files.
  See [Python license and history](https://docs.python.org/3.15/license.html).
* **NumPy 2.5.5** is distributed under BSD terms with separate notices for its
  bundled libraries. Preserve the wheel's full license tree, including OpenBLAS,
  LAPACK, Fortran runtime notices and the [GCC runtime exception](https://gcc.gnu.org/onlinedocs/libstdc++/manual/license.html).
  The Windows build selects runtime modules from the pinned wheel. The source
  companion includes the NumPy source distribution.
* **OpenCV 4.14.0** uses the source in `opencv_python_headless-4.14.0.94`.
  The Windows build compiles Core, Imgproc and Python bindings with the bundled
  zlib. It disables optional backends including Intel IPP and FFmpeg. See
  `licenses/opencv.txt` for the source wrapper, Apache-2.0 license, copyright,
  SoftFloat, DLPack and zlib notices. Project scripts block unpinned downloads,
  remove the forced debug path, set build options and normalize generated
  build paths. The upstream archive is preserved in full.
* **Microsoft runtimes** include six app-local VC145.CRT files from the
  Visual Studio 2026 x64 redistributable directory, a private MSVCP140 binary
  under the name used by NumPy and the native launcher's linked runtime.
  We exclude the ordinary runtime copies from the Qt and Python archives.
  Review the [redistribution conditions](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files),
  [VS 2022 list](https://learn.microsoft.com/en-us/visualstudio/releases/2022/redistribution)
  and [VS 2026 list](https://learn.microsoft.com/en-us/visualstudio/releases/2026/redistribution)
  for the exact payload and distributor. Verify the right to distribute the
  original and renamed files and compatibility with all applicable licenses.

## Release review

Check the pinned inputs in `windows/inputs.json` (also packaged as
`licenses/input-lock.json`) and both archive inventories.
Keep all relevant notices with the binaries. Verify the final sources,
rights to distribute, recipient rights and durable source access before
publishing. Treat the licensing analysis as a release gate requiring qualified
review. The source archive and these notices alone do not resolve it.
