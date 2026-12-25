# Stockfish Overlay — Visual Chessboard Tracking & Analysis

[![Project code license: MIT](https://img.shields.io/badge/project%20code-MIT-blue)](LICENSE)
[![python-chess dependency license: GPL-3.0-or-later](https://img.shields.io/badge/python--chess-GPL--3.0--or--later-blue)](https://github.com/niklasf/python-chess#license)

A Python desktop prototype that reads a visible chess position, follows subsequent moves, and displays **up to three Stockfish suggestions** as transparent, click-through arrows. You can open an analysis board at the opening, middlegame, or endgame.

Built as a hands-on project in **computer vision, state estimation, constraint-based inference, desktop UI development, and engine integration**. It is intended for personal chess study and engine-permitted practice—not for unauthorized assistance in live competitive games.

> **Status:** Experimental / proof of concept. The repository includes source code and automated tests; behavior has not been comprehensively validated on real Windows installations, chess websites, screen layouts, or piece themes.

## Install and run on Windows

1. Download **Source code (zip)** from the [GitHub Releases page](https://github.com/hastanelvan/stockfish-overlay/releases) and extract it to a writable folder. A Git clone also works.
2. Install **standard x64 CPython 3.11–3.15**. Enable the Windows Python launcher (`py`) or add Python to PATH. Separately download and extract **Stockfish for Windows** and remember the location of the engine `.exe`. [Python for Windows](https://www.python.org/downloads/windows/) · [Stockfish downloads](https://stockfishchess.org/download/)
3. Run **`install.bat`**. It tries the newest compatible interpreter first, creates a local `.venv`, installs the packages, and checks dependency consistency and imports. Wait for setup to finish.
4. Run **`run_auto.bat`** to launch the automatic tracker.
5. In the app, click **Choose file** and select the local Stockfish `.exe`.
6. Open the position you want to study and keep the whole board visible on your primary display.
7. Set **Black at the bottom** if Black is at the bottom, then click **Start automatic tracking**.

**Interface language.** Both modes open in English on first launch. Click **TR** at the top to switch to Turkish or **EN** to switch back. The app remembers your choice across launches and modes. You can switch while tracking or analyzing a position.

These instructions apply to source packages that include `install.py`. The beta.2 ZIP includes the earlier installer for Python 3.11 and 3.12.

![Example analysis board with White to move. The green arrow shows d3 and the two red arrows show d4 and b4.](docs/overlay-preview.png)

*White to move in the Italian Game. The overlay shows Stockfish's first choice in green (d3) and two alternatives in red (d4 and b4). All three arrows belong to the same turn.*

## What it does

- **Automatically locates an 8 × 8 board** on the primary monitor using image processing; no manual board-area selection is needed in automatic mode.
- **Recognizes the standard Cburnett 2D pieces used by Lichess** out of the box. For another 2D piece set, import a separate screenshot of its starting arrangement once. Your current game can stay on the move you want to study.
- **Tracks positions through legal-move constraints**, with support for captures, castling, en passant, promotions, and recovery from some missed frames.
- **Re-detects a board** if its window moves, is resized, or temporarily disappears; hides arrows while the board position is uncertain.
- **Offers an Elo chooser and optional human-like moves.** Green shows the recommendation at the chosen settings. Red arrows show alternatives for the same turn.
- **Reads the current position again** after a jump in the game or a sustained tracking mismatch. You can also request a fresh read and correct the side to move or castling rights.

The recognition system uses **image-processing heuristics and position constraints**, not a trained neural-network model. Stockfish supplies the chess search and evaluation; this repository does **not** implement a new chess engine.

## How it works

```text
Primary-screen capture
        |
        v
BoardLocator: locate / verify board geometry
        |
        v
BoardTracker: recognize the visible pieces from built-in or saved templates
        |
        v
Legal transition search (python-chess) + uncertainty checks
        |
        v
Verified board position and known move history
        |
        v
Stockfish UCI analysis at the selected strength and style
        |
        v
PySide6 click-through arrow overlay
```

The app keeps capturing the board while tracking. If the captured board image matches the last confirmed image pixel for pixel, the tracker skips piece recognition for that frame. As soon as a pixel changes, it checks the pieces again.

A FEN string describes a single position. During continuous tracking, the app also passes the moves it has observed to Stockfish so the engine can account for repetitions. After a fresh screen read, Stockfish analyzes from that position while the game log keeps the earlier confirmed moves.

If an image is ambiguous or does not match a legal transition, the tracker retains the last confirmed position instead of blindly applying a move. This reduces some failure modes, but does not guarantee correct recognition across arbitrary themes or animations.

## Requirements

- **Windows** (the intended desktop target; Windows behavior has not been fully end-to-end tested)
- **CPython 3.11, 3.12, 3.13, 3.14 or 3.15** (standard Windows x64 builds with `venv` and `ensurepip`). See [tested versions and dependencies](TECHNICAL_NOTES.md#python-compatibility-on-windows). Free-threaded, debug, ARM64 and 32-bit builds are outside the verified range.
- A separate, locally downloaded **Stockfish UCI executable** (not included in this repository)
- Dependencies in [`requirements.txt`](requirements.txt): PySide6-Essentials, python-chess (`chess`), NumPy, and OpenCV
- A single visible, square, clearly patterned chessboard on the **primary monitor**

Download the Stockfish engine from [stockfishchess.org](https://stockfishchess.org/). Stockfish is a third-party engine distributed under its own license; see the official [Stockfish repository](https://github.com/official-stockfish/Stockfish).

## Using the tracker

**Game history** shows every confirmed move by both sides during automatic tracking, even when suggestions are limited to your turn. Scroll back to review earlier moves. Each tracking session with moves gets its own timestamped text file, updated after each confirmed observation. Click **Open history folder** to find saved sessions after restarting the app.

Start tracking before the first move to record the whole game. When tracking starts midgame, you explicitly reread the board, or a fresh read changes the position, the next confirmed moves begin a section with its starting FEN. A change in the side to move, castling rights or legal en-passant capture also changes the position. Earlier sections remain available. Stop and start tracking when switching games to give each game its own file.

If the app has difficulty reading a different piece set, expand **Correct or reread the position**, select **Choose a piece theme image…**, and import a separate screenshot of that set in its standard starting arrangement. A tight crop of the 8 × 8 board works well. The app saves the theme for future sessions.

**Engine strength** sets the target playing strength. For example, 2500 uses Stockfish's native Elo setting when the engine supports it. The 3500 option uses that target on engines that support it and full strength on engines with a lower limit. Stockfish 19's calibrated settings span 1320–3190 Elo. Actual playing strength also depends on analysis time and hardware. Enable **Human-like moves** to favor natural moves such as castling, recapturing, or developing a piece when the engine rates them within 0.15 pawns of its selected move.

When a game opens mid-position, last-move highlights or a king in check can reveal whose turn it is. If both turns are plausible, the app shows White as an assumption and can correct it on the next observed move. For an immediate correction, choose the side to move and click **Read again and resume**. The same panel accepts known castling rights such as `Kq`. You can also show suggestions only on the bottom player's turn and adjust the analysis time.

### Running from the command line

```powershell
.\install.bat
# After setup succeeds
.\run_auto.bat
```

`run.bat` / `app.py` launch the separate manual-mode prototype. **`run_auto.bat` / `auto_app.py` are the main automatic-tracking entry points.**

### Windows setup troubleshooting

- **Python missing or the wrong version selected.** Check `py -0p` or `where.exe python`. To select a specific interpreter, set `$env:OVERLAY_PYTHON = 'C:\Path With Spaces\Python315\python.exe'` in PowerShell and run `.\install.bat` in that window. This pins setup to that executable. Run `Remove-Item Env:OVERLAY_PYTHON` to resume discovery.
- **An environment stopped working.** Close the app and rerun `install.bat`. Setup reuses a healthy matching environment. During replacement it moves the old folder to `.venv.backup-*` and restores it if setup fails. Keep the backup until you have verified both launchers. If a file is locked, close any terminals or editors using the environment and retry.
- **A download, wheel or import fails.** Run setup from PowerShell to see the full error. Check network access, your package index and the selected Python build. The compiled packages require Windows wheels. A fresh install also needs the build dependencies for the pure Python `chess` package.
- **Automation.** Set `OVERLAY_NO_PAUSE=1` to suppress error prompts. Each batch file returns a nonzero exit code on failure.

## Project structure

```text
stockfish-overlay/
├── auto_app.py          # Main automatic-tracking UI and workflow
├── i18n.py              # English/Turkish interface and saved language preference
├── board_locator.py     # Board geometry detection and verification
├── tracker.py           # Screen-derived features and legal-move tracking
├── piece_templates.py   # Built-in Cburnett references and screenshot import
├── app.py               # Stockfish integration, overlay, manual-mode UI
├── tests/               # Synthetic tracker / locator / UI / engine tests
├── requirements.txt     # Python dependencies
├── install.bat          # Windows virtual-environment setup
├── install.py           # Interpreter discovery, validation and recovery
├── run_auto.bat         # Automatic mode
├── run.bat              # Manual-mode prototype
├── TECHNICAL_NOTES.md   # Design decisions, validation and next steps
└── .gitignore
```

## Tests

The tests cover synthetic board tracking, midgame recognition, reference import, capture sequences, board orientation, castling, en passant, promotion, board detection and recovery, engine strength and style, and both manual and automatic UI flows.

**v0.2.0 Phase 1 validation.** The clean beta.3 baseline passed all 51 tests on Windows x64 CPython 3.15.2 with Stockfish 19. The working-tree tests also exercise history boundaries, ambiguous moves between frames, installer recovery and shutdown during analysis. See the [Phase 1 results and limitations](ROADMAP.md#phase-1-validation).

In a separate beta.2 check on locally rendered browser boards, the tracker followed all 54 expected moves across six combinations of piece theme (built-in Cburnett and imported Merida) and browser scale (100%, 125% and 150%). The sequences included captures, castling and promotion.

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Some engine and UI integration tests require a real Stockfish executable and the `STOCKFISH_TEST_ENGINE` environment variable:

```powershell
$env:STOCKFISH_TEST_ENGINE = 'C:\path\to\stockfish.exe'
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Tests using that environment variable are skipped when it is absent. The Windows directory-symlink test also requires permission to create symbolic links. See [TECHNICAL_NOTES.md](TECHNICAL_NOTES.md) for the validation scope.

## Known limitations

- An independently recognized midgame position has unknown move counts and repetition history. The tracker assumes no castling rights unless you supply them. It can recover an en-passant target from a recognizable last double-pawn push. Positions tracked continuously retain their move history.
- A new piece theme can require a new reference image. Use the orientation setting to match the visible board.
- Designed for **one large board on the primary monitor**. Multiple simultaneous boards, unusual 3D/textured styles, overlays, very small boards, and long animations can lead to false detection or loss of tracking.
- Legal-move catch-up covers up to two plies. After a longer jump the app attempts to identify the visible position again.
- End-to-end reliability on different Windows machines and real chess interfaces has **not** been established. Particular cases such as **captures** should be validated on the target board theme before treating results as reliable.
- Recognition uses heuristics, not machine learning; there are no training metrics or claims of model accuracy.

## Engineering focus and next steps

This project explores a useful general problem: combining **noisy visual observations** with a **structured, rule-constrained state space**. The main challenges are calibrating a board from pixels, detecting when observations are ambiguous, reconciling visual changes with legal moves, and keeping the UI responsive while an engine analyzes positions.

Useful next experiments: collect a labeled set of real board screenshots; measure move-detection accuracy separately for quiet moves and captures; add logs/replay fixtures for failures; quantify confidence thresholds; and compare template matching against a learned piece classifier.

For implementation details and a reproducible validation checklist, see [TECHNICAL_NOTES.md](TECHNICAL_NOTES.md).

## Responsible use

Use this project for **offline analysis, self-study, or settings that explicitly allow engine assistance**. Do not use it to gain unauthorized assistance in rated, competitive, or otherwise restricted live games. Respect the rules of the chess platform or event.

## Licensing and credits

- **Stockfish Overlay.** The original application source is available under the [MIT License](LICENSE).
- **python-chess.** This separate Python library by Niklas Fiekas provides legal move generation, board state, and the UCI connection to Stockfish. It is installed as the `chess` package and is licensed under the GNU GPL version 3 or later. [Library and license](https://github.com/niklasf/python-chess#license)
- **Chess pieces.** The built-in recognition templates use Colin M. L. Burnett's Cburnett piece designs through `chess.svg`. The README preview places the pieces on an example board and adds the application's arrows. The preview is shared under CC BY-SA 3.0. [Artwork source](https://commons.wikimedia.org/wiki/Category:SVG_chess_pieces/Standard_transparent) · [SVG rendering credits](https://python-chess.readthedocs.io/en/latest/svg.html) · [Preview license](https://creativecommons.org/licenses/by-sa/3.0/)
- **Stockfish.** The engine is a separate GPLv3 project. This source release and the Windows batch files leave the engine download to the user. [Stockfish license](https://github.com/official-stockfish/Stockfish/blob/master/Copying.txt)

Other Python dependencies retain their respective licenses.
