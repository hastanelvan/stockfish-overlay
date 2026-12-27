# Engineering log

This file preserves the chronological findings and superseded results.
Each entry refers to the code and test inputs available at that point.
Read the [current checkpoint](development-status.md) before continuing.

## Phase 0 · 2026-12-25

Local branch `feature/v0.2.0-quality` started at `a38983f` (v0.1.0-beta.3). Commit
`9c77c7f` preserves the owner's 14 tracked changes and previously untracked roadmap.
No prior staged changes or stashes were present. The owner backup in
`%LOCALAPPDATA%\StockfishOverlay\checkpoints\20261225-094217` matched the base, status,
binary diff and roadmap. SHA-256 of the diff starts with `d88643271db6ece1` and the
roadmap with `cf950997e9ed30fe`. A reverse check succeeded without applying anything.
All 29 source and asset files were also copied and hashed separately.

Raw local evidence is under `%LOCALAPPDATA%\Temp\sfo-v1-944164b8` for this run. This is a
temporary location. The checkout is under OneDrive. Output, build environments and fixtures
use separate folders to reduce lock contention. A sync client can still deny a rename on
an open file. Preserve the old file and report the failure. Never operate on a different
project's environment or a live desktop for testing.

| Windows x64 CPython 3.15.2 · Qt offscreen · Stockfish 19 | Passed | Failed | Skipped | Seconds | Evidence |
| --- | ---: | ---: | ---: | ---: | --- |
| beta.3 from Git archive | 51 | 0 | 0 | 44.934 | `beta3-tests.log` |
| Preserved working tree | 65 | 0 | 1 | 51.587 | `owner-tests.log` |

The directory-symlink test requires a Windows privilege unavailable here. Junctions, including
a dangling target and a parent alias, ran. Stockfish archive SHA-256 matched the CI pin and
the upstream release metadata. Only the named engine member was extracted for testing.
The existing environment has chess 1.11.2, NumPy 2.5.5, opencv-python-headless 4.14.0.94,
PySide6 Essentials and shiboken6 6.12.1. These results cover synthetic fixtures and offscreen
event delivery. No interactive use, clean system install or hosted run is implied.

