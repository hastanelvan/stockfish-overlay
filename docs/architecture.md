# Desktop architecture

## Decision 1 · Keep the Python application and an external UCI engine

**Accepted for the v1 candidate on 2026-12-25.** Keep standard CPython, Qt Widgets,
python-chess, NumPy and headless OpenCV on Windows x64. Use Stockfish as a separate
process. The desktop owns its input, history and settings. It sends positions and
bounded searches to a local executable. No account, server or global input hook
is part of this design.

The automatic window checks changed crops every 100 ms and attempts a new full
location about every 650 ms. On this [Windows host](benchmarks.md), the original
median 1080p full search took 695 ms. Native OpenCV masks, better voting and capped
parallelism brought this to 82 ms at the first checkpoint. At rc.3, a 1080p search
took 38.8 ms, a recheck of identical pixels 2.5 ms and feature extraction from
a 480 px board 9.2 ms. The [measurements](benchmarks.md#third-candidate--windows-x64--27-december-2026)
describe a specific fixture. Larger sources and simulations under load still warrant measurement.
The original Python path remains a tested compatibility reference.

| Option | Product fit and evidence | Cost and decision |
| --- | --- | --- |
| Python with native libraries | Existing five-interpreter setup, tested move stack, system text and keyboard controls, [Qt accessibility](https://doc.qt.io/qt-6/accessible.html), SVG rendering and offscreen tests. Measured Windows timings and memory are available. | Carry an embedded interpreter and audited native libraries for standalone delivery. Retain for v1. |
| Python with a Rust extension | [PyO3](https://pyo3.rs/latest/building-and-distribution.html) and [maturin](https://www.maturin.rs/distribution.html) could implement a measured hot loop. A contiguous read-only image buffer and a small result type could preserve the UI, chess and engine contracts. | Requires a native build, ownership and stride checks, ABI selection, Windows wheels and separate review. Moving a Python caller of an already native operation has no demonstrated payoff here. Defer. |
| Full Rust | Native startup, size and memory are hypotheses without a comparable executable. [OpenCV bindings](https://github.com/twistedfall/opencv-rust) still require compatible libraries. [Shakmaty](https://github.com/niklasf/shakmaty) is a candidate for legal state with its own licensing review. | Port accessibility, PGN, history, engine recovery, signed inputs, display selection and visual checks before parity. Carry a new dependency graph and installer. No full migration. |

### UI options considered for a native port

* [egui](https://github.com/emilk/egui) fits custom board painting. An immediate-mode
  application would need explicit repaint scheduling, focus traversal, text handling
  and [AccessKit](https://github.com/AccessKit/accesskit) semantics for board cells.
* [Slint](https://slint.dev/) offers declarative components and separation of logic
  from presentation. Check Windows screen-reader behavior, renderer choice, keyboard
  support, native dialogs and exact [license terms](https://slint.dev/pricing.html)
  against the release model before selecting it.
* [Tauri](https://v2.tauri.app/concept/architecture/) can use semantic web controls
  and a Rust backend. Its [Windows deployment](https://v2.tauri.app/distribute/windows-installer/)
  needs a WebView2 strategy on disconnected machines. A web UI also introduces a
  local IPC permission boundary and another rendering pipeline.

This decision uses an architectural comparison and real Python data. No Rust prototype
was timed. Rust 1.100.1 and Cargo were available. No Cargo package, toolchain change or
runtime dependency was introduced. Reopen the decision if representative profiles
show a persistent over-budget loop after isolating the engine and native libraries.
Compare the same labeled boards, source sizes, warm and first launches, p95 latency,
CPU time, handles, memory, false accepts, keyboard operation and artifact contents.
Require independent review and parity of the regression suite before replacing code.

## Boundaries

* `positions.py` validates complete orthodox positions and legal input. A valid diagram
  alone cannot prove a game's history. An available move stack must replay legally.
* `notation.py` validates a bounded [PGN](https://www.saremba.de/chessgml/standards/pgn/pgn-complete.htm)
  subset and translates game history sections into separate games. It checks every
  token because the installed chess reader accepts null moves and ignores some text.
  `study.py` keeps a game tree, a remembered sequence of branch indices and the
  current board with its legal stack. Following an existing line does not edit it.
  Playing beyond a recorded resignation or agreement creates a separate game.
  On a new mainline move or forced finish, refresh an existing `PlyCount`
  from the game-relative stack. Change an existing `unterminated` value
  to `normal` when a board result resolves the game. See PGN sections
  9.8.1 and 9.9.3. Leave absent tags, side variations, and recorded
  reasons such as time forfeiture alone.
* `study_files.py` verifies the serialized study or PGN can be parsed again before
  replacement. `storage.py` bounds UTF-8 reads and disables in-place write fallback.
  A versioned study contains standard game text, game and variation selection,
  cursor and orientation. It accepts no executable, plugin, network or file reference.
* `analysis.py` turns individual MultiPV records into immutable White-perspective
  evaluations, side-relative ranks and principal lines. For comparisons Study
  and automatic practice use a complete, scored sweep when available. A newer best move may
  first appear just as time expires. It remains unscored in the earlier snapshot
  unless the rules prove an immediate outcome. The manual overlay can
  show the newer partial sweep with the selected move. Each view uses a single
  depth. With no complete sweep, a bound or missing score retains its
  reported slot. Sort comparable scores from the mover's perspective,
  including draws established by the rules. A proven first-move mate
  outranks an unknown line. A mate in one for the mover must leave the
  opponent checkmated. A claimed mate at the root cannot have a legal
  continuation. An opponent's mate in one would require another ply.
* `engine.py` owns one UCI session at a time. A worker takes an independent board
  copy. Windows process creation, the UCI handshake and search startup precede
  the response timer. The protocol has separate handshake and startup timeouts.
  Once analysis starts, the worker and watchdog share a monotonic deadline
  of the search limit plus at most two seconds of response time. A shorter
  configured engine timeout reduces this allowance. Even a delayed watchdog
  cannot make a late move eligible for display. If a stop request fails to end
  the search within 650 ms, the watchdog closes the transport. Scheduling,
  process creation and cleanup can add wall time. The session retains its
  handle until the child exits. Presentation invalidates by worker identity
  and request generation, even when the same position recurs.
* `board_locator.py` votes on an image-relative grid, refits native boundaries and
  rejects competing candidates. `recognition.py` bounds recorded inputs and maps
  physical pixels to logical display coordinates. `board_visibility.py`
  tests checker colors, paired highlights, flat panels and unusual patches
  of color inside pieces. `tracker.py` and `piece_templates.py` own
  calibration, legal transitions and orientation. The tracker compares
  silhouettes and brightness, checks the distance to the next symbol and
  measures unexplained dark strokes against the references in the central
  half of each tile. These empirical thresholds can reject an unfamiliar
  theme. Repeating a damaged frame cannot add votes after rejection.
  A legal move alone cannot identify a promotion piece.
* `auto_app.py` selects an authorized display and orchestrates recognition. It owns
  the short-lived worker for each full scan. It rejects late generations and each
  crop must still belong to the selected display. `app.py` retains explicit manual
  input and the existing practice overlay. `game_history.py` saves confirmed SAN
  sections atomically. `i18n.py` renders English and Turkish messages in place.
* `install.py` controls source setup and rollback. `tools/stockfish_archive.py`
  checks the upstream archive and engine before test or packaging use.

## Study window

`study_app.py` coordinates a local document and the current presentation. The
starting board, position editor, move list and read-only principal variation
viewer never capture a display. A saved file carries game state. It cannot
select an engine. The window resolves unsaved changes before reading an input,
including when the user reopens the file they just saved. `study_import.py`
reads a complete document on a worker and owns its proposed diagrams. The
reader loads Qt Core without the drawing widgets. Vision modules load only
for images. A pending orientation hides the proposed board and disables
position edits. A known placement may remain visible with an unknown turn,
but cannot enter the study until validation. An invalid edit replaces the
old preview with an unavailable state. A close request abandons the result
before entering another dialog. `preferences.py` saves bounded presentation
and search limits atomically, without a program path.

`study_engine.py` validates the current generation and position before adopting
one immutable snapshot. A 125 ms delay coalesces rapid navigation. A missing
position, a pause or a close retires the child on a separate thread. Results
computed from the chess rules survive a late engine cleanup error. Selecting
an alternative line replays legal moves on a private copy.

Study and automatic practice subscribe to the UCI child's exit future
when displaying a result. The callback holds a weak reference and
queues delivery to the Qt thread. Both the identity of the peer
and the current view state must still match. Losing an idle engine
clears scores and moves and closes an open line preview. Retry starts
a fresh child. The separate one-shot manual tool intentionally closes
its child when the requested search ends.

`study_workspace.py` projects the snapshot into cards, controls and accessible
names. `board_view.py` draws the bar and arrows with shared logical coordinates
from `board_layout.py`. Flipping affects geometry only. Ranks favor the mover.
Every number uses White's perspective. In the evaluation bar, the White height
fraction for a centipawn score is `0.5 + 0.48 × tanh(cp / 400)`. Mate and
terminal wins fill the winning side. A draw splits the bar evenly. Unknown
scores clear the bar and show a dash. This visual scale has no statistical
calibration.

## Recognition contract

Study and calibration decode a single bounded, opaque raster. A static
PNG decoder can expose only the fallback picture of an animation.
Before decoding PNG, follow chunk boundaries to reject the
[animation header in PNG 3, section 11.3.6.1](https://www.w3.org/TR/png-3/). Use the
decoder's frame count for GIF and WebP. When opening a recording,
export the intended frame as a still first.

After explicit source and engine selection, automatic practice starts scanning.
On launch it can only do this with an opted-in, unpaused [startup record](../SECURITY.md).
Its [Windows decryption](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptunprotectdata),
unique display match and executable check must succeed. An ordinary path from
settings never suffices. Location needs two agreeing samples. An opening, a
unique valid placement or at least five consistent, recognizable corner rank
numbers can establish orientation. After initialization the tracker also tries
a flip against the known board and legal sequences. Last-move highlights may
only establish the turn for a source the user trusts. The automatic application
requires confirmation of unresolved turn, possible castling rights and legal
en passant opportunities. A diagram cannot reveal clocks or repetitions.
After **New game**, a unique opening move or pair already visible at
acquisition goes through the same two timer votes as a later move. A cold
starting layout can record the first two plies provisionally because
neither king nor rook can move that early. Analysis and writing those moves
to the log wait for the missing rights or a fresh-game declaration.
The user can correct the side and rights, supply a theme reference or use exact FEN.
The UI suspends engine presentation on the first mismatch. Legal changes require
two independently classified observations with matching piece identities.
The fresh crop after a locator result shares the same obstruction and
sequence checks with the timer. A locator preview may interrupt a streak,
discard a stale score or veto a move. Only the timer can contribute a vote
for a new move, flip or resumption. An unchanged preview leaves an active
search alone. Reimporting a bank with identical float32 glyphs retains
the last verified samples even when read back from disk.
Up to eight distinct consecutive readings retain their pieces and any
trusted marks in order, including across an interruption. A single
reading may rule out a proposed path but cannot supply another vote.
Each step can be flipped. A lifted source piece or another preview at
the promotion target can be compatible with the path. They do not
choose the promotion. A valid off-path diagram can require confirmation
even when it lies beyond the two-ply search. A critical ambiguity is
`e3 Nf6 e4` versus `e4 Nf6`. The final pixels can be identical while
the player to move differs.

When a conflict is established, matching pieces and a repeated bishop,
knight, king, queen or rook mark cannot restore the earlier rights.
An exact trusted mark for the verified pawn move can identify a
return within the same game. A pawn cannot repeat its move. Otherwise
read again and supply the known rights. A new section cannot recover
the missing history. An unobserved cycle with no conflicting evidence
remains indistinguishable from a pause.

An unchanged layout needs two consecutive clear frames to resume after a
mismatch. A repeated diagram reached by skipping a ply or after a gap can
also be backward navigation in a recording. The tracker checks prior
placements in the reversible portion of the move stack and at least the
last two plies. When it sees a possible rewind, it keeps the verified stack
until that diagram returns or the user confirms a fresh read. Uninterrupted
single-ply repetitions remain eligible for a draw. Visual input alone cannot
establish the true chronology of every edit. Prefer PGN for replay.
A loss of visibility clears transient evidence, preserves
the last verified position, and requires revalidation. No legal match or tied
sequences keep suggestions suspended. Explicit corrections create a history boundary.
A theme or orientation change alone never resets the move stack.

**Pause and presentation.** Pause retires the worker session and invalidates
detector and analysis generations. It keeps the tracker, stack, conflicts,
history, selected display and board window in memory. Resume checks the new
crop against this state. On Windows the app samples the [window at the board
center](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-windowfrompoint)
and its [top-level ancestor](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getancestor).
This is a veto on window changes. Tabs or two games in one window can look
identical. Use New game when changing games. The same source still needs two
timer observations.

Clean close can protect one 12-hour candidate using the existing Windows
settings mechanism. The display, window handle, process and thread must
match. A trusted reference fingerprint, history digest, replay of the last
SAN section and six-field FEN check guard the saved state. A confirmed
midgame without moves can resume from its position alone after the source
and fresh frames agree. No cached frames, scores or startup authorization
come from this record.

The overlay consumes one current worker snapshot after checking generation
and FEN. The turn filter controls candidates. With the bar enabled a new
search runs for either turn, with a neutral pending bar until a result
arrives. Its geometry is the board plus an optional side
strip inside the available screen area. The strip avoids the controls and
checks the window at its corners and center. Windows capture exclusion can
also omit the overlay from other recordings. A failure leaves text only.

**Interrupted corrections.** A manual read pauses appending to history
and snapshots the submitted turn, castling and en passant fields, including
blank values. A failed read of a recognizable layout binds any retry to
its symbols, orientation mode and trusted marks. If no usable frame arrived,
the last verified diagram is the only eligible target. A matching key
cannot authorize a move. The current frame must still pass visibility
and legality checks. Editing the fields after submission or switching
diagrams blocks the retry until the user confirms again. An unsuccessful
first read drops the preselection. Stopping an active session clears it.
Each usable crop checks the target, including locator previews and the
interval between attempts. After a conflict a blank reread cannot certify
the earlier stack and rights from the placement alone.

An accepted correction, conflicting evidence or a newly adopted board
ends the preceding section. A failed capture or invalid text alone
cannot commit a reset. A blank reread can resume the section only if
the tracker retains its original board object. History independently
checks the root, every move and the full current FEN including both
counters and the raw en passant target. Matching final diagrams alone
cannot establish repetition. Preserve the existing text and file until
another move is confirmed.

**Exposure and redraws.** For each occupied cell the tracker keeps a
22 × 22 gray sample and a 24 × 24 stroke estimate in memory, separate
from any saved calibration. It uses the median corner colors from both
square colors to check for a small shared change in each RGB channel.
The comparison excludes levels that clip in either frame. Distributed
changes, such as a horizontal stroke redrawn across both rooks, can
alter the light sum. A local patch can also change bright and dark areas
in opposite directions. Compare the strongest 5 × 5 change with the
whole square and with horizontal and vertical bands. These thresholds
come from controlled examples and cannot certify that a frame is clear.
A sharper view may replace an inferior first sample if both stroke errors
at least halve on the same layout. An automatic flip still needs two
observations. The visibility check alone never changes orientation.

Matching opening occupancy and repeated silhouettes only suggest a new theme.
Both sides can exchange their rooks and knights while leaving
every pawn in its original location. Tracking waits for a separate,
explicitly selected starting image. Offline Study offers a provisional preview
with a verification box that resets on edits. Neither path promotes inferred
or legacy caches. Supply a fresh standard reference in Settings → Images or
the tracking recovery panel. Both use the same bounded array format. The ZIP
comment records how the profile was created and provides no tamper protection.
An imported reference is checked against built-in pieces and the previous
explicit profile before replacing it atomically. When no independent reference
matches, a user can still mislabel a set by supplying the wrong board. Only
select a known standard opening. A saved profile contains small per-piece
features. It excludes the original image and its path.

For unfamiliar references, the preview asks which side is at the bottom.
Cancel is the default. Inverted brightness is unsupported. A mismatch with
the lighter White army stops calibration. The preview and the samples use
one decode. Older unmarked and development v1 profiles are ignored, since
only v2 requires this independent orientation check. If the wrong opening
was confirmed, select the correct image in Settings → Images and check
**Relearn a mislabeled set from scratch**. This one attempt ignores the saved
reference. Cancel or validation failure preserves the previous file.

The locator sees only the selected source. Its short-lived image and cached digest
remain in process memory. It writes no capture file. Full scans are asynchronous,
so the status is sampled and a changed source may take a polling interval to detect.
Display permissions, system scaling, other windows and human interpretation of
hidden state still require independent review.

## File and frame checks

`content_digest.py` uses SHA-256 for two distinct purposes. The engine
worker reads the pinned engine in 256 KiB blocks and compares it
with the expected digest before launch. The locator checks every byte
of the contiguous frame along with shape, type and prior region before
reusing a detection. Any native error aborts the operation. An incomplete
file check cannot start a new engine. A failed lookup cannot return
an earlier frame's cached result.

Source runs use `hashlib`. The standalone layout uses
[Windows CNG](https://learn.microsoft.com/en-us/windows/win32/seccng/cng-algorithm-pseudo-handles)
with a fresh hash handle on each call. Read-only frames and frames above
the Windows length limit use Python's built-in SHA-256. Keeping these
decisions in one helper lets the engine stay independent of image tools.
See the [provider measurements](benchmarks.md#engine-file-and-frame-verification).
