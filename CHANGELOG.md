# Changes

## Unreleased · 1.0.0-rc.1

Local Windows review candidate. No public v1 release has been made.
See the [acceptance record](docs/development-status.md) for open gates.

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
