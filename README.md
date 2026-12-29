# Stockfish Overlay

[![Project code licensed under MIT](https://img.shields.io/badge/project%20code-MIT-blue)](LICENSE)
[![python-chess licensed under GPL-3.0-or-later](https://img.shields.io/badge/python--chess-GPL--3.0--or--later-blue)](THIRD_PARTY_NOTICES.md)
[![Windows x64 source targets](https://img.shields.io/badge/Windows%20x64-Python%203.11%E2%80%933.15-315669)](TECHNICAL_NOTES.md#python-compatibility-on-windows)

Review a recorded game on a supported board or explore variations in the
offline study window. The compact tracker shows up to three numbered moves
and a White-perspective evaluation on both turns. Use it only for offline
training and environments that explicitly allow engine assistance.

## Start on Windows

**[Download Stockfish Overlay 1.0.0 for Windows x64](https://github.com/hastanelvan/stockfish-overlay/releases/download/v1.0.0/Stockfish-Overlay-1.0.0-windows-x64.exe)**
· [Release notes, checksums, portable ZIP and corresponding source](https://github.com/hastanelvan/stockfish-overlay/releases/tag/v1.0.0)

Check [published releases](https://github.com/hastanelvan/stockfish-overlay/releases)
for availability. A source revision may precede the corresponding Windows files.

1. Check the EXE against **SHA256SUMS** on the release page. The application
   is unsigned. Leave Windows protections enabled. The [distribution
   terms](THIRD_PARTY_NOTICES.md) include the Microsoft runtime terms.
2. Double-click **Stockfish-Overlay-1.0.0-windows-x64.exe**. Python,
   Qt and Stockfish 19 are included. Allow space for a per-user copy
   of the program files on the first launch.
3. Open one authorized analysis board on a display free of unrelated
   content. Select that display or choose **Start automatic tracking**.
   Leave **Standard opening** enabled for a new standard game. A midgame
   diagram may need confirmation of the turn or remaining rights.
4. Use **Pause** and **Resume** for a break. If tracking loses the game,
   leave the current position visible and select **Re-detect**. A gap
   that cannot be verified starts a separate history section. **Settings**
   includes automatic startup, the engine, history and corrections.

Recognition depends on the visible theme, board geometry and obstructions.
Check the position against your recording. A still image cannot establish
earlier repetitions. [Tracking details](#optional-practice-tools) ·
[Windows instructions](docs/windows.md) · [English and Turkish guide](windows/README.txt)

### Offline study

For a local board without screen capture, start the EXE with `--study`
or extract the entire portable ZIP and open **Stockfish Overlay.exe**.
You can import PGN, FEN and supported images, play out a variation and
save your work without an account or network connection.

![The English study window shows the Italian Game after 4...Nf6, with a vertical evaluation bar, numbered arrows, three lines and the move history.](docs/study.png)

*Stockfish 19 at depth 16 in the included Italian Game. The packaged rc.3
widgets rendered these views offscreen. The [analysis record](docs/evidence/study-86493cf.json)
includes the position, search limits, scores, continuations and image
hashes. A new search can differ.*

[Turkish light theme with Black at the bottom](docs/study-tr.png) ·
[Line inspector](docs/line.png) · [Windows guide in English and Turkish](windows/README.txt)

### Start from source on Windows

1. Extract a **trusted copy of this revision** to a writable local folder.
   A short path outside a sync folder helps avoid file locks. Older
   [source releases](https://github.com/hastanelvan/stockfish-overlay/releases)
   have their own instructions and do not include this study window.
2. Install [standard x64 CPython](https://www.python.org/downloads/windows/)
   3.11 through 3.15 with the launcher or Python on PATH, `venv` and
   `ensurepip`. Run `install.bat`. First setup needs the packages pinned
   in [requirements.txt](requirements.txt) and [requirements-build.txt](requirements-build.txt).
3. Run **`run_auto.bat`** for tracking or **`run_study.bat`** for study.
   In Study, explore a game immediately or select **Choose
   engine** and point it at a trusted, extracted
   [Stockfish for Windows](https://stockfishchess.org/download/) executable.
   Selecting an engine runs a local program. Source setup leaves that choice
   to you on each launch.
4. Use **TR** at the top to switch to Turkish, or **EN** to return to English.
   Study remembers its own language and display choices.

```powershell
.\install.bat
if ($LASTEXITCODE -eq 0) { .\run_study.bat }
```

See [security and privacy](SECURITY.md) before running a build or sharing
a diagnostic.

## Try a study

Choose **Try the example games**. In the [Italian Game](examples/italian-game.pgn),
select **4...Nf6** in the move list. Use **Lines** to step through a forecast
without changing your game. Close the inspector and play **5. d3** on the
board or enter `d3`. The original **5. d4** remains available when you
step back. Select the Queen’s Gambit in the game picker to try a second game.

Save as **.sfo** to reopen the games at the same branch, move and orientation.
A **.pgn** holds the games and variations. Exporting **.fen** saves only the
current position, so save the study separately to keep your moves. You can
also open an existing tracking **.txt** history. Each recorded section opens
as a separate game. The app accepts standard chess, UTF-8 text files and
complete six-field FENs.

### Read the analysis

- **White is always positive.** A score of `+1.4` favors White by about
  1.4 pawns. `-0.2` favors Black. `M3` means White can force mate in three
  moves and `-M3` favors Black. The bar flips with the board. Its height
  is a visual scale, with no win-probability calibration.
- The best candidate for the **side to move** is **1 green**, followed by
  **2 orange** and **3 red**. The third choice can still be a good move.
  Clicking a candidate plays its first move in the study. Numbers remain
  visible with the blue, orange and purple palette.
- The arrows, labels, list and bar share a single search result. A dash
  means the score is unavailable. Moving, pausing or losing the engine
  clears the previous analysis. A forced ending shows the game result.
- **Settings** controls light and dark themes, bar visibility, side and width,
  one to three candidates, arrows, opacity, label size and alternative colors.
  Selecting a piece clears the arrows temporarily and highlights legal targets.
  For small windows, try the default 13 px labels.
- Set a time limit, optional depth cap, thread count and hash memory in
  **Settings → Engine**. The defaults use one thread, 32 MB of engine hash
  and 700 ms per search. A depth cap can stop the search sooner.

### Study shortcuts

| Task | Keys |
| --- | --- |
| New, open or save | `Ctrl+N`, `Ctrl+O`, `Ctrl+S` |
| Enter a FEN or copy the current one | `Ctrl+I`, `Ctrl+Shift+C` |
| Open a tracking history | `Ctrl+H` |
| Move a piece with board focus | Arrow keys, then `Space` or `Enter` for each square. `Esc` cancels selection. |
| Play a typed move | Enter SAN such as `Nf3` or UCI such as `g1f3` and press `Enter`. |
| Previous or next move | `Alt+Left`, `Alt+Right` |
| First or last position | `Alt+Home`, `Alt+End` |
| Flip the board or open settings | `Ctrl+F`, `Ctrl+,` |
| Choose an engine, pause or resume | `Ctrl+Space` |
| Inspect a line | `Ctrl+L` or `Alt+1` through `Alt+3` |

## Open a recorded image

Select **Open** and choose one opaque PNG, JPEG, BMP, WebP or still GIF.
Use one complete, square, unobstructed 2D board. A larger PNG works best.
The program searches the image for the board. Review the proposed position
and supply missing information before accepting it. A picture alone cannot
recover move counts, repetition history or all castling and en passant rights.
When **Confirm en passant** appears, select the target square of the
capture or **No en passant capture**. The same visible pieces can mean
checkmate or a legal escape. If the last move is unknown, cancel and
check the recording. Opening a full FEN uses its explicit target field.
Prefer PGN for an exact replay.

Cburnett pieces have built-in references. For another set, choose
**Settings → Images** and supply a separate, clear picture of the **standard
starting position** with those pieces. Check which army is at the bottom.
Custom references require lighter White pieces. A wrong reference can
mislabel later images. Relearn the set from a known opening or enter FEN
when the position is uncertain. In a [small test of public images](docs/evidence/recorded-51330ea.json)
repeated with rc.3, none of the unfamiliar designs produced a complete
position without calibration. After registering two designs, two of five
later images gave one correct orientation, two needed a choice and one
was refused. These examples do not predict accuracy on another piece set.

## Optional practice tools

Use only with recorded material or an explicitly authorized local practice
source. The study window above never needs access to another application.

- The [single Windows EXE](docs/windows.md) opens the compact tracker
  with Stockfish 19 included. **`run_auto.bat`** runs the same `auto_app.py`
  from this checkout with a trusted engine you choose. Select the authorized
  display or press **Start automatic tracking** to accept the shown one.
  **Start automatically on this display** confirms the selection and remembers it
  with the verified engine. This is optional. A different display setup or
  changed executable can require a fresh selection. The entire selected
  display can enter memory, including other windows. Keep unrelated content
  off that display. The app writes no capture files.
- **Pause** stops scanning and suppresses automatic startup until you start
  again. **Resume** in the same app keeps the verified game and log, checks
  the board again and requests fresh analysis. On a normal close, Windows
  can retain the last verified game for reconnection for up to 12 hours.
  Keep the recording open in the same window on the same display. Reopen
  the app, select the engine and display if needed, and leave the board
  visible. The app checks the saved log and fresh observations before
  continuing. A different window or an unexplained jump can require a
  fresh confirmation. For a different game in the same window, choose
  **Settings → New game**. Identical positions can belong to different games.
- Leave **Standard opening** checked for a fresh standard game. With a
  configured source the exact starting layout or a unique first move and
  reply can establish the opening automatically. Turn this off before
  scanning an older recording that returns to an opening layout. A saved
  ongoing game takes priority when the same window is recognized.
- If a position stops updating, leave the current board visible and use
  **Re-detect**. It checks fresh frames and restarts analysis. If the
  tracker cannot verify the intervening moves, it preserves the log and
  begins a separate section. Supply only the missing information from
  the recording. **Settings** includes history, diagnostics, engine
  options and manual correction. A correction opens inline when needed.
- Keep one visible board fully inside the display. The tracker rechecks its
  location after movement, resizing or obstruction. A mismatch suspends
  suggestions. The legal placement, supported rank numbers and verified
  moves can establish the bottom side. If ambiguous, select it in **Correct
  or reread the position**. Confirm any unknown turn and possible castling
  rights there and use **Read again and resume**. A side at the bottom can
  be waiting for the other side to move. Only enable last-move highlights for a
  source that reliably marks the actual move. A conflicting mark or
  intermediate diagram pauses analysis. Check the recording, enter
  the known turn, castling and en passant information and read again.
  The same pieces and last move can recur after a rook lost castling
  rights. A reliable mark for the original pawn move can confirm a
  return because that pawn cannot make the same move twice.
  If a correction contradicts trusted marks, the app clears the rejected
  fields and waits for **Read again and resume**. Check the recording
  first. Returning a king or rook home cannot restore castling rights.
  The starting layout can recur. If the app asks for rights, enter
  only the rights that remain. For example, use `Qkq` if only White's
  h1 rook has moved, or `-` if neither side retains any castling rights.
  A piece in the way can prevent castling without losing the right. Let
  both the king and rook finish moving before checking the score. With an
  unconfirmed starting layout it can follow those moves while waiting
  for rights, but holds analysis and logging until confirmation.
  Enter all corrections before submitting them. If the diagram or the
  fields change during a retry, check the current position and submit
  again. A blank reread keeps the move history if the same verified
  position and moves survive, including after the board flips. An accepted
  correction starts a separate section even if you entered the existing
  rights. Earlier clocks and repetitions are unknown when joining a game
  partway through. In that case the move log counts from the observed section.
- Clear notifications and floating controls before reading a recording.
  Small translucent marks sometimes survive recognition. [Synthetic
  trials](docs/benchmarks.md#new-paint-inside-one-piece) still missed
  30 marks on 999 readable transitions with exposure changes and one
  on 288 with palette changes. [JPEG compression](docs/benchmarks.md#compressed-diagrams)
  can hide a mark. A thin mark can also resemble a resampled stroke.
  Check the board and use a complete FEN or PGN if a detail is unclear.
- A still image can leave an en passant capture uncertain. When prompted,
  open **Correct or reread the position**. Enter the square the pawn crossed
  (for example, `d6` after Black played `d7–d5`), or `-` if the right has
  expired. Select **Read again and resume**. If the last move is unknown,
  use the recording or a complete FEN before continuing. Tracking
  can catch up by at most two half-moves. Hidden moves, including
  cycles that return to the same layout, can leave no visible evidence.
  Import the PGN to replay the exact game.
- **Evaluation bar** / **Değerlendirme çubuğu** is on by default and remembers
  your choice. Leave about 50 logical pixels of free space beside the board
  inside its window. The bar flips with the board and evaluates both turns,
  even with **Show suggestions only on my turn** enabled. An ellipsis means
  the current score is pending. The bar's height shows relative
  advantage. It does not predict the chance of winning. If Windows cannot
  exclude the overlay from capture, the app warns you and shows text only.
- The automatic overlay ranks up to three moves for the player to move.
  **1 green**, **2 orange** and **3 red** each show their own evaluation.
  A third choice can still be good. Positive values favor White. `+M3` means
  White can force mate in three moves and `-M3` means Black can. A dash means
  the score is unavailable. The bar uses the first candidate's score. With
  limited strength or **Human-like moves**, the panel lists the practice
  choice separately because it may differ from the highest-ranked line.
  **Game history** records both sides even when suggestions are restricted to
  one side. **Open history folder** shows timestamped text files.
- **`run.bat`** opens manual mode for a chosen area and a supplied position.
  See the [legacy preview](docs/overlay-preview.png) for the earlier practice
  presentation. Its arrow colors differ from the study board.

Synthetic fixtures cover two piece sets, three palettes and boards at various
locations, including on a simulated 4K source. Similar symbols, small compressed
images, animations, competing boards, unusual highlights and 3D themes can
fail. A small mark can escape detection on a single frame. Use an
unobstructed recording and check the pieces before analysis. If possible,
enlarge small boards and keep the same piece set. See the
[recording tests and limits](docs/benchmarks.md#compact-recordings-and-study-redraws).
Tracking can reconcile a unique sequence of up to two half-moves.
A jump in a recording can look exactly like a legal move. Use the study move
list for backward navigation. Physical mixed-DPI displays and real-world
recognition accuracy still need independent validation.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Setup cannot find Python | Inspect `py -0p` or `where.exe python`. To select a specific interpreter, set `$env:OVERLAY_PYTHON = 'C:\Path With Spaces\Python315\python.exe'` for the current PowerShell session. Remove that override with `Remove-Item Env:OVERLAY_PYTHON`. |
| Setup reports a wheel or hash error | Check the selected x64 build, network and trusted package source. Keep hash verification on. The setup log identifies the failing stage. |
| A local environment stops working | Close this app and rerun `install.bat`. Setup reuses a healthy matching environment and preserves a replacement backup as `.venv.backup-*`. Keep it until all three launchers work. Check [recovery notes](TECHNICAL_NOTES.md#python-compatibility-on-windows) after an interruption. |
| Engine unavailable | Check the file source and CPU compatibility. Select the extracted local executable. Keep the board open for manual study if an engine fails. |
| No current score | Check for a terminal position, pause, uncertain turn, a pending import or a search without an exact score. Never interpret a dash as equality. |
| File in use | Keep your study open. Save to another local filename or close the program holding that file. Reopen your saved copy before discarding earlier work. |

## Evidence and development

The first Windows comparison measured a median of **82 ms** to locate a board
in a 1080p fixture, down from **695 ms** in the preserved tree. Checking an
unchanged full source took longer because the search now checks every pixel
before reusing its location. One synthetic run followed 288 of 288 expected
moves in 72 sequences and rejected seven negative scenes. These are local,
workload-specific measurements. See [benchmark inputs, timings and limitations](docs/benchmarks.md).

- [Architecture and the Python / Rust decision](docs/architecture.md)
- [Rules, recognition and historical compatibility results](TECHNICAL_NOTES.md)
- [Verification instructions](docs/testing.md) and [Windows packaging](docs/windows.md)
- [Contributing](CONTRIBUTING.md), [changes](CHANGELOG.md) and [roadmap](ROADMAP.md)

The [original validation](ROADMAP.md#phase-1-validation) covers the beta.3
baseline and preserved fixes. An earlier beta.2 check followed 54 moves on
locally rendered Cburnett and Merida boards at 100%, 125% and 150% scale.
Those historical results apply to their respective builds.

## Responsible use

Use Stockfish Overlay for offline analysis, training and explicitly permitted
practice. Never use engine assistance in a rated, competitive or other game
that prohibits it. Respect the platform or event rules and the privacy of
people whose games and images you study.

## Licensing and credits

- Utku Yiğit Güneş and contributors, including omuratlihan and hastanelvan, developed Stockfish Overlay. The original application code retains its [MIT license](LICENSE).
- **python-chess.** This separate Python library by Niklas Fiekas provides legal move generation, board state, and the UCI connection to Stockfish. It is installed as the `chess` package and is licensed under the GNU GPL version 3 or later. [Library and license](https://github.com/niklasf/python-chess#license)
- **Chess pieces.** The built-in recognition templates use Colin M. L. Burnett's Cburnett piece designs through `chess.svg`. The legacy overlay preview adds an example board and arrows and retains CC BY-SA 3.0. The new study screenshots render the same artwork in the application. [Artwork source](https://commons.wikimedia.org/wiki/Category:SVG_chess_pieces/Standard_transparent) · [SVG rendering credits](https://python-chess.readthedocs.io/en/latest/svg.html) · [Preview license](https://creativecommons.org/licenses/by-sa/3.0/)
- **Stockfish.** The Windows EXE and portable ZIP include Stockfish 19 as a separate GPLv3 UCI engine. Source users select their own executable. [Stockfish license](https://github.com/official-stockfish/Stockfish/blob/sf_19/Copying.txt)
- **Qt and Qt for Python.** The app uses dynamically linked Qt, PySide6 and Shiboken6 under LGPLv3. The portable ZIP supports replacement of compatible libraries.

The combined application with python-chess is distributed under GPLv3.
Individual components retain their licenses. Read the [third-party notices](THIRD_PARTY_NOTICES.md).
The [corresponding source archive](https://github.com/hastanelvan/stockfish-overlay/releases/download/v1.0.0/Stockfish-Overlay-1.0.0-sources.zip)
includes application and engine sources, the NNUE network and dependency
sources. GitHub's automatic repository archives contain only the project.