The preserved snapshot already fixes section boundaries for changed rights and hidden
corrections, tied promotion sequences, failed initial capture, detector close waits, manual
quit fallback and several environment alias cases. See the [original evidence](../ROADMAP.md#phase-1-validation).

### Audit register at intake

| Severity and category | Reproduction or inspection | Acceptance |
| --- | --- | --- |
| High · confirmed chess defect | Partial FEN, duplicate rights and zero fullmove normalized silently. A missing king reached fake UCI. | Standard six-field import, structurally valid board and bounded counters before analysis. |
| High · confirmed engine defect | A later PV without a score inherited the previous move's +0.90. A bound hid a subsequent exact score. | Scores and moves come from the same record. Keep depth, side, terminal state and practice choice explicit. |
| High · confirmed lifecycle defect | New engine path or failed search left the old manual result. Late suggestions replaced a hidden-board warning. Stop retained a child engine. | Invalidate stale success and failure, cancel work and prove process exit. |
| High · confirmed vision defect | Covering e2 for six ticks erased a pawn. Flipping after a double push lost legal en passant. Flipping after fivefold repetition lost the draw. | Suspend on obstruction. Preserve the full position over visual changes. |
| High · confirmed recognition defect | Two boards returned an arbitrary location. A flipped start was legal backwards. A covered king was learned as a new piece. | Reject competing boards and unknown direction. Protect theme integrity. |
| Medium · confirmed recovery defect | A four-pixel shift left the old crop at confidence 1. A truncated theme archive raised BadZipFile. | Refit drift and tolerate corrupt caches. |
| High · potential installer/security defect | Discovery can probe a linked environment before the later install check. Dependency ranges permit unaudited versions. | Exercise checks before probing and verify inputs through installation and recovery. |
| Medium · architectural weakness | UI owns parsing, engine policy, presentation and capture timing. | Unit-test independent state, engine, and recognition contracts. |
| Medium · performance risk | Repeated color masks, grid fitting and square features process large images. | Profile comparable workloads before optimization. |
| High · licensing gap | MIT project sources import GPL chess. Qt binaries and piece artwork add obligations. | Verify license texts, attribution and corresponding source for actual contents before publishing. |
| High · missing features | No internal playable study board, PGN workflow, evaluation bar, scored rank markers or self-contained delivery. | Gates 8–13 in the roadmap. |
| Medium · documentation | Historical checks cover older artifacts. | Publish precise current scope, verification and unresolved risks locally. |

Independent reproductions are in `vision-audit-bb51b5` and `lifecycle-audit-cd2512`.
Next work starts with state validation and engine lifecycle, followed by recognition recovery
and the study board. Native desktop, clean Windows, hosted CI and full-duration soak remain open.

## Phase 1 · Chess and UCI

The first program checkpoint after `9c77c7f` adds standard FEN validation, legal move
input, a separate UCI worker, per-record analysis, deadlines, cancellation, stale-result
guards and retry. The last complete search depth is retained when it includes the selected
move. The practice recommendation and objective ranks are distinct. A first regression
run reproduced 17 assertion failures. Recorded UCI cases exposed score inheritance,
mixed depths, missing cancellation and delayed quit. Incomplete engine sweeps caused a
real Stockfish test failure during coverage. After the fix 90 searches at three strengths
and three time limits each returned three legal choices at one depth and the child exited 0.

The Windows 3.15.2 coverage rerun passed 84 tests with one privilege skip (64.894 s,
85% branch-inclusive across the measured modules). A startup timeout also produced a
ResourceWarning. The handshake now waits for child termination before closing the loop.
The repeated seven-process trace showed no remaining children or ResourceWarning and
all 41 targeted tests passed in 27.734 s. Python 3.15 still warns about two deprecated
asyncio APIs inside chess 1.11.2. Python 3.16 is outside the supported matrix.

Evidence includes `repro2-position.log`, `repro-uci.log`, `real-uci-sweeps.log`,
`engine-sweeps2.log`, `phase1-engine2.log`, `resources-1.log`, `resources-2.log`,
`engine-confirm.log` and `bench-owner.json`. The independent installer review confirmed
pre-check probing of linked environment and Scripts entries, and duplicated aliases
(`installer-review-83574439`). The chess and engine checkpoint is `fe7e98d`.

## Phases 1 and 12 · Source installer

Preflight checks now precede discovery and bootstrap. Environment identity is checked
before replacement and cleanup. Source inputs have hashes and the chess build backend is
pinned. A first hardening run exposed a batch expansion error for missing directories.
After correction 16 installer tests passed, with the directory-symlink privilege skip,
in 36.722 s. Four archive tests passed and the actual Stockfish 19 archive and executable
digests were verified. The workflow keeps the original five jobs and read-only permissions.

Signed x64 CPython 3.11.9, 3.12.10, 3.13.17, 3.14.10 and 3.15.2 each installed twice from a
verified local package directory with no package index. Separate Unicode paths included
spaces, parentheses, an ampersand and an exclamation mark. Every second run reused its
environment, and interpreter and imports matched. NumPy was 2.4.6 on 3.11 and 2.5.5
elsewhere. Historical interpreter patches are compatibility fixtures, not runtime advice.
Raw logs are `installer-repro.log`, `installer-harden{1,2}.log`, `verify-archive.log`,
`downloads.log` and `matrix1/install-*.log`. Full suite matrix and clean-machine distribution
remain separate gates. Next work covers orientation, obstruction and recovery.

## Phases 2–5 · Recognition and performance

The source installer checkpoint is `10d0b71`. The next checkpoint locates and refits
boards across resolutions. Selecting an authorized display with an engine starts
tracking. Ambiguous or obscured positions suspend suggestions, preserve history and
require stable verification. An explicit correction begins a new history section.
Automatic orientation uses the opening, legal evidence or a uniquely plausible
highlight. A midgame picture still leaves rights, counters and history uncertain.
Manual orientation, turn, castling and reference controls remain available.

Reproductions include reversed starting positions on reread, stale DPI geometry and
incorrectly labeled raster inputs. The final targeted run passed 67 tests in 15.819 s.
The synthetic matrix went from 50 to 72 completed sequences out of 72. All 288 moves
matched on retest and none of seven negative images was accepted. See the measured
costs, limitations and raw samples in [benchmarks](benchmarks.md). Raw local logs
include `auto-resync-repro.log`, `recorded-repro.log`, `recorded2.log`,
`vision-check3.log` (explicit reset regression), `vision-check4.log` and
`masks-soft.log`. Offscreen validation includes negative display origins and
simulated disconnection. Physical monitor and genuine recorded-game checks are open.

The recognition checkpoint is `731d983`. Independent re-review exposed SAN/UCI
ambiguity and unscored engine ranking. The first regression run had seven failures
and one error. `22e447e` distinguishes bishop SAN from coordinates, rejects nonstandard
castling aliases and illegal stacks, stops variations at forced draws, preserves
partial MultiPV ranks, and handles cancellation before or during startup. Shutdown
keeps its child handle until confirmed exit. Offscreen close tests wait for an
actual search. 58 targeted tests passed in 21.119 s. See `phase1-lifecycle-cd2512-0735`,
`engine-review-red.log` and `engine-review-fix3.log`.

Follow-up review in `vision-retest-b61327` found out-of-bounds grab attempts when a
display moved, a missed board near a source edge, ambiguous last-move marks, a
covered singleton learned as a new theme, invisible PNG content and an aligned
obstruction. Switching piece references also erased a draw. Revalidation now gates
each crop, rejects competing boards at both edges and preserves the stack across a
theme switch. Last-move marks require explicit source trust to infer a turn or en
passant. They no longer establish orientation. The follow-up passed 78 targeted
tests in 16.268 s and repeated 72/72 synthetic sequences and 7/7 negative rejections
(`vision-review1.log`, `vision-grid4.json`). Architecture, study, distribution,
licensing and clean-machine acceptance remain open.

## Phases 6, 7 and 11 · Architecture and offline documents

Commit `7ee615d` is the reviewed vision follow-up. The three-cycle offscreen stability
pilot ran for 20.713 seconds with no remaining children. A longer run on an immutable
archive of that commit began at 07:46:44 UTC on 2026-12-25. It targets 81,000 seconds,
with one game per minute. Evidence is `soak-7ee615d/measurements.jsonl` and
`soak-7ee615d.log`. It cannot establish 24 hours or cover subsequently added features.

The [architecture decision](architecture.md) retains Python and Qt. The offline
model supports legal variations, navigation, six-field FEN, multiple games, recorded
SAN histories, comments, annotations and atomic session files. The initial library
probe in `pgn-probes.log` reproduced silent token drops, null moves and incorrect
numbering. Independent review in `study-domain-cd2512-0753` found three valid-looking
saves that failed to reopen. Normalized header, variation and move number limits now
agree with the reader. Serialization is checked before replacing a saved document.
False SAN captures and engine continuations beyond a forced outcome are rejected.
44 focused tests passed in 0.930 s with 96% branch-inclusive coverage over seven
domain and persistence modules (`study-cov3.log`, `study-cov3-report.txt`).
The offscreen board, native verification, packaging and release gates remain open.

## Phases 8–11 · Local study board

Commit `85cf94f` is the document model baseline. The new `run_study.bat` window
adds a legal board, English and Turkish controls, keyboard and pointer input,
two themes, FEN, history and game files, reference examples, an optional
evaluation bar, ranked candidates and a read-only principal variation viewer.
One engine produces the complete White-perspective display. A custom engine
selection lasts only for the current study process. The existing practice
launchers remain available.

Independent review evidence is in `study-qt-cd2512-0822` and
`study-review-35b0ec`. Saving while reopening the same document previously
loaded stale bytes. Close during a read could prompt twice or adopt cancelled
content. An obsolete cleanup error could replace a checkmate result. Those
interleavings have regression tests. Escaped header tooltips and scrollable
plain annotations keep PGN text out of rich UI markup and within the sidebar.
Review also exposed an exchanged back rank mistaken for a new theme and
overlapping promotion indicators. Automatic learning now requires matching
opposite-color silhouettes. A newly learned set in an image requires review.
The label placement tests protect shifted arrowheads. All 240 targeted marker
layouts passed the independent geometry probe (`marker-check2/report.log`).

The [study image retest](benchmarks.md#offscreen-study-board) recovered 40
unique orientations and ten orientation prompts, with 30/30 negative
rejections. The prior 72-sequence matrix again recognized 288/288 transitions
(`vision-grid5.json`). Offscreen widget images are in `studio06`. The first
full run exposed a missing import in the practice status message
(`studio-all1.log`). After correction, 180 passed and one symlink-privilege test
was skipped in 73.397 s on Windows x64 Python 3.15.2 with Stockfish 19. Overall
branch-inclusive coverage was 90% rounded across 27 modules
(`studio-all2.log`, `studio-all2-report.txt`). This count includes the installer
module at 55%, with child-process execution outside the coverage sampler.
Ruff passed on the 16 new UI, test and render files. The wider lint pass,
dependency review, desktop packaging, five-version retest and final QA remain.

## Phase 12 · Local executable selection and font sources

The study milestone is `e16040a`. Reproduction in `saved-engine1.log` showed
that choosing a practice source could run an executable from mutable settings.
The previous path now only seeds the explicit local file picker. The three windows
recognize the packaged Stockfish path and keep its pinned hash on reselection.
The offscreen fallback also trusted an environment-supplied Windows directory
(`font-probe1.log`). It now queries Windows directly and excludes reparse points.
Qt 6.12.1 remains affected by [CVE-2026-124650](https://www.qt.io/blog/security-advisory-cve-2026-124650-qt).
We restrict loaded fonts and require a patched Qt or a documented residual-risk
decision before release. The OSV query returned no IDs for 12 Python package/version
pairs. Its scope excludes some bundled native components. Evidence is in
`upstream/osv-{query,response}.json`, `selection-guard1.log` (92 passed)
and `font-guard1.log` (57 passed, overlapping suites). No desktop install was run.

## Phases 1, 9, 11, 14 · Independent chess review

Review at `532ce60` found two histories that failed to reopen after a reread
lost a fivefold repetition or a halfmove clock, an impossible en passant
predecessor, impossible material, ambiguous duplicate variations and adjacent
numeric result tokens. See `fidelity-532ce60-0913`, `chess-review-red1.log`
and `chess-review-added1.log`. The corrected writer preserves the verified
stack, checks both plies and starts a new section only for compatible fresh
evidence. It preserves literal FEN targets. The historical interval test now
uses a playable rook position with the same text assertion. Its original
bare-kings case checks that a post-draw move cannot alter memory or disk.

The text and image paths now share material checks. The selected RAV survives
backtracking through identical moves. A terminal first ply overrides an
inconsistent engine estimate before ranking. Under
[FIDE articles 5.2.2 and 9.6](https://handbook.fide.com/chapter/E012023),
the app handles automatic draws, distinguishes claims and proves a narrow
class of locked king-and-pawn positions dead. A separate exhaustive test
visited 1,152 reachable states of one wall. General dead positions and
historical reachability of arbitrary diagrams remain outside this proof.

Offscreen Windows x64 Python 3.15.2 runs passed 118 tests
(`chess-review-green2.log`) and 48 with the additional graph and ranking cases
(`chess-wall-enumeration1.log`). Coverage of seven domain and persistence
modules reached 96% including branches in 98 tests (`chess-cov4`).
These suites overlap. Packaging and final full-suite evidence follow separately.

## Phases 12–14 · Portable build tooling

The chess milestone is `ee74f63`. The [offline Windows builder](windows.md)
locks 23 inputs by hash. The MSVC/NMake build excludes Intel IPP and FFmpeg
after independent redistribution review. Early builds exposed missing math
constants, an omitted DLPack header and eleven embedded private paths.
Two clean builds (`ocv8`, `ocv9-Temiz ikinci`) produced identical 6,505,984-byte
modules with SHA-256 `1cfd8f3e357f6f61e866c6937b220ee2fb6ab846b4d582d6d3b7ac8ae43b6e74`.
Keep the optional type-stub warning in the compile logs. The reduced
module matched the 72-sequence corpus (288 moves, seven negatives) and
the study-widget corpus (40 unique, ten prompts, 30 rejected negatives).
See `lean-8-vision-first.json` and `lean-8-study-first.json`.

The initial launcher left both diagnostic children alive briefly after an
induced parent exit. With the private Windows job, neither was alive after
100 ms (`launcher-abort01.log`, `launcher-control03.log`). The offscreen
stage verified 334 files before and after a real depth-10 engine diagnostic
(`stage4.log`). The first source selection test rejected the extensionless
license. The corrected run passed 25 packaging tests in 0.141 s
(`windows-stage-test3.log`). Distribution rights, signing, native desktop
and clean-system installation remain open. No executable was published.

Two offscreen stability runs remain in progress in separate private copies.
`soak-7ee615d/measurements.jsonl` covers synthetic tracking for a planned
22 h 30 min. `study-soak-ee74f63/measurements.jsonl` covers the embedded
study sample for a planned 20 h 30 min. Neither constitutes a 24-hour test
or a test of any later revision.

## Phase 13 · Independent review of the first standalone sample

At `bdd9e00`, a clean checkout build and a separate rebuild from its source
companion produced identical ZIP checksums (`bdd9e00-01/review.json` and the
Unicode-path sibling). **Superseded sample**. Review found an undeclared
dependency on the host's Concurrency Runtime, a partial cache file on disk
failure and missing CPython notices. See `portable-review-0e9d3a7b`,
`dep-red1.log` and `msvc-redist-1.log`.

The repaired build selects a matched hash-pinned VC145 runtime family from
the installed build tools and drops Tcl's unused libtommath. All six DLLs
had valid Authenticode signatures here. The embedded workload confirmed
all six load from the package itself. DUMPBIN found no unresolved ordinary
or delayed dependencies across 71 native files (`stage5/checks/imports.json`,
`stage5/checks/embedded.log`). CPython HACL* and macholib notices were
verified. Cache publication is exclusive and follows synchronization and
verification. Thirty tests passed in 0.313 s (`windows-stage-test4.log`).
The independent reviewer reran the six cache tests and confirmed the previous
payload fails the new import check. Clean-host, signing, Qt source match
and distribution rights remain open.

## Phase 13 · Windows Installer

`4ec95d9` is the verified portable input for **superseded** installer
prototypes. The first two file-only MSI builds had identical digests. A
reviewer verified extracted files and found eleven defective table variants
that escaped the first audit. Microsoft SDK 10.0.26100.0 validation of a
copy identified 22 errors and 670 warnings, including missing error and
files-in-use UI. The installed SDK supplied a signed cabinet. A private
registration-free IValidate host ran its ICE checks with UI disabled.
The first console attempt lacked registered COM. A sandboxed run had
100 service-access errors and was discarded as a validation result. See
`ice-01` through `ice-03` and `msi-independent-ffc4c191`.

Revised `msi-03` validated 334/334 files, 27 populated tables, 46 file
versions, 288 file hashes and 81 empty-directory removal rules. The reviewer
confirmed rejection of all eleven mutations. `ice-04` completed 104 checks
with zero errors, 334 per-user ICE91 and six advertising ICE84 warnings.
See `read-msi03` and `msi-recheck-5d2f00c0`. Later changes rejected three
special folder aliases and the old source archive missing the MSI recipes
(`msi-unpaired-old.log`). Both tools import without site packages. All 44
packaging tests passed in 2.614 s (`msi-pack3.log`).

Rebuild all three artifacts from one revision. Test the [disposable guest
checklist](windows.md#disposable-windows-acceptance) before any delivery.
There is no observed Windows installation, repair, removal or upgrade here.

## Phase 14 · Study result boundary

`a313307` paired a 221-file source companion with its 334-file portable
tree. Both installer tools ran from the companion under CPython 3.11
with site packages disabled. All 334 MSI members matched, including
46 versioned files. See `a313307-01/review.json`, `a313307-msi/installer.json`
and `a313307-read/verified.json`. These are interim packaging results.

A direct study controller request bypassed worker validation for positions
reporting forced outcomes. Extra material, a nonzero halfmove clock after
a double push and a null-move history each produced a false draw. Study
now verifies the diagram and the supporting history before publishing a
terminal snapshot. Diagram-only exploration still classifies hypothetical
continuations of a dead position. One early fix broke that exhaustive test.
The unchanged test and new regressions passed in the 79-test retest
(`study-inconsistent-red.log`, `study-inconsistent-green.log` and
`study-inconsistent-green2.log`, 4.704 s for the final run).

### Source setup recovery

Closing the log pipe just after rename left the old environment in a
backup. A disposable environment created with `--system-site-packages`
was also accepted for verification. Both are reproduced in
`install-print-failure-red.log` and `installer-inherited-1.log`. Moved
the rename into the recovery block. Require one explicit isolated
`pyvenv.cfg` for reuse. Bootstrap with the standard library only.
An inherited fixture was refused before probing while the isolated 3.11
environment proceeded to the probe (`installer-inherited-post.log`).
`installer-after1.log` recorded 27 passes and one symlink privilege
skip in 27.764 s. Coverage of `install.py` reached 95% with branches.
The test directory uses only synthetic dependencies and private environments.

### Search output, cleanup and recorded evidence

`4c5f9f2` includes the source setup repair. An independent review found
mixed MultiPV sweeps, an omitted mating bestmove, a lost reference after
manual shutdown timeouts, cancellation during snapshot creation and a
detached illegal history. See `uci-fidelity-a313307-1021`,
`uci-iteration-red.log`, `manual-ownership-red.log` and
`invalid-prefix-red.log`. The shutdown failure is a simulated loss of
ownership. A live leak was not demonstrated.

The engine now breaks sweeps at invalid rank-one records, includes proven
mate, checks cancellation before displaying output and retains one-shot
sessions until exit. A manual retry uses the shared asynchronous closer.
On 90 new Stockfish 19 searches at ten positions, three time limits and
three strengths, 81 returned three scored lines and nine returned the
single legal move. All PVs replayed and the engine exited zero
(`case-sweep-1.log`). The independent reviewer rechecked all five fixes,
including a second close timeout, then found a normalized castling field
could hide a malformed root in incremental validation. Raw root checks
now precede prefix reuse. `history-uci-covered.log` recorded 140 passes in
19.037 s and 96% branch-inclusive coverage over analysis, engine, game
history, notation, positions, study and study engine. See also
`uci-review-4c5f9f2-1038` and `initial-rights-cache-red.log`.

### Depth cutoff and process measurements

The [measurements](benchmarks.md#offline-study--windows-x64--2026-12-25)
cover six fresh study processes at `ee8e496` and a separate engine check.
In `rank-check01.log` a new best move at depth 13 left two lines despite a
complete prior depth. The trace in `depth-diagnostic1.log` reproduced the
cutoff. Study now uses the last fully comparable set and practice preserves
the latest choice. The recorded failure in `sicilian-red.log` passed along
with 61 related tests in 22.333 s. See `sicilian-green.log` and
[90 post-fix searches](evidence/engine-sweeps.json). `study-perf-source01.log`
retains the failed instrumentation attempt. `study-perf-source02` contains
the six verified trials. Neither run measured a physical desktop.

### Qt provenance

`ab5ffdd` contains the ranked study fallback and its benchmarks.
[Windows SDK comparison](windows.md#optional-qt-verification) at this
checkpoint verified 33 publisher signatures and 13 pairs of signed
content. The 20 wheel files match the interim portable payload. All
24,392 inventoried source files outside 49 documented metadata
differences matched directly or with Windows line endings. The three
synthetic audit controls passed. Local evidence is in `qt-sdk-audit2`,
`qt-inventory-tests1.log`, `qt-sdk-lock-evidence.log` and
[qt-sdk.json](evidence/qt-sdk.json). Qt Base, SVG and Image Formats have
stronger provenance. The Qt advisory, binding build inputs and actual
distribution rights remain open.
The overlapping package suite passed all 47 checks in 1.475 s
(`qt-coverage-close.log`). No package was installed.

### Visibility and recovery

At `c602be6` a covered frame could vote for a legal move. Of 120
[interruption sequences](benchmarks.md#obstruction-and-recovery), 37
advanced under cover and 20 could not calibrate. Both the development
wheel and reduced OpenCV now pass all 120. Each observation has to pass
the same grid, visibility and piece checks. Both builds also reproduced
72 tracking cases, 288 moves, seven negative controls, 40 uniquely
oriented study images, ten orientation prompts and 30 rejections.
Focused offscreen verification passed 75 tests, 91% branch-inclusive
coverage across five vision modules (`vision-confirm1.log`,
`vision-confirm1-report.txt`, `lean-8-*-occluded.log`). The independent
reviewer's JPEG and badge regressions are covered. A separate false
opening learned from symmetric rook and knight exchanges can contaminate
future imports. Isolate provisional profiles before accepting the UI.

### Reference integrity and offline calibration

`4177fba` contains the two-observation visibility check. On that revision,
a legal 24-ply sequence with both pairs of rooks and knights exchanged
silently became a new game, including castling rights. Tracking now holds
unfamiliar pieces for a deliberate reference. Study requires checking the
image after any edit. Both applications ignore inferred caches, keep previous
history and can import an explicit starting image in either orientation.
The Images settings page works without capture. Both entry points check the
previous profile before replacing it. An unrecognized set still depends on
an accurate user-supplied opening.

The independent audit reproduced the problem and verified both orientations,
cache isolation, cancellation, JPEG quality 83 and a four-ply resumption with
en passant (`vision-trust-review-6625f5`). It also identified a second explicit
import that overwrote a correct profile. The regression failed in both
orientations (`reference-override-red.log`). After correction, 105 checks
passed with 90% branch-inclusive coverage of nine modules
(`theme-override-final1.log`). The follow-up focus test and 55 overlapping
checks passed after repeated scans stopped hiding the active button
(`focus-theme-red1.log`, `theme-focus-final2.log`). The first combined command
also misspelled the language test module. Corrected runs include `test_language`.
The calibration controls were rendered offscreen at four scales from 100%
through 200% (`ui-calibration*`). Native interaction remains pending.
Investigate dark notifications that resemble the underlying ink and compact
labels covering part of a bishop in the 960 × 458 study view.

### Orientation of an unfamiliar reference

`018e5b3` fixed stale cache reuse. The independent reviewer then
demonstrated that brightness alone could turn 1. Nf3 d5 into 1. e4 Nc6
if the custom White artwork was darker. The local reproducer failed in
both orientations (`inverse-red1.log`). An unfamiliar explicit import now
needs a one-time bottom-side confirmation on the actual crop. A conflict
with the supported lighter White convention fails closed. Settings also
offers deliberate recalibration for a mislabeled reference. The new marker
ignores earlier implicit and development v1 caches. See
[recognition](architecture.md#recognition-contract) for the limits.
110 tests passed at 90% branch-inclusive coverage across ten modules
(`theme-choices1.log`). After a failing v1 profile probe, 36 related
checks passed, including cancellation by Return and recovery without
rereading replaced pixels (`legacy-theme-v1-red.log`,
`orientation-provenance2.log`, `ui-side150/reference-side.png`).
Dark notification and compact layout probes continue.

### Notification recovery and timing

`a56e436` contains the reference-side guard. A separate reviewer probe
showed a dark circular badge could pass for a piece. Five affected piece
types failed the local control (`dark-badge-red.log`). In a new 120-case
matrix, 50 moves were confirmed while obstructed. Seven existing tests
caught sparse endgame regressions in the first correction
(`dark-badge1.log`). The retest passed all 95 focused checks, both
120-sequence obstruction matrices, all 288 moves in 72 location cases,
seven negative controls and the 80 study images with unchanged prompt
counts (`dark-badge2.log`, `badges2.json`, `visibility-extra2.json`,
`vision-badges2.json`, `study-badge2.json`). The smaller OpenCV build
also passed the new 120-case matrix. See the
[cost and raw timings](benchmarks.md#cost-of-the-visibility-checks).
The three slow UCI responses did not recur over 80 traced searches.
Next measure whether the foreground medians and color reductions can
be consolidated without changing a feature or a recognition decision.

### Batched features

`6294d3c` was archived as `ink-controlled`. Batched edge samples,
RGB reductions and the area precheck produced byte-identical arrays
or identical rejections in all 436 comparisons. The first alternating
timing experiment included repeated template construction. With identical
prepared banks, every one of 40 pairs was faster for each workload.
[Raw data and caveats](benchmarks.md#batching-square-samples) accompany
the original and corrected timings. Local scripts are preserved in
`ink-diagnostic-scripts`. All 111 focused tests passed, with 92% over
five modules including branches (`edge-median-coverage1.log`).
The compact candidate layout and final package checks remain.

### Compact board and move selection

`593c143` obscured the Italian study pieces at short heights and covered
four arrow endpoints in a long-score stress run. The first layout trial
still obscured seven endpoints. Prioritizing endpoints over distance,
using space on open files and trimming padding resolved all seven.
Selecting a piece clears study arrows until deselection, with no change
to the bar or side panel. All 34 board and study UI tests passed
(`label-final1-green.log`). The [paired checks](benchmarks.md#candidate-labels-on-compact-boards)
matched every input before comparison. Raw files use `labels-eval-*.json`.
Offscreen grids are in `label-grid1`. Long labels on small boards can still
cover pieces. Check the height of the position and line dialogs next.

### Position confirmation and short displays

Six failing subcases in `short-screen-red2.log` reproduced stale previews
and dialog sizes larger than a simulated 770 × 440 client area. A shared
display constraint and a pending state keep controls accessible in both
languages. Invalid edits hide the old position. The reader no longer imports
widgets or SVG rendering (`import-boundary-after.log`). All 36 focused UI
tests passed. The wider run exposed a separate outdated shutdown fixture
(`short-dialogs-all1.log`). See `short-dialogs-green1` for offscreen examples.
Native frame and accessibility checks still require a dedicated desktop.

The GUI smoke test waited eight seconds for a search on an unknown
synthetic set. A probe confirmed `CONFIRM` and zero starts. The test
now checks that refusal, supplies a separate flipped reference and
drives an observed tick before closing during real analysis. Both
shutdown paths still require a joined worker, a child exit code of
zero and no stale overlay. All 95 checks in the expanded run passed
(`smoke-trust-red1.log`, `short-dialogs-all2.log`). Independent review
uses the immutable `3849e29` runtime snapshot in `acceptance-3849`.

### Static checks and lifecycle fixtures

Ruff reported 68 findings. Local import order, adjacent-coordinate iteration,
test formatting and the explicit offscreen guard now pass without exclusions.
`quality-ast1.log` compares the syntax before and after cleanup. The three
optional Windows QA wheels passed an offline pip hash check. Of 89 checks,
85 passed, one required symlink privilege and three used uncalibrated
synthetic pieces. An explicitly tagged opposite-side reference now exercises
the intended worker states. All 24 focused checks passed on retry
(`quality-regress1.log`, `quality-regress2.log`). A full matrix remains.
Independent review confirmed the root validation fix and identified incomplete
score ordering, false rewinds and obstructed underpromotions for correction.

### Partial engine scores

Independent review at `3849e29` found that an absent third score let
an automatic draw outrank a known advantage. Another probe produced an
impossible terminal result from a playable root. All 22 failing subcases
were reproduced. Exact scores sort in their available slots, a proven
first-move mate retains priority and a contradictory mate-zero row
cannot certify a sweep. The selected practice move keeps its own score.
All 76 focused checks passed (`partial-score-red1.log`,
`partial-score-green1.log`). Next address ambiguous replay history.

### Recorded-game rewinds

The independent reviewer saved a fabricated `2. Ng1 Ng8` after rewinding
`1. Nf3 Nf6`. Four cycles reached a false fivefold draw. Four navigation
regressions failed and two additional tests caught premature recovery after
one clear sample. The tracker now detects prior placements after gaps,
skipped pairs and contradictory intermediate frames. The UI suspends until
two clear observations or an explicit correction. All 107 focused checks
passed, including genuine single-ply repetitions, flipped rewinds, stored
history and ordinary two-ply catch-up (`navigation-red1.log`,
`resume-red1.log`, `navigation-green2.log`). Check obstructed piece identities
next. Original evidence is in `vision-check-3849-09158378`.

### Obstructed promotions and clean rooks

An independent capture-free test produced a saved `1...b1=N` for a bishop.
The new tests reproduced 21 failing subcases across import, history, two
orientations, compressed or repeated icons and unobstructed rooks. Thin
matching strokes on a different square can now corroborate a rook's flat
interior. The classifier checks the separation of competing scores and
the central pattern of dark strokes. Trial one still confirmed 22 covered
white pieces. Both directions of the added white-rook regression failed
before the final adjustment. All 139 focused checks and all 320
[promotion scenarios](benchmarks.md#promotions-under-cover) passed.
The 271 px compressed sage example still needs a better source image.
Raw logs include `piece-identity-red1.log`, `promotion-white-red2.log`,
`piece-identity-cross3.log` and `promotions-identity3.json`.
Review the final tracker independently and repeat the release checks
against the selected source and embedded runtime.

### Rapid backward navigation

On `8dbae60` the Windows 3.15.2 offscreen run recorded 319 passes, a
directory-symlink privilege skip and 92.95% combined branch and statement
coverage over 28 runtime modules (`all-8dba.log`). The reviewer verified
the earlier fixes but reproduced a spurious `2...Nb8` during rapid
backward steps. The tracker discarded one-frame votes and forgot that
they showed earlier positions. It now records a possible rewind across
interruption, obstruction, a replacement vote and a single returning
frame. The last verified board still needs two clear samples. Five red
subcases and a normal short forward sequence were exercised. All 98
focused checks passed (`brief-frames-red2.log`, `brief-frames-green1.log`).
A jump that looks exactly like a legal single move with no conflicting
observation can remain indistinguishable. Next check marks near the edge
of very similar custom pieces. See `vision-recheck-8dba-488e1334`.

### Fine details on custom pieces

The geometric promotion dot changed a draw to a rook ending and wrote
the wrong move to disk. The two added tests reproduced 13 failures
(`custom-dot-red1.log`). Close symbol scores now require local outline
agreement. All 144 focused tests passed (`custom-dot-cross1.log`).
The [edge test](benchmarks.md#similar-custom-pieces) went from 28 to
176 correct recovery scenarios, including 64 previously incorrect
promotion identities. The full cross-version and packaging runs remain.

### Immediate mate reports

Review at `46d9bfd` verified partial ordering, invalid roots, terminal
draws and a saved branch with en passant, castling and underpromotion.
A deliberately malformed peer reported mate in one for e4 from the
starting position. Nine failing subcases were reproduced. The score
collector now verifies immediate mate from the mover's perspective
before accepting a complete sweep. The opposite perspective and actual
mate remain covered. All 98 focused tests passed (`mate-one-red1.log`,
`mate-one-green1.log`). No such defect was observed in Stockfish itself.

### Documentation and reproducible checks

The [study example](evidence/study-preview.json) used the actual engine at
depth 16. An offscreen render of the Qt widgets at `8dbae60` recorded 44
PNG files across 100%, 125%, 150% and 200% scaling. Selected views received
visual review, including both orientations, themes, languages and dialogs.
The review included all three examples linked in the README. The private
records are `screenshot-review1.json` and `screenshot-input-check1.log`.
Native desktop validation remains open.

The release notes, technical notes, English and Turkish guide, security
policy and contributor guide now describe the candidate. GitHub private
reporting was disabled at the read-only check. The five-minor workflow adds
lint on 3.15 only. The isolated equivalent using the cached pinned wheels
passed locally (`ci-qa-1.log`). Of 107 local links across 13 Markdown files,
none were unresolved (`docs-links1.log`). PowerShell parsed 13 examples
and workflow blocks. No hosted run or change to repository settings occurred.
Next verify domain edge cases and seal a candidate for the complete matrix.

### Pawn origins

FEN and PGN accepted impossible 32-piece diagrams that practice rejected.
Both paths accepted a doubled pawn with no opposing piece missing. The
shared check now constrains starting files, captures, ranks and the last
double push. The initial four tests produced 24 failing subcases
(`pawn-red1.log`). The five focused tests include 1,760 comparisons with
an independent enumeration. All 115 affected checks passed
(`pawn-cross2.log`). All 5,660 seeded legal positions remained valid.
The [paired comparison](benchmarks.md#pawn-validation) measures an extra
11.7 microseconds per position overall. Historical reachability remains
outside the validation contract.

### Independent rechecks and image diagnostics

The two independent rechecks matched `23070d2` for the runtime files.
The vision reviewer verified four rapid rewind cycles, six marked
promotions, clean recovery and both pawn controls
(`vision-check-46d9-b168eaa8`). The rules reviewer verified underpromotion
mate versus stalemate, both score perspectives, 16 promotion branches
after en passant, study round trips and four hidden Qt cases
(`review-study-23070d2-1325`). No live data or native desktop was used.

A remaining image diagnostic attributed a mark on g8 to b1 or f1 from
the final failed orientation or theme. Four failing subcases reproduced
this. An uncertain candidate now gives a general recovery message in
both languages. A specific orientation and single set retain the square.
All 114 affected tests passed (`unclear-red1.log`, `unclear-green1.log`).
Five fresh offline source installations and five reuse attempts passed
with the earlier setup inputs (`matrix2`). The two oldest Python versions
brought older pip from ensurepip. Review those advisories before sealing.

### Source installer and project isolation

The expanded [OSV check](evidence/osv-pip-review.json) covers 14 pairs.
Six distinct advisories matched pip 24.0 and 25.0.1. The source setup
pins pip 26.3.1 and setuptools 84.2.1 before building chess. The bootstrap
still requires trusted inputs. The reviewer confirmed the two wheels
and tested the backend independently (`pip-review-a9da4209`).

An offline dry run reported a planned upgrade from 24.0 while setup
claimed the environment matched (`pip-reuse-red1.log`). The check now
requires a supported report with an empty plan for both pin files.
A Python 3.11.9 rehearsal forced an unavailable package, restored all
five recorded hashes, upgraded to 26.3.1 with a preserved backup and
reused the result (`prep-pip-upgrade1/stages.txt`). A PowerShell
harness initially misbound a log argument. Verification resumed from
the intact rollback before proceeding.

An independent fixture saw a synthetic foreign module directory and
46 cache files. Both practice launcher tests also picked up a foreign
cache prefix. The setup process now clears those paths and inherited
pip build controls. The launchers align with Study's isolation flags.
Ten failing installer checks, two failing launcher subcases and three
additional configuration failures preceded the fixes. The final focused
suite had 44 passes and one directory-symlink privilege skip
(`setup-env-green1.log`). Repeat the five local source installs before
sealing the standalone build.

### Candidate validation and search deadlines

The five source installations and second runs passed with the new pins
([setup record](evidence/source-setup.json)). On `2ee7548`, CPython
3.11–3.14 each ran 334 tests with 333 passes and one directory symlink
privilege skip. Python 3.15.2 had 332 passes, the same skip and one
failure. A stalled fixture exceeded the six-second assertion at
6.668619 s (`matrix-2ee7548/windows-3.15.log`). Eight instrumented
repeats at that revision took 3.17–3.47 s for that stage with no child
left over (`stall-budget1`). The original wall-time outlier lacks
per-stage timings and remains unattributed.

The superseded `2ee7548` packages reproduced byte for byte. Independent
file checks found all 335 portable files in the MSI and verified the
263-file source inventory (`accept-2ee7548-09f61960`). Recorded synthetic
workloads ran with the extracted interpreter (`deployment-fixtures1`).
These artifacts and their endurance runs predate the deadline fix.

Separately, a deterministic delayed watchdog accepted a 2.35 s reply
despite a 2.1 s window (`stall-review-2ee7548-1358`). Four regressions
failed before the fix (`analysis-deadline-red.log`). The worker now
enforces an absolute response deadline and accounts for elapsed stop
time. An independent review checked 17 schedules including exact-cutoff
and cancellation cases (`deadline-review-2ee7548-1404`). Startup,
readiness and best-move stalls must each reach the intended command
and meet the unchanged six-second assertion. The 64 focused tests passed
in 14.617 s (`analysis-deadline-confirm1.log`). Repeat qualification on
the new revision. The OS can still delay process creation.

Eight instrumented repeats of the three-stall test passed on `3344154`,
but the first watchdog stop preceded the intended 1,100 ms by up to
8.032 ms on four trials (`stall-budget2`). A simulated early Windows
tick reproduced it (`analysis-early-red.log`). Both waits now recheck
the monotonic deadline. The eight follow-up trials stopped at
1,101–1,116 ms and closed at 1,752–1,766 ms (`stall-budget3`).
All 65 focused tests passed in 14.549 s. The independent reviewer
verified 17 simulated schedules with early returns, including immediate
cancellation and completion without closing a reusable engine
(`earlywait-review-3344154-1410`). These are local measurements on the
test peer. A signaled event interrupts either wait immediately.

## 27 December · Reconcile the interrupted Windows workloads

The [watchdog trials](evidence/uci-watch-windows.json) and the five
`matrix-6ab0bd0` logs cover the deadline fix. CPython 3.11 through 3.15
each ran 340 tests with 339 passes and one Windows directory symlink
privilege skip. In order, elapsed times were 88.134, 82.621, 82.642,
81.999 and 80.263 seconds. `coverage-6ab0bd0.json` recorded 5,327/5,621
lines and 1,514/1,728 branches. The same revision's independently
reproduced private ZIPs and MSI passed file checks (`compare-6ab0bd0`,
`privacy-6ab0bd0` and `delta-6ab0bd0-0f4dd02c`). Neither these results
nor the MSI's 341 validator warnings cover an actual installation.

The [earlier stability records](evidence/interrupted-runs.json) have
discontinuities. Four processes exited zero despite a final interval
exceeding 88,800 seconds between samples. Tracking at `2ee7548` failed
while waiting for 2.Nf3 after 33 complete cycles. That log has a
1,453.734-second gap. All five logged zero children after close. These
records establish neither uninterrupted service nor the cause of the gap.
Both drivers now sample the event loop every two seconds and fail on any
interval above 15 seconds. Four clock tests passed. Short offscreen driver
checks completed three cycles each (`clock-valid-study1` and
`clock-valid-track1`). Private driver copies with a 1,453.734-second clock
offset failed as intended and closed with zero children (`clock-injected1`).
The operating system clock and power settings were untouched.

## 27 December · Practice continuity and engine retirement

Independent review reproduced a pre-pause vote combining with one
new frame, stale queued suggestions and an unintended `Ng8` on disk
after rewinding a recording. During a rapid restart a failed child
exit wait could strand analysis while the status promised new lines
(`gap-uci-review-6ab0bd0-0048`). Six regression cases failed before
the change (`capture-gap-red.log`). Follow-up review
(`gap-uci-recheck-0057`) and three further failures in
`capture-gap-red2.log` covered manual rights, late presentation
and an ignored close.

Two seconds between 100 ms capture ticks now invalidates pending
engine and locator results, clears votes and requires fresh location
and position checks. A move verified by two frames before a delayed
delivery stays with its history. Read again keeps the user's corrections
through reacquisition. A failed child exit retains its handle and retry
until release. Stop and close enter the same paused state. The 107
focused tests passed in 35.169 seconds (`tracking-retest2.log`).
These were simulated timing and offscreen checks, including the local
UCI fixtures. Actual suspend and resume remain a native acceptance item.

## 27 December · Reference safety on light and resampled boards

Thirty initial subcases failed in `calibrate-public-red1.log`. Light
interiors disappeared on pale squares, and a decorated queen could differ
in brightness from its own pawns. In both orientations the new extractor
uses enclosed pixels with a dark outline, omits grid borders and samples
inside resampled square edges. Atypical kings and queens need matching
outline and army evidence. Two independently labeled opening screenshots
rejected at `6ab0bd0` calibrated with explicit confirmation (`learn2-05`).

Independent review found a grid flood and a new fallback path that let
a marked queen replace a good profile or an exchanged back rank be
certified as the opening. The initial repair missed a gray piece set
and same-palette badges (`vision-calibration-6ab0-73aa7969`,
`vision-review-bfe4-22aedcea`). The reference read now preserves
recognition evidence across the entire decision, checks known partial
sets for contradictory placements, and looks for local outline changes
and unexpected ink on unique pieces. An unfamiliar piece with artwork
indistinguishable from an obstruction still needs a clear reference and
human confirmation. FEN remains the reliable fallback.

The 137 focused tests passed in 23.026 seconds (`crown-green5.log`).
An intermediate sweep rejected 288 marked references (`crown-sweep1`).
In another sweep 40 of 160 generated interruption cases initially failed
before the first move because empty squares on a 271-pixel board looked
occupied. After correcting the edge sampling, all 160 cases recovered
(`crown-vis1.json`, `crown-vis2.json`). These diagnostic workloads use
synthetic inputs. Recheck the final packaged code separately.

### 27 December · alignment after explicit calibration

A single saved scale could reject a clear board after a one-pixel shift
(`grid-align-red2`, `grid-diagonal-red1`). The tracker now checks whether
at least two thirds of well-separated glyphs support the same translation.
It tests a single correction of at most one processed pixel per axis.
Every occupied square and symbol must agree before and after correction.
The corrected frame must also pass the existing visibility and detail
checks, improve most pieces and at least halve aggregate error. Sparse
positions, small images and uncertain identities cannot use this fallback.

Independent review reproduced an unsafe acceptance with a shifted badge
on the black king (`vision-align-c6ee-03653f55`, `grid-king-red1`).
The tracker now rejects localized ink changes even when the whole grid
fits better. Eight alignment tests cover both orientations, interruptions,
isolated changes, ambiguity and history. The broader vision and recovery
run passed 167 tests (`review-vision-full.log`). All 320 shifted cases
and 160 pale-piece cases passed (`shift-cover3.json`, `crown-vis3.json`).
Very small marks or overlays that reproduce a piece's actual appearance
can still be indistinguishable from the underlying diagram.

### 27 December · competing boards in one image

The original scan selected the larger of two diagrams in a published
ChessX still. It marked 48 of 66 synthetic inset cases ambiguous
(`dual-before1.json`). Fractional tile pitch, inset probes and strict
native validation recovered all 66. Independent review then reproduced
a more serious regression with similar grid pitches. The first repair
could follow a flipped comparison diagram and record its e4 after the
original opening moved elsewhere in the same source
(`vision-locator-c6ee-12113e68/relocate-checked.log`). A spatial split
alone missed four of 96 more closely spaced pairs (`adjacent-check1`).

The locator now checks the whole frame, then fits any remaining tile
centres independently of the first grid. It reserves palette space for
colours at sharp boundaries, which prevents a smooth background from
crowding out small diagrams. The 36 focused tests passed. The 27
diagnostic layouts and 96 adjacent pairs all signalled ambiguity
(`adjacent-check3`, `grid-adjacent-green1`). The 72 single-board
cases and all 288 moves passed with zero false accepts on seven negatives
(`grid-mixed-vision2`). Only the multiple-board outcome changed among
22 external inputs (`external-placement3`). The [reproduction commands](benchmarks.md#reproduction)
include `registration_matrix.py` for the synthetic sweeps. Always select
one clear diagram. Unknown designs or small secondary diagrams may
still evade detection.

### 27 December · offscreen benchmark process ownership

The first packaged Study benchmark on `51330ea` exited 1 at sample zero.
Keep `study-performance-51330ea/sample-0/run.log`. A diagnostic replay
showed Windows had started a separate console host for the benchmark
child. That process and the expected engine persisted through four
observations. The failed attempt left no running engine at the verified
benchmark path. The [Windows process flags](https://learn.microsoft.com/en-us/windows/console/creation-of-a-console)
allow the benchmark to run without allocating a console.

The driver now detaches the sample with explicit input and output handles.
It still checks the engine PID, requires exactly one child, waits for
shutdown, checks exit 0 and requires zero children afterward. The timeout
includes the requested idle interval so a long valid sample gets the full
startup and shutdown budget. A forced timeout would remain a failure and
require separate cleanup verification. Production engine flags are unchanged.

Both new regression tests failed before repair. The unmodified process
reported console code page 857 and the old deadline was shorter than the
maximum valid workload. Both tests then passed on each interpreter from
3.11 to 3.15 (`benchmark-children-5`). Four diagnostic runs and six
measurement runs each observed just the expected engine and a clean exit.
Independent review confirmed the attribution (`study-child-diagnostics-01`
and `-02`). Use the corrected driver with the frozen application. The
companion at `51330ea` still contains the earlier measurement tool.

### 27 December · Child ownership during endurance measurements

Two four-second probes reproduced a gap in the measurement drivers.
Returning a different child ID in Study or a second child in tracking
still allowed exit zero. The observations were simulated. Neither
experiment established an application leak. The first tracking probe
also observed a child from startup, so the comparison runs
used the base interpreter directly with the same private dependencies.

Both drivers now sample the one child whose PID matches the engine
transport. The same two injected faults each produced an error and
zero children at close. Both normal controls completed one cycle and
closed with zero children. Six driver unit tests passed on Python 3.15.
See `child-evidence-before`, `child-evidence-before-02`,
`child-evidence-after` and `child-pid-suite.log`. The active endurance
runs at `51330ea` keep their original driver and evidence scope.

### 27 December · Last-move evidence after an interruption

Independent review identified two legal returns to the same placement.
In eight trials with two piece sets and both orientations, an identical
layout retained the old turn, rights or expired en passant target.
The offscreen Practice window also submitted a stale position after
an obscured knight cycle had made a double push look recent. See
`trusted-return-before`, `trusted-return-no-assumptions` and `ep-ui-before`.

With the opt-in setting enabled, either frame's plausible last-move
marks can now veto an inferred transition. A mismatch hides suggestions
until the verified board and marks return or a deliberate read starts
a new section. Fading ink cannot erase a contradiction. Highlights
identify endpoints only. An early fix rejected rook and queen promotions
and was corrected before this checkpoint. Unmarked returns to the same
layout still have no observable chronology.

The pre-fix checks and intermediate failures are in `trusted-regression-before`,
`trusted-promotions-regression` and `trusted-extended-01`. The latter
requested a nonexistent language test module. A sandbox cleanup error
in `trusted-language-01` was followed by three passes. The combined
`trusted-final-focus-01` run passed all 85 tests on Python 3.15.2.

### 27 December · Confirm en passant when the legal moves depend on it

After `5r2/3p4/8/2k1P3/4K3/r7/8/8 b - - 0 1` and `d5`, White has
just one legal move, `exd6` en passant. The unmarked diagram used to
announce game over. Continuous tracking and the trusted mark were
correct. Practice now pauses if an unknown double push could change
the legal moves. Both languages offer the target square or `-`.
The existing predecessor check excludes impossible double pushes.

Review found that a second gap could erase contrary marks and that
corrections could persist into another diagram. Five tests reproduced
eight failing cases. Keep conflicting evidence independently of the
two-frame counter, with a bound of eight distinct marked observations
before requiring confirmation. Keep pending answers across a flip of
the same diagram. Clear them on a changed layout or a stop, including
a late answer to a prompt whose fields were initially empty.

The `ep-regression-before`, `ep-review-issues-01` and `ep-late-before`
logs preserve failures. Python 3.15.2 passed 135 focused tests after
review corrections. The later prompt fix passed 54 affected tests and
the domain suite passed 14. These are overlapping checks. In
`ep-rights-generated-01`, 40 seeded games and 2,000 plies yielded
6,069 candidate double pushes. All 349 actual legal en passant
opportunities were offered. Each of the 680 plausible targets had a
legal predecessor and capture. The unit suite retains a smaller seeded
version of that experiment. The sealed build predates the change.

### 27 December · Consistent child counts

Independent review of `68ce01c` found that the endurance drivers counted
children twice. A simulated second enumeration could see two children
in a Study sample already marked as having exactly one. Both drivers now
record the same observation that was checked against the UCI process.
The two normal four-second controls finished with one verified child per
active sample and none at close. See `roster-consistency-before`,
`roster-consistency-after` and the seven passing checks in `roster-checked.log`.

### 27 December · Windows diagnostic and benchmark cleanup

In `qa-owned-timeout-01` the driver timed out after 2.32 seconds. Its
test worker still completed at 4.79 seconds. Both the packaged diagnostic
and the Study benchmark now launch with a private
[Windows job](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)
assigned [at creation](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-updateprocthreadattribute).
Only the two standard stream handles cross that boundary. A timeout
terminates the private job. A successful parent with a surviving
worker is a failed check.

The first controls found four instances of a locked file for about
three milliseconds after the job reported zero active members. Waiting
on handles verified against the job released all four files on the
first attempt. See `job-drain-controls-01` and `-02`. Independent
review also identified a late child during termination and a lost
native error on a failed wait. Both reproduced in `job-race-evidence-01`.
A changed cumulative membership now makes cleanup unverified.

Python 3.15.2 passed 34 targeted checks in `winjob-parent-control-03`.
Ruff passed on the six changed files. Three samples of the sealed
`51330ea` application completed with the updated supervisor in
`job-verified-study-01`. This was a cleanup check under compiler load.
Keep the dedicated timing series for performance comparisons.

### 27 December · Private native build trials

The portable, source and MSI receipts for `51330ea` still describe the
unchanged originals. A separate Qt runtime trial applied the five production
changes from [Qt's advisory for CVE-2026-124650](https://www.qt.io/blog/security-advisory-cve-2026-124650-qt).
The pinned diff was checked before application and in reverse. No advisory
test fonts were opened. Compiled QtBase with DirectWrite and accessibility,
SVG and WebP support, Shiboken and the Core, Gui, Widgets and Svg bindings.
Stockfish remained separate. None of the 26 selected files contained a
detected private user or build path. Receipt `qt-pilot-runtime-01.json` has
SHA-256 `55f707c5dd4014f888f43a5fafa01bf536e997674bdcad227d93aa085513512e`.

An isolated copy of the older application with those files passed dependency
inspection of all 71 native images and the embedded, launcher and argument
checks in `q2-py-verify-01`. The pilot loaded six app-local Microsoft
libraries, recognized a Black-bottom image and returned three candidates at
depth ten in the recorded Italian Game. These checks cover offscreen use
only. The experimental combination is unsuitable for distribution.

Reproduction notes for the new source recipe

* Qt's build helpers and the bundled Clang parser interpreted some Unicode
  directory names differently. Use a new, private, short ASCII **build**
  directory. Continue testing the finished app with Unicode paths and spaces.
  The first ACL probe expected a literal user SID. Windows also uses the
  [Owner Rights SID](https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/manage/understand-security-identifiers).
  A single empty private directory may remain from that failed probe. The
  parent disallows enumeration and subsequent probes record names first.
* The generator's Clang 20 parser failed at `qplugin.h` with SDK `offsetof`.
  Selecting the SDK builtin for the parser fixed both constant expressions.
  PySide's type generator expects its sibling named `shiboken6`. Restoring
  this layout let all four type generators complete. See
  `q2-py-compile-01` through `-03`.
* Checkpoint `b07d4b3` permits up to three hours in a low-priority compiler
  job. Other jobs still have a one-hour ceiling. Ten checks passed. CMake
  left a child at the original diagnostic cutoff during a bootstrap probe.
  Release configuration probes eliminated the failure in subsequent trials.
  The exact child in that first failed run was not identified.
* [CMake 4.5.2's Ninja generator](https://github.com/Kitware/CMake/blob/v4.5.2/Source/cmNinjaTargetGenerator.cxx#L885-L900)
  can emit a blank path before `RC` when the short path lookup fails.
  Confirmed `RC1107` in `recipe-first-build`. Supplying the verified
  absolute scanner in 30 local generated rules made that same resource
  compile in `resource-scanner-test-01`. The recipe rejects a different
  tool or a digest mismatch. Eight source and build plan tests passed.

### 27 December · NumPy compiler and runtime mismatch

Independent review verified the two imports of the private Microsoft DLL
from NumPy 2.5.5. Its version is 14.40.33810.0. Both extensions use toolset
14.44. The packaged version falls outside the
[Microsoft compatibility guidance](https://learn.microsoft.com/en-us/cpp/porting/binary-compat-2015-2017)
and [14.40 servicing ended on 13 January 2026](https://learn.microsoft.com/en-us/lifecycle/faq/visual-c-faq).
This establishes a support and distribution concern. No crash or specific
vulnerability was demonstrated. The exact source of that renamed runtime
and permission to redistribute it are unverified. The review receipt is
`numpy-redistribution-fe79aef9/review.md`, SHA-256
`53a0c4d87036442a3a65b779722ee496f2956731fe415b7a3a7383b68dd3c02b`.
Evaluate a clean NumPy source build and measure recognition performance.
Keep the wheel and original signed files unchanged.

### 27 December · Private native source recipes

Checkpoint `f5e2c1e` fixes the native inputs before extraction, rechecks
them before recording any result and limits staging to the reviewed
CMake operations. Independent review prompted reproductions of a changed
manifest during the build and an unrelated file write in a synthetic
install script. The corrected guard accepted the expected 1,211 targets
in 164 real scripts (`qt-real-guards-04`). The first recipe controls
ran 31 tests. The old `recipe-first-retry` compile failed when PySide
tried to read a sibling called `shiboken6` during type generation.
The corrected recipe uses that exact directory. Of the failed trial's
outputs 24 were unambiguous and matched the earlier Qt pilot. No complete
build is credited for that run.

NumPy 2.5.5 built with MSVC 14.52, Cython 3.3.2 and its vendored Meson
1.12.1 using the [internal BLAS and LAPACK fallback](https://numpy.org/doc/stable/building/blas_lapack.html).
The first independent recipe produced the pilot's same 165 runtime
files. In `num-pe-compare-01`, all 13 extension modules used the
ordinary CRT names where required. None imported the private alias.
The paired runtime pilot checked 68 native images and both offscreen
launch modes with the earlier application. Retain compiler diagnostics,
including LAPACK conversions and unsigned negation in random generators.
See `numerics-clean-01.json`, `num-embedded-01` and `num-normalized-diff-01`.
These checks cover a pilot, separate from the archived Windows package.

### 27 December · Study, analysis and credits

* Independent review identified two UI defects reproduced with widget-only
  Qt events. Dragging after an automatic draw left a piece selected.
  Rewinding with the move list focused left the last move active on Enter,
  for games beginning with either side. `296d73f` clears the selection,
  resets activation to the first playable move, announces board orientation,
  names missing scores and distinguishes the line selector from its count.
  `terminal-drag-01` and `moves-rewind-before` preserve the failures.
  An initial command named a nonexistent test module. The corrected
  `study-interaction-03` ran 57 tests with no failures or skips.
* `5467048` checks an immediate mating reply against its UCI score. A
  fabricated line after 1.f3 e5 paired 2.g4 Qh4# with +1.4. The mirror
  and a truncated false mate after 1.e4 also passed the previous score
  check. Contradictions can no longer replace an earlier complete sweep.
  Only a missing or illegal reply with a negative mate-in-one claim needs
  an extra search of the opponent's legal replies. The ranking fixture
  uses the proven 1.e4 f6 2.d4 g5 3.Qh5# continuation. The old impossible
  claim after 1.e4 Nc6 now has its own negative control. The 48 tests in
  `mate-final-engine-01` passed, including real offline Stockfish.
* `a105778` includes additional PySide, Khronos and NumPy notices identified
  by read-only review. NumPy's LAPACK-lite uses routines from
  [libf2c](https://netlib.org/f2c/). The upstream ZIP SHA-256 is
  `cc84253b47b5c036aa1d529332a6c218a39ff71c76974296262b03776f822695`.
  Only the notice was retained. The emitted bytes have SHA-256
  `44561c447e91203ddc747beeca5cc2794d95ee982c17c578670e4f0408bc3904`.
  The source trial produced 20 documents (`notice-all-01`). Five notice
  tests passed after checking LF normalization. No wider distribution
  permission follows from these checks.

### 27 December · Candidate labels and build identity

* At `67e0e2f` a compact three-promotion display covered the king.
  Two additional tests had seven failing assertions across cases
  (`label-specific-baseline01`). Reviewed both twelve-case offscreen grids
  in `label-rc2-before.png` and `label-rc2-corrected.png`. After `7c6222a`
  42 focused UI tests passed. The [paired measurements](benchmarks.md#protecting-kings-and-reducing-layout-cost)
  reproduce zero contacts with kings in both sweeps. The first comparison
  script mixed lists and tuples. Correcting that comparison in `labels-abba-02`
  verified identical inputs before counting differences. `4d46212` adds
  the deterministic randomized layout workload. Its 10,800 labels had
  zero contacts with the center region of a king, 99 centers covered on
  other pieces, and 135 distant labels (`labels-cli-random-check`).
* A synthetic input-lock change after extraction replaced the SHA-256
  recorded for OpenCV (`vision-build-synthetic-drift-01`). `a92012e`
  retains both the source and CMake identities, checks the lock before
  building and again before the receipt, and bounds both child process
  trees. The first bounded CMake configuration left a Microsoft debug
  symbol server running in the private job (`ocv10-identify`). Release
  mode probes eliminated it. `ocv11` produced the same reviewed 6,505,984
  byte extension and receipt SHA-256
  `81c530ea762ecf949bfc093984aacbb33a8e0bafc6874c995cbe08d42c6de2ab`.
  The 73 checks in `rt-ocv-three` passed, including compiler timeout,
  manifest drift, receipt and source comparison cases.

### 27 December · Native runtime and scoring comparison

* The independent `numerics-clean-01` and `numerics-clean-02` builds
  reproduced the same receipt covering 165 files with internal BLAS and
  LAPACK. The [paired NumPy and scoring measurements](benchmarks.md#native-numpy-and-piece-scoring)
  explain the trade-offs. The profiler in `numpy-profile-01` showed a
  faster two-channel multiply and repeated template reductions. Neither
  numerical version changes the selected engine or the UCI budget.
* At `a6e1bdb`, template weighting retains double precision until the
  float32 output and shares norms and column ranges across observations.
  Read-only review found uninitialized data for unexpected three-channel
  features and rounding changes on strided input in the first prototype.
  Both reproduced in `scores-extra-red`. Shape checks and preserving the
  stacking order resolved them. The reviewer matched all 11 layouts
  against `a92012e`. Passing a missing frame after a piece-set change
  previously returned the old bank's cached scores
  (`costs-invalid-switch-01`). The tracker now rejects the missing frame.
  `scores-rc2-target` passed all 84 tests. The input seed in
  `score-control-rc2` was 441212. After all corrections
  `score-checked-rc2c` reproduced the score and brightness digest
  `de7dfd30157d757287d283b2e5aff1e13902131e96ccb5cc2b5704be39028762`.

### 27 December · Recorded diagrams and portable QA

* The same double-push example that had exposed a false mate in Practice
  still opened as checkmate in the Study image editor. `study-ep-before-01`
  reproduced it for both armies and orientations. `0a43292` requires the
  user to choose an available target or confirm that the right expired.
  Explicit FEN imports retain their stated field. In the offscreen PNG
  workflow, selecting the Black-bottom view, choosing d6 by keyboard and
  accepting by keyboard kept e5d6 as the only legal reply.
* Independent review found an incompatible hidden en passant target
  surviving a turn change. `ep-hidden-push-01` reproduced it with a6.
  The first correction cleared a compatible e3 as well. Existing tests
  in both languages caught it. Only incompatible targets now clear.
  Two early checks also exposed a mock binding error and a test that
  expected the unfamiliar-piece checkbox on an ordinary diagram.
  A separate test retains both controls and the original size assertions.
  It caught a 39 px editor in Turkish. The final layout reclaims blank
  error space. `study-ep-complete-04` passed all 120 tests.
  `ep-visible-*` checked 72 layouts in both languages on a 770 × 440
  logical window at 100%, 150% and 200% software scaling, with a minimum
  editor height of 48. Inspected selected offscreen renders.
* The portable endurance entry point in `10bb304` checks the requested
  revision and payload inventory, runs packaged application modules and
  checks their paths. `pilot-rc2-stability-01` used the patched numerical
  pilot with application revision `51330ea`. Tracking and Study each
  completed two short cycles and exited zero. `pilot-rc2-negative-01`
  rejected a mismatched inventory before creating a run directory.
  `endurance-receipts-01` passed 19 tests. These trials validate the
  instrumentation only. `desktop-prerequisites-rc2.json` found none of
  the checked guest launchers on PATH. No isolated interactive setup
  or exclusive reservation was established.

## 27 December · Worker lifetime, measurements and rc.2 inputs

* The original Windows verification flags rejected an endurance-length
  deadline (`job-eligibility-01`). `b0d6b2e` allows at most 86,700 seconds
  for a detached, below-normal-priority process with offscreen Qt. Ordinary
  build and diagnostic limits are unchanged. The real process test uses
  the long deadline for a short probe. It supplies no elapsed soak time.
* In `timer-heap-01` each new timed connection retained approximately
  45 bytes. A run of 2,000 short waits ended at 98,613 traced bytes
  with the original timing pattern and 824 with a single timer. The
  zero-delay control remained at 824. `slot-heap-01` separately made
  5,000 unstarted threads, posted deletion and processed deferred
  deletions in each process. Connecting each thread to its own native
  deletion method left 285,665 traced bytes versus 824 without that
  connection. Explicit disconnection still left 285,616 bytes.
* In `27755d9` the GUI completion slot verifies its sender, clears only
  its own pending detection and posts deletion. The independent review
  checked thread affinity, pause, close and stale notifications. Against
  the earlier handler a simulated late signal released the wrong worker.
  Three real synthetic detections delivered after a stop each destroyed
  their worker exactly once. `detector-teardown-green-01` passed 38 tests.
* `b44c52d` reuses one Qt event loop per endurance driver, reports private
  memory and fails on late observations. A simulated result at 3.25 s
  was previously accepted against a 2 s limit. The pump tests included
  early quit, nested waits and a late poll. See the
  [allocation evidence](evidence/binding-allocations.json) for short,
  externally instrumented pilot runs on application `51330ea` with the
  patched native runtime. Both arms used periodic garbage collection and
  Python tracing. The second arm used the reusable timer before the
  final deadline check. The application's original detector was present
  in both arms.

| Comparable interval | Original traced growth | Reusable timer | Original private growth | Reusable timer |
| --- | ---: | ---: | ---: | ---: |
| Study cycles 20–180 | 235,336 B | 39,474 B | 6,717,440 B | 5,713,920 B |
| Tracking cycles 20–100 | 455,254 B | 40,561 B | 22,798,336 B | 23,142,400 B |

  Tracked Python object counts were flat at these endpoints. These
  measurements isolate a driver cost. Process memory still grew.
  Retain both the short trials and the longer uninstrumented records
  before drawing any conclusion about native memory.

* `a2ef2f5` makes an alternate name for the same packaged executable
  retain its canonical path and hash. `same-pin-red-01` rejected a
  deliberately wrong fixture at the canonical path but returned a
  command for its hard link. The first worker-only correction missed a
  changed alias between restarts. Review identified that case and
  `pin-restart-red-01` reproduced it. The selected object now retains
  the canonical path. A custom selection that later refers to the
  package is rejected pending reselection. No modified fixture was
  executed. The two focused suites passed 44 and 37 tests respectively
  at their recorded stages, with overlapping coverage.
* `aaf5f3c` locks 20 upstream roles, filenames and hashes, the selected
  Stockfish sources, normalized project contents and revision. Early
  tests accepted missing project files and a changed source role.
  `diagnostic-source-early-01` reached a mocked diagnostic after the
  entry point changed. The corrected staging guard stopped it before
  launch. Independent review also confirmed the source digest changed
  for all 60 single-field mutations.
* Two Qt builds from clean directories agreed on all 26 files and
  receipt `6ab0685d1aa2c031ea0e513eece0647a8a1a398f035e539461b899334dd6b0f1`.
  The 165 NumPy files and all 26 Qt files match the reviewed pilot.
  The OpenCV compiler now checks the 29 NumPy include files identified
  by the reviewer. The `ocv12` build matched the previous binary. Its
  revised receipt includes the include-tree digest and matched the
  independently calculated expected value. `staging-preview-rcb` matched
  the 266 non-project files and examined 68 native modules. It did not
  launch anything. The focused suite `rc2-compiled-approval-01` passed
  90 tests. This staging evidence precedes the sealed archive checks.
* The first deterministic locator ordering resolved eight input
  permutations that had produced different group orderings and two
  different size subsets. Independent review then identified two
  false accepts with 12 distracting sizes and two chessboards, with
  and without a previous location. `locator-guards-red-01` reproduced
  both. The final logic retains every supported band and rejects a
  search that would truncate it. A 34×34 repeated grid previously
  caused 1,291 confidence checks. The revised guard rejected it before
  any confidence call. Both 512- and 513-origin cases are covered.
* The same reviewer exposed an empty corrected coordinate sample in
  a 29-rectangle frame. Both axes raised an exception before the
  guard. The supported-box tests and the [search measurements](benchmarks.md#full-frame-board-search)
  also cover an expensive 477-pixel inset. The final focused
  locator, tracker, UI and calibration run passed 64 tests.
  The earlier `locator-guards-green-01` request used a nonexistent
  test module name. Its 47 other tests passed. The intended
  `test_auto_ui` passed separately and in the later combined run.

## Review of the second Windows candidate · 27 December 2026

The package uses `f40ec6988dddb8f32a43e97597b9b554093728b8`. The
seven-character identifiers below are local commits on
`feature/v0.2.0-quality`. The original owner work and private recovery
copy remain intact. No external change or desktop interaction took place.

* The 192-file source archive exposed a timing problem in the UCI
  fixture. In the first Python 3.11 run the readiness marker was absent.
  A separate Python 3.15 coverage run read an empty startup marker.
  Each run had 477 passes, one unsuccessful test and one symlink
  privilege skip. The other four interpreters each had 478 passes
  and the same skip. The first runs, including the failures, remain in
  `matrix-f40ec69` and `coverage-f40ec69.log` in the private evidence
  directory.
* A deliberately delayed process reproduced the missing marker. The
  original runs did not record the launch delay. An independent
  lifecycle review recommended keeping the real startup timeout case
  and verifying the time spent in the handshake. `dd16a62` changes
  only the test peer and its tests. Each protocol-stage case waits
  for the peer to finish importing before the unchanged one-second
  protocol deadline. Separate tests cover a silent process and a
  missing fixture notification. Actual child exits are observed.
* In `peer-fault-03`, each protocol marker survived a 1.35-second
  artificial launch delay and the three peers exited. A fourth peer
  exited early with code 27 and was classified as a setup failure.
  The Windows Python 3.11 focused run passed 12 tests. Every interpreter
  from 3.11 through 3.15 at `dd16a62` passed 480 tests with one symlink
  privilege skip. Combined coverage over 28 application modules was
  93.73%. This test-only checkpoint contains the original application.
* `36ab2f9` documents [read-only package verification](windows.md#check-a-portable-or-installed-copy).
  Review corrected the receipt field name and mapped-drive handling.
  The documented command was checked against the code exercised with
  Windows PowerShell 5.1 and PowerShell 7.6.11. Both verified the 304-file
  inventory and a four-file Unicode fixture and rejected eight negative
  cases. The first development harness had a quoting error before any
  checks ran. Only the later verified function was included.
* Offscreen captures of packaged Study, both languages and its dialogs
  used five scale factors. The first check incorrectly assumed identical
  logical sizes for adaptive dialogs. A follow-up script had a syntax
  error. The final check used the logged logical width, height and
  device ratio for each capture. All 55 PNGs decoded with the expected
  dimensions and digests. Ten board renders also matched both ends
  of the bar and contained all three rank colors. The test driver used
  an event-loop wait in place of QtTest, which is absent from the bundle.
  The manual inspection covered selected renders, including the
  200% dialogs and both orientations. No native focus or input test ran.

### Changes after the second package

* In the 30 px Italian Game render, the first candidate score crossed
  the second arrow. Both orientations and a separate crowded corner
  failed before the fix in `shaft-regress-red-01`. Giving shaft crossings
  more weight alone made scores cover more pieces. `4663304` adds
  diagonal positions and tries one alternative order for severe conflicts.
  Ranking still follows the engine. The search skips placements whose
  minimum possible cost already loses. An independent review exercised
  the retry with promotions, unavailable scores and mate indications.
* The same review exposed the keyboard cursor drawing over the score.
  At 100% it darkened 9 of 51 bright score pixels for f3 in the opening
  and 17 of 118 for b2 in the crowded fixture. The regression failed all
  eight combinations before the fix. The board paints the cursor below
  the scores and also marks both coordinate margins. The reviewer confirmed
  the fix on the original six examples and 18 additional offscreen checks.
  The focused suite passed 64 tests on Python 3.15.2 and the board tests
  passed 18 on 3.11.9. Lint and formatting passed for all four files.
* The [paired measurements](benchmarks.md#keyboard-focus-and-crowded-score-labels)
  preserve all observed overlaps. Four periodic endurance checks remained
  active throughout. The highest text setting on small boards can still
  separate a promotion score from its tip. These measurements precede
  the next sealed build.

### Independent artifact comparison at `f40ec69`

The [second qualification record](evidence/candidate-f40ec69.json)
keeps both first failures and one subsequent repeat of each original
suite after compilation. The repeated Python 3.11 and the Python 3.15
coverage suite each passed 478 with the same single privilege skip.
The repeated and supplemental coverage totals agreed.

A third clean Qt build used the extracted companion. Its complete receipt
matched the other two. The companion's NumPy and OpenCV builds also
matched their respective original receipts. For all three, the verifier
checked each output against the actual packaged module. The first
manual check used the compiler filename for OpenCV. The staging recipe
installs it as `cv2.pyd`. The corrected check verified both the original
filename and installed bytes. Qt includes the five patched production
sources in the build record. The development environment remains separate.

The private MSI and both ZIPs matched byte for byte across two build
directories including spaces, Unicode and shell metacharacters. The MSI
author used the deprecated `msilib` module from CPython 3.11.9. Cabinet
inspection and SDK validation exercise no install transaction. ICE84
reported six warnings for per-user guards and ICE91 reported 304
per-user locations. Compared with the first candidate, 298 common
components retained their identifiers. Of these, 207 changed content.
Six files were added and 37 retired. Rehearse the actual upgrade and
rollback in a disposable guest.

### Local thread limit in Windows batch launchers

The second candidate's source benchmark reported 830,595,072 private
bytes before recognition, against an 88,268,800-byte resident set.
A NumPy-only import reproduced the extra commitment. The
[paired trials](benchmarks.md#thread-limits-for-windows-source-setup)
isolate the impact of one OpenBLAS thread. These were separate
`blas-scope-02`, `blas-scope-03` and `blas-paired-01` measurements.

The initial launcher test failed in exactly the three invocations that
should supply the default. The corrected scripts passed the 20 child
and parent checks in a disposable project. The installer and recovery
suite passed 29 tests with one symlink privilege skip. Independent
review confirmed `setlocal`, the four user overrides, the environment
check and unchanged exit-code behavior. The classic manual launcher
does not load NumPy and keeps its existing behavior.

### Castling evidence and retry behavior

At `f04f4b2` a trusted e2–e1 king return and g8–h8 rook return both
allowed KQkq in either orientation. The chess library can validate the
placement alone, but the marks rule out some of those rights. The two
initial regression tests produced 13 failures in `castling-marks-before`.
The fix checks the moving king's color or the moving rook's destination
and leaves rights on the other side alone.

Independent review identified two ways to accept a contradicted correction
after the marks fade. In `correction-retry-fail-01` a delayed retry
reached Ready. A first read with a conflicting en passant answer reached
Ready after relocation in `correction-retry-fail-03`. A blank manual read
could still restore the earlier move stack and KQkq with the same pieces
(`conflict-blank-before`). Practice now clears the conflicting inputs,
opens the recovery panel and waits for a deliberate read. The previous
stack stays in memory until the user accepts a new section or restores
a verified position. Reuse needs affirmative last-move evidence after a
conflict. Temporary visibility failures keep their usual retries.

Final focused suites passed 114 on CPython 3.15.2 and 32 on 3.11.9
(`conflicting-rights-regressions-02`, `conflict-311-regressions-01`).
These overlap. Both used rendered frames, isolated settings and
offscreen Qt controls. No display or input device was accessed.

### 27 December · Recordings, recovery and the Study palette

At `4a1e1e4` five legitimate compact queen readings ended seeded
replays early. Geometric references also had two size-transfer failures.
An additional trial of that custom set accepted 138 and refused six in
144 size combinations. Custom artwork can still require a new reference.
The built-in compact corroboration in `ab38472` requires the same winner
at both scales, at least a twofold reduction in error and separation from
rival pieces. A saved copy must match the entire built-in bank. The
registration and color guards remain separate.

Opaque and translucent marks exposed six wrong-color readings at the
baseline and ten in an intermediate revision. Five could reach the
Study orientation picker. The complete stroke comparison rejected these
inputs. The [recorded comparison](benchmarks.md#compact-recordings-and-study-redraws)
also records the remaining 82 correct labels under cover. For 49 of
these, the first temporal experiment had advanced a move. Some pauses
in early experiments could be explained by unknown en passant rights.
The final replay specifies those rights and checks for committed moves,
orientation changes and stale current status.

Independent review reproduced failures after a quarter-pixel shift and
after retrying a blocked diagram. The initial three regression tests
produced 22 failures in `fractions-red-01`. The reviewer later confirmed
both corrections and found two covered moves after a simultaneous flip
and resize. The additional probes in `double-mark-before` confirmed both,
a small exposure change and a cold-start lock. The tracker now compares
light and stroke changes on comparable tiles across the two readings.
Orientation correspondence is used only for the image comparison.
A marked view cannot become a new theme on retry. On a larger image,
recovery from a mark missed at first read needs the same position and a
twofold improvement in both mean and local stroke errors.

The thresholds use synthetic redraw and obstruction data. Two early
replays suspended on a late bishop move. Redrawing the Study widget at
other scales also caused unnecessary pauses on thin rook strokes. A
small adjustment to the pale square's blue channel and 95% piece extent
addressed twelve white-queen and one black-queen refusals without
lowering the color margin. `study-calib-red-01` reproduced three such
errors. The redraw driver failed on one and then two transitions before
the final `study-roundtrip-03`. The tests use the widget's own geometry
and in-memory render, independently checked against python-chess.

Final checks included 239 tests in `compact-broad-05` on 3.15.2, an
overlapping 43 in `compact-focused-311-01` on 3.11.9, Ruff, the eight
sequences and the 768 redraws. The compact and mixed-occlusion runs
returned 2. Results, timing variability, hashes and limitations are in
[the paired record](evidence/compact-recognition.json). Source and
package qualification remain distinct.

At 08:36 UTC the owner requested that the 24-hour endurance test be
skipped. No 86,400-second job was active. The four previously started
shorter checks on `51330ea` and `f40ec69` had separate requested
durations of 81,000, 81,000, 65,200 and 65,190 seconds. Preserve these
logs separately. No new long run is scheduled.

### 27 December · Review build rc.3

The `compact-profile-01` trace recorded two reference preparations per
tracker. Test `bank-prep-red-01` reproduced that duplicate preparation.
In `b3d6dd8` a matching bank retains its vectors while the choosing
frame is released. A change of theme still invalidates those vectors.
For low distances the weighted squared silhouette and brightness
errors bound the squared stroke error. A separate test exercises the
bound against every built-in drawing and opposing channel errors.
Local checks still apply. Of 136 targeted tests all passed in
`stroke-bound-01`. Reports `interrupt-drill-05` and `interrupt-drill-06`
are byte-identical, including the remaining incomplete cases. The
[comparison](benchmarks.md#reusing-template-calculations) measures
the residual cost against both earlier revisions.

The third private candidate keeps the reviewed Windows runtime recipes
and the existing application architecture. Its installer version is
0.99.3. Retain rc.2 as a potential upgrade input in a clean guest. Do
not apply its verification pin to the new package.

### 27 December · Windows rc.3 qualification

The first `c788336` staging attempt stopped before execution. The new
version resource changed the launcher, as the runtime check detected.
The earlier 266-file runtime inventory differed in that one file. Two
separate compilations matched, including one from the sealed Git
archive. Only 52 bytes changed from rc.2. Four were in VERSIONINFO,
four in the COFF timestamp, twelve in debug timestamps and 32 in the
reproducible build identifier. The code section was identical. An
independent reviewer reproduced the pin from the old inventory and the
new launcher alone. Failure and comparison records include
`c788336-01.log` and `rc3-pe-02.log` through `rc3-pe-03.log`.

Commit `86493cf06492cdf177859dd738d3536db266ccd1` binds the reviewed
runtime version to its full fingerprint. The new guard failed before
the change. An initial focused command also named a nonexistent test
module. The corrected eight Windows modules passed 71 tests in
`rc3-version-focused-02.log`. The archived tree on each supported Python
version passed 505 tests with one symlink privilege skip. The previous
`c788336` run passed 504 with the same skip per interpreter.

Two local builds on the same host matched byte for byte for portable
ZIP, source companion and per-user MSI. The second used the freshly
extracted source and separate previously built native inputs. All 12
native recipe and input files, all 20 upstream archives and all 192
packaged native component files matched the previous verification.
MSI tables and cabinet checks confirmed 304 stable targets across the
two versions. The SDK reported 104 checks, zero errors, six ICE84 and
304 ICE91 warnings. Both PowerShell versions accepted the 304-file
tree and rejected all eight negative controls. No system installation.

The [updated preview](evidence/study-86493cf.json) uses the embedded
runtime. The three linked views were checked visually along with a
compact board, short window, settings, orientation, confirmation and
unfamiliar-piece prompts. Automated checks covered 55 offscreen PNGs at
five scales. All 22 annotated stills matched the earlier results. The
embedded engine supplied 252 lines in 90 searches. Replaying all 2,947
SAN plies and checking rank order and legality succeeded.

The packaged compact and interruption tests each returned 2 for
incomplete coverage. Of 3,456 mixed occlusions, 78 retained the correct
symbols with a mark present. The development environment retained 82.
All four differences involved a translucent white mark on e6 on one
236 px diagram. In `rc3-crosspixels-02`, swapping the raw inputs
confirmed that both environments produced identical pixels for those
four samples and five controls. The difference followed the classifier
environment. No incorrect piece label occurred on that corpus.

**Hold rc.3.** Independent review confirmed that a pending correction
after an obstructed manual read can apply the wrong player to a later
position. The sequence was f4–f5 followed by Kf8–e8. Other findings
involve recovery during simultaneous resize and reversal, brightness
changes under a patch and cancellation during binary verification or
option reads. Keep the evidence for this revision separate from any fix.

## 27 December · Submitted corrections and engine cancellation

`f88c29f` checks the request token before and after resolving the
executable, after reading playing strength and just before starting UCI
analysis. Interrupting verification previously still spawned a child.
Interrupting either of two option reads still started a search. The
original reproducer is in `rc3-pause-red.log`. The first follow-up
exposed a stale fake session signature. Its replacement checks that it
receives the worker's own token. The focused runs passed 74 on 3.15
and four on 3.11. Independent replay in
`rc3-uci-review-5bc5c55cd5/probe.log` confirmed no obsolete spawn,
search or output at those checkpoints. Cancellation is cooperative.

`5a5743d` addresses the wrong-turn retry. An obscured b1 knight on a
213 px board hid a change of position after an explicit Black answer.
After the unseen Kf8–e8, the third retry started analysis for Black on
a White-to-move diagram. Separate regressions exposed a second capture
within the retry tick, edits made after a blank submission, abandoned
first reads and answers surviving a stop. The isolated runs used
synthetic crops, offscreen Qt and an inert analysis worker.

A manual reset now saves the submitted values, including blanks, and
ends move continuity without changing the saved game. Only the frame
that passed visibility checks can be retried. A diagram key of symbols,
view and trusted marks can veto a retry. Matching the key still requires
ordinary visibility and legal checks. With no usable frame, only the last
verified diagram is eligible. A changed target or unsubmitted edit clears
the answers, suspends analysis and requests confirmation in either
language. A failed first read with no verified target drops its settings.

The first independent replay identified a remaining missing-capture
case in `rc3-retry-blank-red.log`. The fix also exposed a history test
that set castling **after** requesting a reset. That sequence now checks
that the two recorded plies and move counter remain intact, then submits
the correction explicitly. It and a separate pre-submission case must
both start a fresh section at move one. Earlier failed runs remain in
the private logs. Final focused runs `rc3-retry-green-06.log` and
`rc3-retry-311-03.log` passed 128 apiece on 3.15 and 3.11. Six
independent mock scenarios passed. Ruff reported no issues.

## 27 December · Visibility across exposure and device scale changes

`25d240eaffacd72955631e3a4b6a62e2c812ac98` compares the two tile
colors independently, then compares the shared visible light range.
The first reproducers included a partially covered bishop moving from
a6 to c8 while a 480 px view flipped and shrank to 196 px. Previously
a small brightness shift could mask a local change or eliminate every
comparable piece. An initial obstruction could also block recovery on
a sharper reversed image of the same diagram.

The first cap on exposure differences prevented 79 missed obstructions
but lost 31 clean readings in 384 cases. Clipping compensation and
spatial checks recovered those controls. The checks handle consistently
redrawn strokes, sparse endings, small channel shifts and a returning
view. A new marker near the top of a queen exposed an additional
one-pixel boundary under independent review. Earlier tests missed 11 of
75 variations. The revised tracker suspended on all 75. A broader
test then found three legal Study redraws that were also suspended.
The final local and whole-piece comparison restored all three.
These trials were development inputs. See the [paired results and costs](benchmarks.md#exposure-orientation-and-localized-changes)
for the frozen cases and residual limitations.

Focused runs passed 195 tests on CPython 3.15 and 53 on 3.11.
Four formatting checks and six lint targets passed. The separate
ordinary redraw run returned 0. The paired lighting run returned 2 for
incomplete results. No wrong move, early acceptance or incorrect
orientation was recorded. Independent review confirmed the one-pixel
reproducer now requires two clean frames and preserves the verified
position until then. Raw logs include `ex-full-unit09`, `ex-final-311-09`,
`ex-redraw09`, `ex-full09`, `ex-band-grid-green-09`,
`ex-timings-01`, `ex-near-time01` and `ex-hot-01`. Earlier failed trials
remain in the same private directory.

## 27 December · Windows rc.4 launcher review

Built the launcher twice from isolated projections of `25d240e`
with only the version in `release_info.py` changed. Both 162,304-byte
executables have SHA-256 `90b5b18cafa4ddcfbe9ef6b6861c78829789d393653fe0bf04197496fde2235c`.
The machine code matches rc.3. All 52 different bytes were in the
COFF timestamp, debug and reproducible identifiers, and version
resources. Keep object files private because they contain local paths.

An independent read-only review verified both projected Git trees,
the final executables and all 303 entries of the previous payload.
Replacing only the launcher in the runtime inventory produced
`017296ec3c0a53c13737d0dc7be580e7951996b847bea67e2c98a47385309e55`.
The pin check and 71 focused Windows tests passed. Installer version
`0.99.4` was checked separately. Logs include `rc4-source-prediction-01`,
`rc4-pe-01`, `rc4-pin-verify-01` and `rc4-targeted-windows-01`.
The complete packages still require verification from the sealed commit.

## 27 December · Hold the fourth private build

The [rc.4 record](evidence/hold-aef8c8e.json) covers
`aef8c8e261d4e0793aa0f9af0bb1514e54ab1aba`. All five source runs
passed 528 tests each with one directory symlink privilege skip.
Rebuilding from the extracted source companion reproduced both ZIPs and
the MSI byte for byte. Package diagnostics exercised the opening file,
three lines from Stockfish 19 and a reversed board. The MSI contained
304 matching files and 27 audited tables. SDK validation completed 104
checks with zero errors and 310 warnings. PowerShell 5.1 and 7.6.11
validated the portable tree and rejected eight negative fixtures each.
The installer was never run. Separate tests for coverage, full embedded
workloads, presentation and timing are reserved for the corrected build.

A byte comparison of `tools/windows_runtime.py` in the local Git ZIP
with the source companion failed. The ZIP has CRLF lines. The next
check found that Windows batch files require the opposite conversion.
The final comparison checked every file against the commit objects.
Of 207 tracked files, 203 had CRLF in the Windows Git archive.
The source companion matches 201 blobs exactly and stores four Windows
batch files with CRLF per the recipe. It omits only `.gitignore` and
`AGENTS.md`. All 266 runtime entries match the projection, with just
the launcher changed from rc.3. Logs include `rc4-runtime-proof-01`
through `-03`, `rc4-pair-01`, `rc4-privacy-01`, `rc4-upgrade-proof-01`,
`matrix-aef8c8e` and `ice-aef8c8e`.

Independent review found three conditions outside that suite. Keep
this build private. A different payload for an upgrade test needs a
higher installer version. Local changes only. The 24-hour endurance
test was skipped at the owner's request.

* A UCI peer exiting after the search left Study ready and automatic
  practice displaying a move. The real test child exited with code 1
  in both windows. Four new regressions failed before `df843c8`.
  Afterward both windows cleared the results and retried with a new
  child. The line preview closed and the game stayed intact. Tests
  passed in separate overlapping selections of 181 and 21 on 3.15 and
  37 on 3.11. An independent review exercised twelve schedules including
  peer replacement, parent destruction, paused and terminal positions.
  See `idle-exit-before-01`, `idle-exit-after-01`, `idle-tests-before-01`,
  `idle-affected-01`, `idle-extended-02` and `idle-311-02`. Ruff lint passed.
  The whole-file formatter still reports pre-existing style in the
  legacy modules. No general reformat was applied.
* A two-frame PNG initialized a study or a calibration from its first
  frame. `13af064` checks for animation chunks before decoding.
  The first independent fixture run required a one-row buffer for WebP.
  The corrected setup verified two distinct frames for PNG, WebP and
  GIF. Both consumers now reject all three. A still containing the
  same text in a metadata chunk remains usable. After the PNG case
  failed, 49 tests passed on 3.15 and 12 on 3.11. See `animated-before-02`,
  `animated-unit-before-01`, `animated-unit-after-02` and `animated-unit-311-02`.
* A single intermediate diagram could contradict a later apparent
  shortcut. Replaying a recorded `e3 a6 e4` led to a false `e4 a6`
  and the wrong player. A rook out and back could leave short castling
  falsely available. The deterministic `rc4-shortcut-before-01` run
  exposed 32 incorrect states and 16 successful compatible controls.
  The observation must be able to veto an inconsistent path without
  granting another vote to a move.

## 27 December · record contradictory diagrams and prepare rc.5

* `c925eae` retains at most eight distinct consecutive observations.
  They can rule out an inconsistent sequence. Interruptions clear the
  stability count. Recognizable piece lifts and promotion previews stay
  provisional. A repeated bishop or knight mark can hide a cycle. The
  reviewer confirmed that six repeats stayed blocked in both views.
  An exact trusted pawn move can establish a return because the same
  pawn cannot have moved back. A subsequent move needs fresh readings.
* Reproduction logs include `path-before-01` and `path-cycle-before-03`.
  The first correction rejected seven existing tests including rewind
  and promotion. Those failures were retained in `path-groups-01`.
  Focused retests passed 185 on 3.15 and 60 on 3.11. The
  [same-input trial](evidence/sequence-check-c925eae.json) includes both
  exit codes and ordered input digests. The old tracker returned 1 and
  the corrected tracker returned 0. The first evidence check expected
  the new driver in the old archive. The corrected check verified both
  runs against the common driver from the newer archive.
* Two copies of the verified 208-file export differed from `c925eae` by
  just the release digit. Both yielded the same 162,304-byte executable.
  Independent inspection compared all bytes against rc.4. Only 52 bytes
  changed in the timestamp fields, reproducibility hash and version
  resources. The reviewer rehashed all 303 payload files and checked the
  projected fingerprint over 266 runtime entries. The Windows Installer
  version advances to `0.99.5` to keep rc.4 distinct. The 71 focused
  Windows tests and lint passed. See `launcher-rc5-offline-01`,
  `rc5-pe-01`, `rc5-pin-01`, `rc5-windows-01` and `rc5-ruff-01`.
* The [27 December query](evidence/osv-exact-2026-12-27.json) matched
  the earlier six advisory pairs for each of the two old pip versions.
  The other 14 version pairs had no IDs. This scope excludes native
  checks. See [security](../SECURITY.md) for outstanding risks.

## 27 December · Windows rc.5 and standalone SHA-256

The [sealed comparison build](evidence/comparison-19260df.json) uses
`19260df9654813a1d69d32303ac22d4bf5ed1d4e`. Every 210-file archive
check matched. Each of five local CPython suites ran 548 tests, with
547 passes and the single directory symlink privilege skip. The two
archives and MSI reproduced byte for byte. The new launcher matched
the projection and the other 265 runtime entries were unchanged.
PowerShell 5.1 and 7.6 each rejected all eight negative controls.
SDK validation covered 104 checks with zero errors, six ICE84 and
304 ICE91 warnings. The installer was never run. Retain both builds
for the next upgrade comparison. The 24-hour endurance test was
skipped at the owner's request.

The [OpenSSL advisory](../SECURITY.md#openssl-in-the-embedded-python-distribution)
led to a narrower runtime. Independent inspection confirmed that
each of the four files has a separate MSI component. No native
import required the removed libraries. The diagnostic passed on both
copies and observed a local socket pair. No affected DTLS or certificate
handling was demonstrated. The unmodified archive and license files
remain available as upstream evidence.

A [timing trial](benchmarks.md#engine-file-and-frame-verification)
showed that simply removing OpenSSL made verification much slower.
A Qt pilot rejected a memoryview. Its byte-copy variant was slower
still. Both logs survive as `tls-qt-pilot-01` and `tls-qt-pilot-02`.
Use the Windows SHA-256 provider in the standalone layout. The engine
continues checking its pin on each new launch. The locator still hashes
all image bytes. The new MSI check rejects a diagnostic without the
expected provider. The self-test checks its system location and the
absence of the four optional files. Two independent reviews covered
component ownership, native signatures, lifetimes and concurrent calls.

The selection test failed in four subcases on rc.5. The receipt test
then exposed two missing provider checks. The first corrected suite
passed 80 tests each on 3.11 and 3.15. The lifecycle reviewer also found
a difference with a positioned in-memory stream. The caller opens a
real file at the start. Sharing bounded reads across both providers
ensures agreement at other offsets too. The new case failed before the
change and both follow-up suites passed 29 each. See `offline-selection-before-01`,
`digest-msi-before-01`, `digest-source-*`, `digest-offset-*` and
`digest-dry-02`. This last prototype exercised the embedded interpreter,
native entry and invalid option. It is excluded from release artifacts.

## 27 December · calibration files and decoder inventory

* `bb47031` records the earlier OpenSSL changes. A separate profile test
  then wrote small arrays for all 12 symbols, repacked them with five
  standard methods and changed one byte inside a member. The LZMA case
  raised an exception. Both the released code and this branch write
  Deflate profiles. Inspect all members before opening any. Continue
  accepting uncompressed NumPy records. Unsupported caches stay on disk
  and are ignored.
* The [repeat](evidence/native-and-profile-review.json) returned a
  cache miss for all five damaged archives, accepted the two supported
  forms and ignored the other three. In three mixed archives the last
  member used an unsupported method. The initial test failed all three
  checks. The revised reader rejected each before decoding any member.
  Profile and theme tests passed 63 on 3.15 and 18 on 3.11. See
  `profile-fault-01`, `profile-fault-02` and `profile-accept-*`.
* Two private Qt builds had matching feature flags. The upstream metadata
  included control characters in five attribution records. The second
  local extraction allowed them in JSON strings, then checked the
  relevant image and text library versions against the pinned archives.
  See `qt-native-review-02`, `qt-jpeg-reviewed`, `qt-feature-review-01`
  and [security](../SECURITY.md#calibration-profiles-and-image-libraries).
* The first packaged selection test failed three additional exclusions.
  `codec-check-02` is a temporary variant with the earlier launcher,
  298 files and 61 native images. It omitted seven files totaling
  8,426,064 bytes from the prior build. The two launch paths and invalid
  argument check passed. The self-test now reads a generated starting
  image, writes and reopens its reference and compares every sample
  before rereading the position. The 40 focused tests passed. See
  `codec-runtime-before-01` and `codec-runtime-after-01`. Guest upgrade
  and rollback remain pending.
* The independent reviewer verified the prior hashes, sizes, seven
  separate per-user components and seven registry markers. In the
  receipt, `prototype.omitted` lists the three files removed since
  `digest-dry-02`. The `seven_removed_files` comparison starts from
  rc.5. Both application readers require an explicit calibration marker
  even for a supported compression method. The stored profile test
  now checks both states of the marker.
  `profile-marker-after-01` and `profile-marker-after-311-01`
  passed 12 and three tests respectively. After formatting the
  self-test, `codec-check-03` passed the same checks with the updated
  Python bytes. The original prototype hashes remain attached to
  `codec-check-02`.

### 27 December · Obstructions across redraws and changes in lighting

* Replayed the 93 missed patches from `ex-full09`. Twelve covered a
  stationary piece on a square losing its last-move tint. Comparing
  only similar backgrounds had skipped them. A dark spot could also
  preserve a white bishop's outline. Gray paint could darken its light
  strokes and brighten its dark strokes at the same time.
  `shade-red-01` and `shade-contrast-red-01` preserve the failures.
* Subtract the interval of light changes explained by a square tint.
  Keep these squares out of the board-wide estimate of redraw noise.
  On matching backgrounds check whether most of the squared change
  lies in a single 9 by 9 region. Preserve the existing independent
  stroke check when a reading appears clearer. The first attempt
  without extra evidence on retinted squares would have suspended
  two clean redraws. Both are positive regression cases.
* In `shade-exposure-02`, all 1,152 input triples matched the earlier
  run by SHA-256. All 999 clean successes held. Of their marked copies,
  930 suspended instead of 906. The other 69 remained undetected, so
  this run is **incomplete** (exit 2). `shade-redraw-02` matched all
  768 successful redraws. Tests passed on 3.15 (242) and 3.11 (130).
  See `shade-suite-02`, `shade-suite-311-02` and `shade-compare-02`.
* `timing-shade-02` measured just the comparison of already prepared
  samples across 99 transitions. Median time per comparison across
  24 matched blocks rose from 0.316 to 0.355 ms. This is an accepted
  cost for the additional check. The two versions alternated order.
* Independent offscreen replay used 178 frozen RGB frames. All 84
  clean controls passed. The number of detected oblique marks rose
  from 53 to 68. Every suspension recovered. No incorrect move, turn,
  orientation or history change was observed. In six cases the tracker
  advanced correctly while a piece was still covered. Subsequent
  inspection identified an untested interaction between local contrast
  and a changed background. Hold release and use the same corpus for
  regression. See `heldout-colour-f386adf5e407392d5919` and its
  `after62f4-comparison.json` receipt.

### 27 December · Color changes, position continuity and repeated strokes

* The independent review found that a changed background bypassed
  the new check. Replay of 1.e3 b6 2.Bd3 Na6 reproduced the problem
  in three alternate palettes and both orientations. A mark on d3
  allowed the tracker to advance. The new `--palette` test used
  six other games. The control run at `434f376` with this driver
  missed 96 of 288 marks and passed every clean control.
* Applying local contrast to all matched retinted squares caught
  81 additional marks. That first version failed seed 602 at ply
  90 in `palette-full-01`. An unmarked h8 rook appeared to change
  when the board grew and changed color. A test of 12,672 known
  layout pairs found 114 flagged glyphs. Checking for single rows
  and columns removed these errors. A second sweep found ten more
  flags, reproduced in the legal tracker at 253 and 312 px.
* Check the fraction of squared change attributable to a single
  line or two opposite lines at a resampled edge. If the change
  has this shape, require local signed change as well. Otherwise
  a mark along a rook's edge can go unnoticed. Preserved failures
  include `palette-red-01`, `palette-thin-red-01`,
  `palette-pair-red-03` and `palette-mass-red-03`.
* The [final comparison](evidence/palette-changes.json) includes
  checksums for the independent inputs, source modules, per-game
  workloads and focused tests. Only line endings differed in
  `positions.py` between the first and final offscreen runners.
  Local results in `palette-replay-04`, `palette-after-04`,
  `palette-full-04`, `palette-redraw-04`, `palette-exposure-04`
  and `palette-sweep-06` through `08` correspond to the tested
  source. The sealed Windows distribution needs separate tests.

### 27 December · Extraction of unoccupied squares

* In `color-profile-whole-01.prof`, foreground work took about
  one third of extraction time. `flat-invariants-before` sent all
  64 squares to full masking on a field with one visible mark.
  Compare `features-variants-01` for three different shortcuts.
* For byte images only, check the entire retained interior after
  comparing the side and corner medians. Every accepted shortcut is
  below the existing contrast floor. The lower and upper limits
  account for OpenCV rounding and clipping. Keep the old path for
  possible tint correction and preserve all board checks.
* See [paired data](evidence/feature-extraction.json),
  `flat-final-diff-01` and `flat-time-final-01`. The two private
  driver copies use these names followed by `-driver.py`. Keep
  raw diagnostics outside the checkout. The fixed suite passed 253
  cases on 3.15 and 156 on 3.11. The independent reviewer reported
  matching features from a reversed 503 × 499 image with clipping,
  fractional medians, halos and edge marks. Six cells took the short
  path. The reviewer also confirmed the earlier edge calculation and
  noted that very thin marks can resemble a shifted stroke.

## 27 December · Windows rc.6 preflight

* Start from `22f885d`. Two separate copies with just the version
  digit changed produced the same 162,304-byte launcher. The code
  section matched rc.5. The 52 changed bytes were in reproducible
  build metadata and version fields. Compare the private receipts
  in `launcher-rc6-offline-01`, `rc6-pe-01` and `rc6-projection-check-01`.
* The independent reviewer verified all seven removed files against
  the extracted rc.5 inventory and agreed on the new runtime pin.
  The `rc6-preflight-01` staging check found 298 files, 61 native images
  and 37 project files. Stockfish returned three candidates at depth
  10 and exited cleanly. Windows CNG and the temporary profile passed.
* The reviewer suggested checking the new diagnostic again at the
  MSI boundary. In `rc6-receipt-red-01`, both missing and incorrect
  profile values were accepted. Two missing numerical fields raised
  `KeyError`. The MSI reader now rejects all four cases with the
  existing validation error. `rc6-targets-01` and `rc6-targets-311-01`
  each passed 82 tests. The installer version is `0.99.6`.
  No Windows Installer transaction ran.

## 27 December · Hold Windows rc.6

The [private receipts](evidence/hold-bd25dde.json) apply to
`bd25dde53d5fb73ee792424074b23d3e5e712def`. No release or installation.

* Compared 217 Git blobs with the clean archive. The source companion
  delivered 215 of these files, with only the ignore list and agent
  instructions omitted. Each of the five Python versions ran 576 tests,
  575 passing and the symlink privilege case skipped. The fresh builds
  from Git and the source ZIP matched byte for byte. Their application
  and source inventories had 298 and 327 files respectively.
* The independent packaging review matched 297 shared component IDs and
  registry targets against rc.5. One new digest module and seven removed
  runtime files account for the difference. Both PowerShell versions
  verified all files and rejected eight negative fixtures apiece.
  The fixed privacy scan flagged no local path or secret markers.
  All 104 SDK checks completed with zero errors and 304 warnings.
  Review the six conditional advertising actions and 298 per-user
  destinations. A guest must still test upgrade cancellation, including
  stopping and continuing, cleanup, repair and full rollback.
* Independent checks of 12 packaged workloads replayed 252 lines with
  2,901 half-moves and 102 mate scores. The first summary compared the
  locator with the pre-CNG source hash. After reviewing the two import
  and digest changes, verified both versions separately against the
  [CNG trial](evidence/digest-comparison.json) and retained the original
  geometry and pixel checks. See `rc6-embedded-summary-01` and `02`.
* The independent synthetic review found a locator crop omitted
  from a sequence, an expired en-passant answer reused between retry
  attempts and lost obstruction samples on an identical reference import.
  An unsuccessful reread could also retain the Ready indicator.
  `locator-gaps-red-02` captured eight failures. The study reviewer
  found stale optional PGN fields on completing the main line.
  `metadata-red-01` captured five failures including both saved formats.
  Defer the complete visual and performance campaign to a corrected build.
  The 24-hour endurance test was skipped at the owner's request.

### 27 December · PGN mainline metadata

* After `1. f3 e5 2. g4`, adding `Qh4#` changed only the result tag.
  The PGN and study still said three half-moves and unfinished.
  The same discrepancy occurred on automatic fivefold repetition.
  See `metadata-red-01` for these and a black-to-move FEN control.
* Update supplied tags on an edited main line or a forced finish.
  File reads preserve annotations and other reasons for termination.
  A pre-existing incorrect count on an untouched, nonterminal import
  stays unchanged until the main line is extended. The optional tags
  follow [PGN sections 9.8.1 and 9.9.3](https://www.saremba.de/chessgml/standards/pgn/pgn-complete.htm).
* `metadata-green-315-01` and `metadata-green-311-01` ran 82 tests
  each, including Study, offscreen UI and a concurrent tracking
  change under review. The independent reviewer verified 12 format
  round trips including variations and a separate continuation after
  time forfeiture in the private `rc6-pgn-fix-668ab7492e` directory.

### 27 December · Periodic tracking and deferred corrections

* A fresh locator crop showed `1. e3`. On reappearance after
  `...a6 2. e4`, rc.6 could record `1. e4 a6` with the wrong player
  to move. Feed each usable crop into the tracking checks. Locator
  previews retain contradictory evidence and clear stale analysis.
  Only two matching timer captures can confirm a move or view flip.
* A 100 ms glimpse of `Nf3` during a pending correction after
  `1. e4 a6 2. e5 d5` can precede `...Nf6 4. Ng1 Ng8`. The retry
  interval no longer suppresses identity checks. The manual reread
  status also leaves Ready immediately. A blocked correction invalidates
  reuse of the earlier stack. Otherwise a blank retry on the identical
  layout could still restore the expired d6 target.
* Re-selecting the same PNG reference or importing equivalent profile
  data no longer erases evidence of a covered bishop. Changed artwork
  still invalidates the old samples. The independent review replayed
  the original three probes. It found the blank-reread issue, then
  verified the fix on both preview and timer paths.
* See `locator-gaps-red-02` and `locator-blank-red-01` for the original
  eight failures and three subsequent failures. The latter three passed
  in `locator-blank-green-01`. The broader suites passed 207 on 3.15
  and 132 on 3.11 in `locator-blank-315-01` and `locator-blank-311-01`.
  These are synthetic offscreen crops with no real desktop input.

### 27 December · Window-level replay

The [paired cases](benchmarks.md#locator-crops-during-practice)
cover both turns, eight pawn files, orientation changes, trusted marks,
relocation and interrupted sequences. The same external driver ran
against private copies of both source archives with its inputs
verified before and after. `practice-bd25dde-01` exited 1.
`practice-78b6602-01` exited 0. Both retain `measured.json`, raw log,
exit code and a digest receipt. `paired-practice-check-01` compared all
inputs and parsed the recorded moves. Seven test cases passed on
each of Python 3.11 and 3.15 including checks for duplicate inputs
and stale presentation despite a correct final board.

## 27 December · visible differences between matching pieces

`91a5287` rejects local damage on comparable built-in pieces during
initialization, tracking and rereads. Preserve the last verified
samples, orientation and moves. The [recordings and timing](benchmarks.md#matching-pieces-in-the-same-frame)
include the separate angled-mark workload from `b8159cb`.

The new check initially refused a marked knight before three older
recovery scenarios could start. Require that refusal. Select the
other knight's square only in the initial recovery frame, preserving
the FEN, damaged pixels and all subsequent inputs. The independent
reviewer also reproduced a false refusal on small rank labels. After
requiring contrast outside the corners, all 28 label controls matched
the previous revision. Unmatched artwork and faint marks remain risks.
`peer-broad-315-03` logged the upstream python-chess deprecation of
`asyncio.iscoroutinefunction`. Recheck before adding Python 3.16.

Private logs include the original failures in `copies-red-02`,
`peer-broad-315-01` and `peer-label-red-01`. The [evidence index](evidence/piece-copies.json)
separates the stages. The first timing trial used one two-entry
cache for both revisions. The comparison uses `peer-perf-02` with
independent caches. No engine was timed.

## 27 December · isolated interior paint

`fb2d985` carries the visibility result with the extracted features until
the reader knows which piece set it matched. The unmodified failure
cases in `ink-still-red-01` show the cold import and repeated move
defects. The original and selected-square versions of the old knight
fixture must now both be refused. JPEG exposed a real cold start for
testing recovery. The reviewer verified two learned designs and 30
clean readings of 32 sparse and highlighted diagrams. The same two
208 px check diagrams were rejected in both versions. The remaining
[compression errors](benchmarks.md#new-paint-inside-one-piece) are open.

The [evidence](evidence/small-ink.json) includes the two 288-test runs,
direct crops, paired timing and a 48-file Study probe. `ink-study-01`
retains synthetic files and readings. The private `precheck-rc7-01`
stage used the same revision with projected version and pin changes.
The reviewer rehashed both 298-file inventories. Two launcher builds
from the unchanged inputs at `b8159cb` differed from the previous
launcher only in 51 metadata bytes. Use a fresh inventory after sealing.

## 27 December · compressed diagrams

The private `jpg-islands-red-01` reproduction had five failing checks.
Keep all strict refusals and sample noise before doing a second scan
for small marks. The new scan only vetoes standard artwork. A range of
eight also flagged two clean examples in tuning. With the tighter
range of five the prototype gave no extra alerts on 3,657 additional
readable diagrams. Another 87 were already unavailable. This pilot
tested the check in isolation.

Commit `336665c` requires refusal of the marked knight at JPEG98.
JPEG96 of the same frame still demonstrates recovery from an erroneous
first read. Independent review reproduced the earlier queen and knight
imports, verified their rejection and checked custom designs. Two of
ten extra compressed controls were already unavailable. The reviewer's
temporary directory error affected one test, which the reviewer
replayed in private scratch. The full focused runs `jpg-broad-311-01`
and `jpg-broad-315-01` each passed 290 without skips. The [matched
evidence](evidence/compressed-ink.json) includes the unchanged clean
results, residual misses and timing cost.

## 27 December · Hold Windows rc.7

The [sealed receipts](evidence/hold-7b7f6cc.json) cover Git revision
`7b7f6cc`. Each of five source runs passed 607 tests with one skip for
Windows symlink privileges. The Python 3.15 logs include python-chess
deprecation warnings for two asyncio calls. The project does not target
3.16. A second build using the extracted companion matched both ZIPs
and the MSI byte for byte. Independent review checked all 223 delivered
project files, 20 upstream inputs and 89 Stockfish source entries.

The MSI retained all 298 component targets and the upgrade code.
The SDK completed 104 checks without errors. Its 304 warnings comprise
six ICE84 conditions on the advertisement sequence and 298 ICE91
per-user file paths. This was file inspection only. There was no clean
install, rollback, interactive desktop or redistribution test.

Twelve packaged workloads completed. All 252 engine lines replayed
legally across 2,966 plies. In a separate offscreen run, the practice
output matched the 512 cases at `78b6602` byte for byte. Both checks
missed a serious defect reported in independent review.

1. Follow `1. Nf3 Nf6 2. Rg1 Ng8 3. Rh1 Nf6 4. Ng1 Ng8`. The pieces
   occupy their starting squares, but the h1 rook has moved.
2. Correct just the turn. Alternatively, let one preview see `5. Nc3`,
   return after `5...Nc6 6. Nb1 Nb8` and request a blank reread.
3. Continue with `e4 e5 Nf3 Nc6 Bc4 Bc5`. The worker request and
   the game reopened in Study both permitted illegal short castling.
   The verified game had `Qkq`. The reread supplied `KQkq`.

The private `rights-7b7f6cc-red-01` reproduction from the sealed archive
matched the review log. Engine starts were intercepted. Stop acceptance
here and retain rc.7 for comparison. No final recording, coverage,
screenshot or performance result is claimed for it. The 24-hour test
was skipped at the owner's request.

## 27 December · opening rights and reversible sequences

`4d4e322` retains lost rights through view changes and asks for an
explicit answer before a reset could restore them. The first attempt
lost the question when trusted marks faded before a tracker existed.
The follow-up keeps it until a successful read or the end of the
session. The reviewer verified blank, turn-only, `Qkq`, `-` and
stop/restart controls after the change.

The broader trial then exposed a separate problem. After
`1. Nf3 Nf6 2. Ng1 Ng8`, a glimpse of `Nf3` can represent another
move or an earlier visit. The recording can hide a rook round trip
before returning. Both `rights-old-layout-red-01` and
`rights-old-two-red-01` reproduced an illegal castle in the request
and the reopened history. The first correction still missed trusted
arrival marks and some earlier rotations or rewinds. Review reproduced
seven such cases and verified all seven suspensions at `e032419`.
Compatible single-ply rewinds recovered in either orientation. The
reviewer also checked castling through attack, both wings and both
orders. The remaining conservative prompt is recorded with the
[results and timings](benchmarks.md#castling-after-a-return-to-the-opening).

The [evidence](evidence/castling-and-rewinds.json) links the raw results
by hash. The same external driver at `319d316` checked both archives.
Pilot `opening-pilot-01` also found that the original test driver
expected a capture while the app was deliberately paused. The final
driver requires no further capture during this pause. Run both modes
with the next embedded application.

## 27 December · hold Windows rc.8

`a4198fa` produced two [byte-identical sets](evidence/hold-a4198fa.json).
Each of five isolated Windows interpreters passed 623 tests with one
directory symlink privilege skip. Independent review matched both ZIPs,
the MSI, its cabinet, all 298 targets, 225 project files, 20 upstream
inputs and 89 Stockfish source items. The first validation wrapper
expected the old filename and stopped before checking the MSI.
`ice-a4198fa-02` checked the actual package with 104 SDK rules, zero
errors, six ICE84 and 298 ICE91 warnings. These are file checks.
No install or removal took place.

The portable application reproduced all 512 practice outcomes, all 64
castling holds and 128 subsequent turns. Practice used simulated worker
requests. A separate comparison with Stockfish 19 using `go perft 2`
agreed on 1,344 legal first moves and 56,896 replies across all 16 sets
of rights and both turns. The first parser stopped on the engine's CPU
and network diagnostics. The second recognized those specific lines and
checked every move count and the engine exit. The UCI analysis sweep
returned 252 lines, including 122 mate scores, with 2,945 legal plies.

The sealed recording tests passed the eight long sequences, 768 redraws
and 256 transition checks. Compact, interruption, exposure, palette and
angled obstruction workloads exited 2 for incomplete results. For
example, 30 of 999 readable exposure pairs missed a mark. See
`recording-check-a4198fa.json` in the private evidence directory.

**Stop condition.** Independent review found a fivefold repetition
discrepancy. Play `Nf3 Nf6 Ng1 Ng8` three times, submit a blank read at
home and complete one more cycle. Practice retains the 16 plies and
declares a draw. The saved history reopens in Study with only four
plies in the last game. Both views show the same FEN. The uninterrupted
control reopens correctly. `reread-a4198fa-01` reproduced the discrepancy
on the sealed application in five of seven scenarios. The two deliberate
resets correctly created fresh games. Exit zero in this recorder means
the observations were saved. Acceptance compares both results and stacks.

The reviewer logs in `review-a419-history-7574701c49` and the local
`repro-history-a4198fa-02.log` preserve the original failure. The first
local test clicked a disabled control. Its replacement opens the panel
and checks for an actual capture. Hold this candidate and defer full
visual and performance work until the corrected build.

## 27 December · preserve repetition across a view change

`0b4016a` pauses the append link while a correction is pending. A
successful blank read can restore it if the tracker kept the same board
and history verifies the root, moves and final state. Submitted
changes that take effect and conflicts still separate sections. The
new tests include identical six-field FENs reached by different moves.
The initial fix still lost the link after an invalid rights string or
a missed capture with valid fields. Independent checks and
`repro-history-a4198fa-03.log` reproduced both. The final change delays
the decision until acceptance or a conflict. It also diagnoses the
invalid order `QK` before orientation selection.

The first targeted command used an incorrect unittest class name.
The corrected five tests passed. The first broader run passed 192
checks on each of 3.11 and 3.15. After the two further failures,
`history-full-311-02.log` and `history-full-315-02.log` each record 241
passing checks. An independent offscreen review verified one terminal
16-ply game in both residual scenarios under `review-a419-final-1961b3734f`.
The last wording change passed six focused checks on 3.15. Ruff
reported no issues in the six updated files. No prior history file
was rewritten. A previously split game cannot be reconstructed
reliably from just its final FEN.

## 27 December · owner-requested stop

At 16:38 UTC the four previously active tests stopped at the owner's
request. Each test process exited with code −1. The two tracking
engines exited with code 0 when their pipes closed. Neither Study
process had a child at cancellation. The following figures are the last
recorded observations. All four runs are incomplete.

| Revision | Workload | Last cycle | Last observation | Measurement log SHA-256 |
| --- | --- | ---: | --- | --- |
| `51330ea` | Tracking | 448 | stopped | `d795fcdd8ed864f73db8c7bbd3920e18f958b79b9f69c6c45f615c152ceeb6d8` |
| `51330ea` | Study | 343 | paused | `a40b152a85f4095ce52f2573264c0a02721f9aa32a78d08573dd0ed84f3a113d` |
| `f40ec69` | Tracking | 295 | stopped | `643a9549c6e827d0b3b20b04d8cf4e84e9cfa8427737a236889a8ea11bdc1f2a` |
| `f40ec69` | Study | 232 | paused | `e1148907b6fc77098f2ad5103bd415662f5e03bc86a3c39421429088e1676823` |

The private copy is under
`%LOCALAPPDATA%\StockfishOverlay\review\cancelled-20261227-163851-944164b8`.
Original logs and the `owner-stop-04` receipts remain in the scratch
directory. The 24-hour endurance test was skipped at the owner's
request. All long-duration soak and stress requirements are retired.
This decision supersedes earlier scheduling and acceptance notes.
Do not restart these runs.

**Recovery point.** `0b4016a` contains the latest code and `fca8322`
records its review. The [rc.8 package](evidence/hold-a4198fa.json)
predates that correction and remains on hold. A scratch filter found
seven additional marks among 34 missed examples, but its fast version
flagged 720 clean images in a set of 4,176. It was excluded. Preserve
`fine-4176-02.json`, `salience-a4198fa-01` and the independent
`review-glyph-bd9fcaa547384e38ae630480c1e46cde` baseline separately.
Only the launcher experiment reached rc.9 metadata. No rc.9 package,
new release qualification or publication followed. Testing stopped
on instruction. This checkpoint changes documentation only.
