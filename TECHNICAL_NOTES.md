# Technical notes on chess state and recognition

The [architecture decision](docs/architecture.md) covers the desktop runtime
and module boundaries. The [measurement log](docs/benchmarks.md) separates
fixture results from claims that still need an independent Windows environment.

## 1. What the application knows

Study replays a legal game from a known root. It keeps the move stack for
repetition, castling, en passant and the halfmove clock. A standalone FEN
describes one position and its counters. A picture contains less information.
The same placement can occur in different games, on different turns and with
different rights. Prefer the original PGN when history matters.

The text boundary accepts six-field orthodox FEN. It checks legal material,
castling syntax, king safety and a possible preceding double push when the en
passant field is present. Every surviving pawn needs a distinct starting
file. Its minimum file changes cannot exceed the ranks it has advanced.
Their sum cannot exceed the number of missing opposing pieces. A pawn
that just moved two squares started on its current file. With all 32
pieces present, opposing pawns must still face each other on every file.
The same checks apply to a proposed image position where the necessary
information exists. A legal replay starts from a validated root. These
are necessary checks. Proving that an arbitrary diagram can be reached from
the opening is outside their scope. The implementation distinguishes optional
draw claims from automatic results. In addition to the outcomes recognized by
python-chess, it proves some dead positions with completely locked pawns.
It cannot classify every possible fortress. Refer to the
[FIDE Laws of Chess, articles 5 and 9](https://handbook.fide.com/chapter/e012023).

PGN input uses a bounded UTF-8 parser for standard chess. It accepts game
collections, standard algebraic notation, comments, numeric annotations,
variations and FEN starts. The importer rejects a contradictory result or
illegal branch instead of silently truncating it. Export normalizes notation,
spacing and headers. Keep original files when exact formatting matters.
Study retains a recorded result by opening a separate game if you play
beyond a recorded resignation or agreement.

| Limit | Value |
| --- | --- |
| FEN file | 256 bytes |
| PGN or history text | 2 MiB |
| Saved study | 6 MiB including the bounded PGN |
| Games, total moves, plies along one line | 256, 12,000, 2,048 |
| Variation nesting and comment length | 32 levels and 16,384 characters |
| Opaque still image | 32 MiB, up to 24 million pixels, at least 160 px in each dimension |

## 2. Processing pipeline

**Source.** Study uses the local board, selected documents and recorded
pictures. It never starts screen capture. Optional automatic practice starts
on a deliberately selected authorized display when an engine is ready.
The user can opt in to [remembering this engine and display](SECURITY.md).
Pause suppresses startup across launches. Clean shutdown can save a
protected [reconnection record](SECURITY.md) for up to 12 hours. Only a
freshly checked board in the same source can resume the logged game.
A full search can see everything on the display. A crop is checked again
before presenting analysis. Changing the display requires a new selection.
The manual tool accepts an explicit board area and FEN.

**Geometry.** `BoardLocator` scores alternating square colors and grid
regularity, refits boundaries and rejects competing boards. Two stable
detections establish the automatic crop. The application maps physical
pixels to the chosen display's logical geometry. A full-image digest
prevents the fast path from ignoring changes beyond the previous region.
The click-through overlay covers the board and, where the window has
room, one narrow side strip. Windows capture exclusion avoids feeding the
painted recommendations back into recognition. If unavailable, the window
stays hidden and the automatic panel reports text-only suggestions.

**Pieces.** `BoardTracker` measures 24 × 24 silhouettes and brightness
against Cburnett or a separately confirmed custom reference. It checks the
grid, unexplained ink, the distance between candidate symbols, central
strokes and the edges of similar pieces. Last-move highlights, check
gradients and small legal-move dots have limited support. A different set
must be calibrated from an intact starting position. Similar occupancy
alone cannot identify each piece. White must be lighter than Black in an
unfamiliar set. The cache contains features and a reference-format marker.

**Orientation and turn.** A known opening, legal diagrams, consistent
inset rank labels and continuity can identify the bottom side. If both
directions still fit, the user must choose.
A file import asks for the turn when necessary. The tracker considers both
turns and suspends analysis if the turn is only a placeholder. Optional
last-move evidence is disabled by default. A trusted, plausible last double
push can establish an en passant target. Automatic practice withholds
analysis while a possible castling right or legal en passant capture
remains unresolved. **New game** declares the standard root and supports
the first move or pair arriving during detection. Without this declaration
the opening may have lost rights. A change of theme
or fading marks cannot clear this question for the same opening.

**Transitions.** Two independently valid frames must agree. A unique legal
one- or two-ply sequence can advance the board. If two different promotion
sequences yield the same visible result, or previous placements suggest
a rewind, the tracker keeps the verified position. A changing or obscured
image clears current analysis. Recovery requires stable evidence. Use
**Read again and resume** for a confirmed jump. A direct edit that happens
to look like a legal move may be indistinguishable from normal play.
When a short glimpse of a historical layout also fits a legal continuation,
the tracker can no longer treat it as proof of a rewind. It checks
the arrival move if trusted highlights are available. Returning to a
repeated layout after a rewind can require confirmation because the
pieces do not identify the visit. [Castling checks](docs/benchmarks.md#castling-after-a-return-to-the-opening)
exercise both sides and reopened histories.

**Engine.** A serial UCI session performs bounded searches. The owning
worker holds a board copy. A new request invalidates previous replies.
Study and the automatic overlay use a coherent MultiPV sweep with White-perspective
scores, sorted for the player to move. The candidate list, bar and labels
share that result. A bound or missing score cannot stand in for an exact
value. Mate in one for the mover requires an actual checkmate. Manual
analysis can emphasize the strength-adjusted choice. The automatic panel
lists this choice separately from its ranked candidates.

**Practice strength.** Numeric targets use the engine's advertised UCI Elo
range. Stockfish 19 advertises 1320–3190 here. Selecting 3500 on an engine
with a lower ceiling requests full strength. The optional human-like
preference examines up to four choices. It can favor castling, a recapture,
development, a central pawn move or check within 15 centipawns of the
selection. It preserves a reported mate, a nonnegative evaluation and an
advantage of at least one pawn when the original choice has one. No usable
score means no tie-break.

## 3. Recovery and persistence

The tracker records both sides in SAN. A compatible reread can keep a
continuous section. An explicit state correction, incompatible turn, change
of castling rights or a different legal en passant opportunity begins a
new section on the next move. Earlier sections stay in the file. A new
game gets a distinct filename. A failed write keeps the unsaved record
for retry. A diagram acquired midgame uses section-relative FEN counters
starting at 0 and 1. It cannot recover earlier repetitions or clock values.
Pause retains the complete verified stack and history. Resume rechecks
the source and requires fresh frames before a new search can start.

Study sessions retain the PGN, game, route through variations, cursor and
orientation. Save the study explicitly. FEN export alone cannot preserve
the session. The writer validates the new document before atomic replacement.
A sync conflict may still prevent replacement. Keep both copies until the
intended file reopens successfully.

## 4. Evidence and validation scope

See [testing](docs/testing.md) for local commands and [the checkpoint](docs/development-status.md)
for results, skips and pending acceptance. The tests cover chess rules,
record parsing, rendered images, geometry, UCI subprocesses, shutdown,
installer recovery, package contents and offscreen Qt behavior. Synthetic
images cannot establish reliability on arbitrary themes or physical displays.
Engine-backed tests require a verified `STOCKFISH_TEST_ENGINE`.


### Python compatibility on Windows

The historical beta.3 installer validation below used standard Windows
x64 CPython. All 44 earlier tests passed on each interpreter before the
addition of six installer tests and a GUI smoke test. These results
belong to the earlier revision. The [preserved Phase 1 record](ROADMAP.md#phase-1-validation)
and [current checkpoint](docs/development-status.md) track later checks.

| Python | NumPy | Fresh install and repeat | Tests with Stockfish 19 | Native Qt smoke |
| --- | --- | --- | --- | --- |
| 3.11.9 | 2.4.6 | Pass | 51/51 | Pass |
| 3.12.10 | 2.5.5 | Pass | 51/51 | Pass |
| 3.13.17 | 2.5.5 | Pass | 51/51 | Pass |
| 3.14.7 | 2.5.5 | Pass | 51/51 | Pass |
| 3.15.2 | 2.5.5 | Pass | 51/51 | Pass |

Each project copy used a fresh environment in a path containing spaces. The full suite used Qt's offscreen platform with zero skips. A separate run used the native Windows platform for both windows. The 3.11 and 3.13 runtimes were extracted into temporary directories using the Python install manager. These checks cover one Windows machine and the listed package versions.

### Current source setup

Use a standard, release Windows x64 CPython 3.11–3.15 with `venv` and
`ensurepip`. Free-threaded, debug, ARM64 and 32-bit builds are outside
the verified range. The installer selects the newest compatible runtime
unless `OVERLAY_PYTHON` names one. It excludes a linked environment
entry, allows ordinary directories under aliased ancestors and reserves
a local setup lock. In a new environment, the bundled pip first installs
the hash-pinned wheels for pip 26.3.1 and setuptools 84.2.1. The new pip
installs the runtime with NumPy 2.4.6 for 3.11 and 2.5.5 for later versions.
It builds pure Python `chess` 1.11.2 with this setuptools backend. Only
use a trusted checkout, interpreter, package source and environment.
An offline package directory needs both [build](requirements-build.txt)
and [runtime](requirements.txt) inputs for the selected x64 interpreter.
Setup preserves `OVERLAY_PYTHON`, `PIP_NO_INDEX` and `PIP_FIND_LINKS`.
It removes inherited module paths, bytecode destinations and pip build
trackers from the setup process before invoking a build backend. All
three launchers ignore Python environment overrides, exclude user site
packages and disable bytecode writes.

The [five-version setup record](docs/evidence/source-setup.json) covers
Windows x64 Python 3.11.9, 3.12.10, 3.13.17, 3.14.10 and 3.15.2. The
two setup runs per version used offline local inputs, separate working
directories with Turkish characters, spaces, parentheses, `&` and `!`,
and an empty destination for each first installation. The test supplied
conflicting module, cache and build variables referring to a disposable
neighboring directory. No such directory was created. Logs and timing
include normal installation work and Windows file scanning. These are
source installations. Windows Installer requires separate verification.

A matching environment must report an empty offline installation plan
for both lists and pass `pip check` and imports. A successful dry run with
proposed changes is insufficient. Setup preserves an outdated environment in a
unique backup. A failed replacement attempts to restore the previous copy.
If a lock or interruption prevents recovery, keep every `.venv.backup-*`
and the setup log. Close the project processes that hold files, keep a copy
of the interrupted environment and use a fresh project directory to retry.
Only restore an identified original backup to its own path. Do not follow a
junction or copy a virtual environment between projects.

To reproduce one entry, start from a new trusted source copy in a disposable
folder. Check the exit code after each setup. The launchers also return a
nonzero exit code on failure.

```powershell
$env:OVERLAY_PYTHON = 'C:\Path To Python\python.exe'
$env:OVERLAY_NO_PAUSE = '1'
.\install.bat
if ($LASTEXITCODE) { throw 'Setup failed' }
.\install.bat
if ($LASTEXITCODE) { throw 'Repeat setup failed' }
.\.venv\Scripts\python.exe -VV
```

Then run the [offscreen suite](docs/testing.md). The
[Windows workflow](.github/workflows/windows.yml) checks each minor, repeat
setup, the selected interpreter and a verified Stockfish executable.
Hosted runs are independent of the local matrix. Native tests need an
isolated Windows desktop. On newer Python versions, `chess.engine` warns
about asyncio APIs scheduled for removal in 3.16. Recheck Qt, python-chess
and the full suite before extending support.

## 5. Further validation

Collect permission-cleared, labeled images of additional 2D sets. Keep
a separate set of previously unseen positions. Report placement errors,
false confirmations, rejections, prompts and recovery latency separately.
Measure display behavior with actual monitors and compare a profile of the
application with separate engine CPU, memory and process counts. Test
installation, repair and removal on disposable Windows systems. See the
[release gates](ROADMAP.md).

## 6. Authorship and dependencies

Stockfish supplies the search and engine scores. python-chess supplies
chess rules, PGN game trees, SVG artwork and UCI support. NumPy and OpenCV
process board imagery. PySide6 provides Qt. The application integrates
these parts, checks transitions, owns the study model and renders the
views. See [credits and distribution obligations](THIRD_PARTY_NOTICES.md).

When describing the work, distinguish personal implementation decisions,
coding-tool assistance and components inherited from contributors and
third-party projects.
