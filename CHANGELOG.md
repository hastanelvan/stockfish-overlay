# Changes

## Unreleased · 1.0.0-rc.2

Local Windows review candidate. No public v1 release has been made.
See the [acceptance record](docs/development-status.md) for open gates.

### Changes since the first private candidate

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
