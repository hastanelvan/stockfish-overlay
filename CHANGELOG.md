# Changes

## 1.0.0 · Windows x64

The Windows EXE opens the compact automatic tracker. Stockfish 19,
Python and the GUI runtime are included. Select one authorized practice
display. Use **Settings** for startup preferences, history, engine
options and corrections. Choose **TR** or **EN** for the language.

* Follow a standard opening, including an early move or reply. Track
  legal castling as one move while the king and rook finish animating.
* Compare up to three numbered moves with individual scores. The
  evaluation bar stays available on both turns. Positive favors White.
* Pause and resume the verified game. On reopening, the tracker checks
  a saved session against the selected source and a fresh board.
* Use **Re-detect** on the current position after an interruption. The
  tracker can reconcile up to two half-moves. Larger or ambiguous gaps
  can require confirmation and begin a separate history section.
* Use `--study` for offline PGN, FEN, saved studies and variations.
  The portable ZIP starts in Study. Launch it with `--tracking` for the
  same automatic tracker.

**Limits.** Board themes, occlusion and scaling affect recognition.
Earlier history cannot be recovered from a still image. Windows may
show a warning for the unsigned EXE. Keep security protections enabled.
The owner accepted rc.9 on their own desktop. Independent clean-machine
verification remains open.

See [Windows instructions](docs/windows.md) and [licenses and corresponding
source](THIRD_PARTY_NOTICES.md). Use engine assistance only for offline
study or analysis where it is expressly permitted.

## Eighth private candidate · 1.0.0-rc.8

Private Windows candidate for offline review. See the
[qualification checklist](docs/development-status.md).

* Preserve lost castling rights when the pieces return home. Practice
  can ask for the remaining rights on a reread or a marked opening.
  The question persists if the highlight fades or the theme changes.
* Pause when a past diagram also fits a new continuation or the
  trusted last move contradicts how the pieces reached that diagram.
  Compare the changed squares to limit the work on this recovery path.

## Seventh private candidate · 1.0.0-rc.7

Held after [castling review](docs/evidence/hold-7b7f6cc.json).

* Check intervening practice frames before accepting a move, including
  while waiting to confirm a repeated frame. Pause if those frames
  contradict the turn or an en passant opportunity.
* Discard a correction when the source no longer shows the same position.
  Keep the obstruction check when reloading an equivalent profile.
* Refresh existing PGN half-move counts and unfinished termination tags
  when editing the main line.
* Compare matching pieces and look for new marks on standard artwork.
  Some small marks still pass, especially after JPEG compression.

## Sixth private candidate · 1.0.0-rc.6

Held after independent review. See [the findings](docs/evidence/hold-bd25dde.json).

* Pause on more covered pieces, including when the last move is tinted
  or the view changes color or direction. Thin marks can still be missed.
* Skip expensive mask calculations on uniform squares after checking
  the full interior for signs of a piece.
* Check calibration files before reading the first tile. Only stored
  and deflated entries are supported. The package self-test saves and
  reloads a generated profile, and the MSI builder checks the result.
* Verify SHA-256 with Windows CNG in the standalone application. Omit
  four OpenSSL-related files and three unused compression modules.

## Fifth private candidate · 1.0.0-rc.5

Local Windows review candidate. No public v1 release has been made.
See the [acceptance record](docs/development-status.md) for open gates.

* Clear results if an idle engine exits after completing a search.
  Dismiss any obsolete move detail and offer a retry in Study and
  automatic practice. Ignore notifications from a replaced engine.
* Reject animated PNG files when opening a still or calibrating pieces.
  Selecting a frame by accident could produce a different position.
* Pause on a sequence that conflicts with an earlier diagram, including
  after an interruption or a flip. A repeated last-move highlight alone
  cannot rule out a hidden loss of castling rights. Preserve the verified
  move stack until there is enough evidence to continue.

## Fourth private candidate · 1.0.0-rc.4

Withheld after review of engine exit, animated images and recorded moves.

* Stop an abandoned engine request after checking the executable or
  reading options. This avoids unnecessary engine launches and searches.
* Keep a manual correction bound to the submitted diagram. Clear stale
  turn and rights fields after an unsuccessful initial read, a changed
  position or a stopped session. Ask for confirmation in English or Turkish.
* Preserve history boundaries on interrupted rereads. Automatic retries
  use the frame already checked during that update.
* Compare local marks across changes of brightness, scale and orientation.
  Recover from a sharper reversed copy of the same layout when automatic
  orientation is enabled. [Some small marks remain undetected](docs/benchmarks.md#exposure-orientation-and-localized-changes).

## Third private candidate · 1.0.0-rc.3

Held after an interrupted reread could start analysis for the wrong side.
The [qualification record](docs/evidence/candidate-86493cf.json) applies to
the archived build.

* Keep the Study board's keyboard focus visible under arrows and avoid
  more collisions between score labels and neighboring moves.
* Improve contrast for light pieces and rendering of thin strokes when
  Study is drawn at a fractional device scale.
* Preserve castling evidence when a king or rook returns to its original
  square. Stop retries that would otherwise restore contradicted rights.
* Check resampled artwork, local marks and recovery across view changes.
  Check the complete stroke pattern before accepting the piece color.
  [Small marks and first-frame limitations](docs/benchmarks.md#compact-recordings-and-study-redraws)
  remain relevant when importing images.
* Reuse prepared piece references across observations. Limit numerical
  threads in the affected source launchers when no user override is set.
* Document a read-only PowerShell check for an extracted payload and
  distinguish test-peer startup delay from an engine timeout.

## Second private candidate · 1.0.0-rc.2

* Pause on contradictory recorded moves. Ask about en passant when
  a missed double push could change the legal moves in a still image.
* Reject an engine line whose immediate mating reply contradicts the
  score. Restore the first move after rewinding and cancel stale drags
  at terminal positions.
* Move numeric labels away from kings and name the orientation,
  missing evaluation and variation selector for assistive technology.
* Reuse template calculations, keep double precision during weighting
  and reject missing observations after a change of piece set.
* Search each colour within its occupied bounds. Reject incomplete grid
  searches and conflicting fits, even when the old board is still visible.
  Release detection workers from the window's existing completion handler.
* Preserve bundled engine verification when an alternate filename refers
  to the same executable. Recheck custom paths before starting a new engine.
* Bound compiler and diagnostic child processes. Require reviewed
  runtime and source inventories before packaging. The private Windows
  recipe builds Qt with a font fix and compiles its bindings and NumPy
  from source. [Development setup has separate security limitations](SECURITY.md).

## First private candidate · 1.0.0-rc.1

### Study

* Added a local chessboard with English and Turkish controls, keyboard
  moves, light and dark themes, example games and adjustable engine limits.
* Added FEN, PGN, saved studies, imported tracking histories and recorded
  board images. Explore variations, return to an earlier position and
  inspect continuations without changing the game.
* Added a White-perspective evaluation bar and up to three numbered
  candidates. Rank follows the side to move. Scores, principal lines
  and indicators share one analysis snapshot.

### Reliability

* Validate standard positions and moves before analysis. Preserve rights,
  en passant and the move stack through view changes. Distinguish claimable
  draws, automatic endings, uncertain state and a missing score.
* Reject stale, partial or contradictory analysis where it cannot be
  displayed consistently. Enforce a shared search deadline even if the
  watchdog starts late. Stop and retire owned workers and engines on
  cancellation, error and close.
* Start recognition when an authorized practice source is selected with
  an engine configured. Recheck location, orientation and piece identity.
  Suspend on ambiguity, occlusion or a possible rewind. Keep the verified
  board and game history during recovery.
* Add explicit theme references, legal transition checks, promotion
  identity checks and safeguards against ambiguous image changes.
* Make text saves atomic. Harden source setup against linked environments,
  path aliases and interrupted replacement.

### Delivery and verification

* Added private, unsigned Windows x64 portable and per-user MSI builds,
  a source companion, offline diagnostics, integrity checks and notices.
* Expanded automated coverage, synthetic vision workloads, local Windows
  measurements and independent review. Native GUI and clean installer
  acceptance remain separate.
* Kept the Python application and separate UCI engine. See the
  [architecture decision](docs/architecture.md) and [benchmarks](docs/benchmarks.md).

## [v0.1.0-beta.3](https://github.com/hastanelvan/stockfish-overlay/releases/tag/v0.1.0-beta.3)

The starting release for this work includes manual and automatic practice
tools. The [historical notes](TECHNICAL_NOTES.md) and
[original validation](ROADMAP.md#phase-1-validation) distinguish that
release from the owner's preserved development changes.
