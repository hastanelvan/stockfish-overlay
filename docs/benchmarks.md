# Offline measurements

## Third candidate · Windows x64 · 27 December 2026

The [timings](evidence/timings-86493cf.json) and [build record](evidence/candidate-86493cf.json)
apply to the archived `86493cf` on the same Windows host as rc.2.
The frame tests used source code. Study ran offscreen with the
packaged runtime and Stockfish. Values for the five warm runs exclude
the initial launch. Differences between small startup samples do
not establish a speedup. This build is held after a correction bug.

| Workload | Samples | Median ms | p95 ms |
| --- | ---: | ---: | ---: |
| Locate 480 px Cburnett board in a 1080p frame | 16 | 38.789 | 40.667 |
| Recheck identical input with previous geometry | 16 | 2.494 | 2.643 |
| Extract 64 features | 16 | 9.213 | 10.707 |
| Initialize tracker and confirm e4 | 16 | 37.733 | 40.073 |
| UCI request to result | 80 | 103.021 | 103.671 |
| Study frame after first launch | 5 | 729.561 | 1,101.867 |
| Study analysis after first launch | 5 | 1,916.412 | 2,304.218 |
| Study shutdown after first launch | 5 | 33.609 | 34.727 |

## Second candidate · Windows x64 · 27 December 2026

The [raw timings](evidence/timings-f40ec69.json) and
[artifact record](evidence/candidate-f40ec69.json) both use `f40ec69`.
The same i9-13900HX host ran four periodic low-duty offscreen workloads.
Native compilation had finished. CPython 3.15.2 ran the source tools.
Study used the private CPython 3.15.3 build. See the earlier protocol
below for the fresh profile, 700 ms search, 32 MiB hash and one thread.
The separate UCI workload used a 100 ms limit.

| Workload | Samples | Median ms | p95 ms |
| --- | ---: | ---: | ---: |
| Locate 480 px Cburnett board in a 1080p frame | 16 | 39.439 | 41.234 |
| Recheck identical input with previous geometry | 16 | 2.594 | 2.818 |
| Extract 64 features | 16 | 9.624 | 11.002 |
| Initialize tracker and confirm e4 | 16 | 37.788 | 42.720 |
| UCI request to result | 80 | 103.001 | 103.810 |
| Study frame after first launch | 5 | 1,006.244 | 1,462.359 |
| Study analysis after first launch | 5 | 2,250.673 | 2,648.099 |
| Study shutdown after first launch | 5 | 34.301 | 38.720 |

In the first of six fresh Study processes the offscreen frame was ready
at 1,260.513 ms and the first result at 2,579.430 ms. The OS cache was
uncontrolled. Over six five-second idle intervals the application consumed
0.002082 CPU seconds per wall second. The engine recorded zero additional
CPU time. The respective median working sets after these intervals were
73.03 and 274.67 MiB, with private memory of 43.89 and 75.65 MiB.
Each engine exited with code zero. The local source Practice workload
uses a different NumPy build and measured much higher private memory.
Timing differences between revisions on a shared machine do not isolate
the effect of an individual change.

## Windows x64 review build · 27 December 2026

The [raw measurements](evidence/timings-51330ea.json) identify the source
and the embedded package. On the i9-13900HX host below, periodic offscreen
endurance checks continued during sampling. The source workload uses
CPython 3.15.2. The embedded runtime uses 3.15.3. There was no cache flush,
desktop capture or visible window. The [qualification record](evidence/candidate-51330ea.json)
lists the engine and artifact hashes and records the synthetic sweeps.

| Workload at `51330ea` | Samples | Median ms | p95 ms |
| --- | ---: | ---: | ---: |
| Locate a 480 px Cburnett board in 1080p | 16 | 55.244 | 56.999 |
| Recheck prior geometry on identical input | 16 | 2.470 | 2.598 |
| Extract features from 64 cells | 16 | 9.288 | 9.896 |
| Initialize tracker and confirm e4 over two frames | 16 | 36.944 | 38.842 |
| UCI request to result, 100 ms budget | 80 | 102.834 | 103.705 |
| First Study frame on subsequent launches | 5 | 1,040.208 | 1,215.782 |
| Initial Study result, three lines, 700 ms budget | 5 | 2,247.355 | 2,546.878 |
| Close Study and retire Stockfish | 5 | 33.244 | 35.228 |

For the 80 searches, median process CPU time was 15.625 ms in the
application and 93.75 ms in Stockfish. These counters are coarse on
Windows. The first fresh Study process produced a frame in 747.922 ms
and analysis in 1,951.334 ms. The six runs use a fresh data directory,
one engine thread and 32 MiB of hash. Across six roughly five-second
settled intervals the application consumed 0.002604 CPU seconds per
wall second and the engine recorded zero. The final working sets were
about 74 MiB for the instrumented application and 275 MiB for Stockfish.
Short samples cannot establish long-term memory behavior.

The earlier benchmark launch allocated a console host and failed its
ownership check on the first sample. Apply the driver at `aff3f83` when
reproducing these timings. The follow-up comparison alternated four
blocks of three launches in the order `6ab0bd0`, `51330ea`, `51330ea`,
`6ab0bd0`. Median shutdown took 33.761 and 34.013 ms respectively.
One earlier-build process needed 5,333 ms for its first frame. All twelve
raw times are retained. This small comparison provides no basis for a
startup speedup claim.

### External images

The [input and outcome table](evidence/recorded-51330ea.json) contains
public URLs, byte hashes, independent readings and measured regions.
No image or learned piece profile is redistributed. All visible main
diagrams were White below. Replaying the visible moves confirmed 11
placements. These examples informed fixes, so they are regression cases.

Of 22 images, six contained no board, one showed multiple boards and
one had transparency. Those eight inputs were rejected. The locator
found 13 of the remaining 14 single-board regions within three pixels
of the annotated geometry. It missed a 167 px marked JPEG. No unfamiliar
design in this set yielded a complete unregistered placement. The two
explicitly confirmed PGNdbkp and ChessMD opening references each
reproduced the starting position. Of five later images using those
designs, two yielded a unique match and two contained the correct match
among orientation choices. The 190 px example remained unreadable.
FEN and PGN are the preferred inputs where game state matters.

## Vision checkpoint · Windows x64 · 2026-12-25

Intel Core i9-13900HX with 32 logical processors, Windows 11 build 26300, standard
CPython 3.15.2, NumPy 2.5.5, opencv-python-headless 4.14.0.94, chess 1.11.2,
PySide6 Essentials and shiboken6 6.12.1. Stockfish 19 ran as a separate process.
Measurements describe one shared machine. Scheduling, power state, file caches and
security scanning can affect these numbers. No unrelated application was stopped.

The [preserved tree](evidence/bench-owner.json) is the owner's work at `9c77c7f`.
The [vision checkpoint](evidence/bench-vision.json) runs the same rendering of e4 on
a 480 px board at (480, 160) in a 1920 × 1080 source. Each cell is the median and
nearest-rank p95 in milliseconds over 16 trials unless stated otherwise. Read the
raw JSON for all samples, process CPU time and environment metadata.

| Operation | Preserved | Vision checkpoint |
| --- | ---: | ---: |
| First automatic window process, one trial | 1,665.3 | 1,518.2 |
| Subsequent window processes, five trials | 1,612.5 / 1,767.3 | 1,637.1 / 1,875.2 |
| Locate with no history | 694.848 / 769.382 | 82.046 / 97.734 |
| Recheck unchanged image with prior geometry | 0.264 / 0.509 | 3.149 / 3.290 |
| Compute 64 square features | 31.753 / 37.368 | 21.348 / 28.559 |
| Initialize tracker | 36.063 / 43.825 | 26.547 / 39.951 |
| Initialize and confirm e4 over two frames | 105.454 / 114.367 | 78.133 / 106.022 |
| Confirmed unchanged crop, 320 trials | 0.067 / 0.108 | 0.062 / 0.111 |
| Construct and validate starting board in chess, 320 trials | 0.006 / 0.007 | 0.006 / 0.007 |
| Engine creation and UCI handshake, one trial | 466.9 | 407.8 |
| Warm 100 ms MultiPV 3 including UCI | 103.252 / 115.560 | 103.860 / 108.810 |

The launch includes imports, offscreen widget construction, one event pass and
shutdown. File caches were left intact. These timings do not establish disk-cold
startup or first visible paint. Idle tests used three one-second Qt event loops
with tracking stopped. Parent CPU rounded to zero in both idle samples. After
vision work, the open window used 121.92 vs 109.18 MiB resident memory, 68 vs 35
threads and 524 vs 462 handles. One engine child appeared during UCI and none
remained at the end. Both exited 0. Parent resource samples exclude the child.

Profiling showed time spent in whole-image NumPy reductions, allocation and mask
generation. The locator now uses bounded palette counts, native range masks and
grid fitting. Sixteen fresh detections consumed 17.875 vs 2.156 parent CPU seconds.
The former fast recheck missed four-pixel movement and competing boards. The new
path hashes **all** source pixels before reusing geometry. Any change causes a scan.
The digest stays in memory for that source. No source image is written to disk.

[Thread trials](evidence/vis-threads.json) alternated 32, 1, 4, 2, 2, 4, 1 and 32
OpenCV threads over six independent detections per block at 1080p and 2160p.
Four threads reduced the CPU cost of these scans relative to 32, with comparable
or lower elapsed time. Application vision entry points cap the OpenCV pool at
four. The setting is local to the application. Feature extraction now computes
fractional masks, trading some CPU for recognition. Despite lower elapsed time
in this run, the 16 initialization and e4 confirmations consumed 2.25 vs 1.67
parent CPU seconds. Startup and UCI variation need repeated observations before
drawing conclusions. There is no throughput or latency guarantee.

## Recognition corpus

[First run](evidence/vision-grid1.json) and [retest](evidence/vision-grid3.json)
use 72 deterministic sequences. Two renderers, three palettes, both orientations
and six placements cover 240, 320, 401, 480, 625 and 864 px boards in 1024 × 768
to 3840 × 2160 images. A separately advanced legal board supplies the expected side,
position and four moves. Any incorrect or early transition fails a sequence.
The geometries are ground truth from the renderer, independent of the locator.

The initial run rejected 22 geometric sequences. Pale pieces disappeared under
a fixed contrast threshold, and resampling changed silhouettes between square
colors. Local contrast and fractional edge coverage recovered all 72 sequences
and 288 moves with at most one pixel of geometry error. Each run rejected all
seven negative inputs including competing boards and a covered king. Negative
acceptance requires both a location and successful tracker initialization.

This is development data. The Cburnett test and reference rendering share the
underlying artwork. The other set consists of simple asymmetric geometric shapes.
These results do not establish accuracy on unrelated artwork, arbitrary screen
contents, partly occluded games, physical DPI changes or unseen recorded sessions.
A static picture alone cannot prove hidden chess history.

### Compact recordings and Study redraws

The [paired evidence and raw timing samples](evidence/compact-recognition.json)
compare the `4a1e1e4` archive with the changes in `ab38472` on Windows
x64. Every clean crop in the compact comparison matched its archived
SHA-256 digest. The same seeded board, target square, center, radius,
paint and opacity identify each obstruction. The Cburnett artwork
is shared with the references. These are direct crops and several
fixtures guided development. They cannot establish accuracy on other
piece sets, arbitrary recordings or physical displays.

| Synthetic input | Result |
| --- | --- |
| Eight 128-ply sequences | 1,024 verified plies. Two observations per move, full position and stack checked. Flip every seven plies, resize every five, interrupt every 23. |
| Offscreen Study redraws | 768 verified transitions including 368 orientation changes. Rendered crops measured 296–1,408 px with device ratios from 1 to 2. Each trial supplies the earlier diagram's side, rights and orientation. |
| Compact, nonintegral cell pitch | 493 of 544 correct, up from 452. Both versions avoided wrong accepted labels. The remaining 51 refusals were all below 240 px. All 324 at 240 px and above in this sample were correct. |
| Opaque marks over black queens | All 544 rejected, up from 527. The other 17 previous reads named the pieces correctly under cover. |
| Small marks on 54 targets in 42 diagrams | 3,374 of 3,456 rejected. Six previous wrong-color readings now rejected. Of 85 correct labels under cover, 66 still read correctly. Another 16 were newly readable under cover. |

**Incomplete coverage.** The 82 marked stills that retained the right
labels still count as missed obstructions. Tracker replays of these
same inputs supplied explicit en passant information so unknown rights
could not mask a failure. With a same-size start, 65 suspended on the
unchanged diagram and 65 on a new move. Each test lacked a readable
starting frame in 17 cases. From a clear 480 px start, all 82 suspended
on a resize and all 82 suspended on a resize with rotation. These are
overlapping trials. A weak change, different background, ambiguous prior
piece or absent reference can still defeat temporal comparison. A
conservative pause can require returning to a clear earlier frame.

The paired CPU and elapsed-time experiment used two separate, warmed
CPython 3.15.2 workers with one OpenBLAS thread. The driver alternated
the order of the versions on each repeat. It timed tracker construction,
two e4 observations and their combined duration. Each size had 64 pairs.
No locator, rendering, I/O, engine time or desktop access is in that
interval. Four older, low-duty offscreen workloads were scheduled on the
host. CPU time is coarse on this machine. A paired change is the median
of the 64 differences.

| Side | Earlier median / p95 ms | Revised median / p95 ms | Paired change ms |
| ---: | ---: | ---: | ---: |
| 246 | 39.18 / 77.84 | 43.56 / 80.68 | +2.91 |
| 480 | 45.83 / 77.37 | 51.83 / 82.59 | +4.99 |
| 625 | 53.91 / 94.56 | 60.91 / 108.19 | +5.54 |

The new safety checks cost time. A separate profile of 36 sequences
showed 85 ms in whole-stroke comparison, 69 ms collecting per-piece
visibility data and 52 ms checking for colored marks. These instrumented
totals include function-call overhead. Keep them separate from timing
samples and release-build timings.

#### Reusing template calculations

The [three-version comparison](evidence/stroke-times.json) ran in a
separate session. Version A is `4a1e1e4`, B is `ab38472` and C is
`b3d6dd8`. Each version warmed its own process and used the same six
image digests. All six orderings ran 12 times at each size. The same
host, thread settings and workload apply. Compare within this session
because the first measurement had considerably more timing variation.

| Side | A median ms | B median ms | C median / p95 ms | Paired C − B ms | Paired C − A ms |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 246 | 31.86 | 34.54 | 34.58 / 36.34 | +0.02 | +2.66 |
| 480 | 37.61 | 41.69 | 40.11 / 41.70 | −1.62 | +2.39 |
| 625 | 43.16 | 47.14 | 45.79 / 48.28 | −0.97 | +2.88 |

The additional checks still cost time at each size. C recovered some
of it at 480 and 625 px, with little change at 246 px. Median paired CPU
deltas were zero at the available process clock resolution. Do not
infer a reduction in CPU usage or claim a change in physical screen
capture latency.

### Intermediate diagrams and hidden moves

In a recording, `e3 a6 e4` and `e4 a6` end with the same pieces on
the same squares. The player to move is different. A recording of a rook
leaving and returning can also rule out castling. A single unconfirmed
diagram can contradict a proposed move sequence even when it cannot
confirm a move by itself.

The [paired source trial](evidence/sequence-check-c925eae.json) ran
`tools/recording_matrix.py --sequences` from `c925eae` against clean Git
exports of `aef8c8e` and `c925eae`. The harness checks both colors, all
eight pawn files, both views and both highlight settings. Each group
uses the same final image with four different preceding streams. Ordered
input hashes matched across revisions.

| Stream | Held rc.4 | Corrected source |
| --- | --- | --- |
| Direct move or lifted piece | 128 correct | 128 unchanged |
| Conflicting diagram after one or two plies | 128 accepted with wrong turn | 128 suspended, verified history retained |

An additional 48 reproductions included rook returns in both orientations,
with continuous reading, an interruption, a change of view or no initial
mark. All 16 controls agreed. The other 32 required confirmation after
the change. These tests use generated images. If a recording omits all
evidence of a move, the resulting pieces may be indistinguishable. Use the
original PGN or supply the full position when history matters.

#### Locator crops during practice

The [window-level replay](evidence/paired-practice-78b6602.json)
checks the handoff between a location result and subsequent timer
ticks. Each run uses 512 cases and 4,608 crop reads. There are 224
distinct image streams. Some streams are presented both at a fixed
location and after a move, or with and without trusted highlights.
Every pair of runs matched on input hashes and capture counts.

| Observation | `bd25dde` | `78b6602` |
| --- | ---: | ---: |
| Correct two-ply continuations, out of 256 | 256 | 256 |
| Conflicting continuations suspended, out of 256 | 0 | 256 |
| Incorrect side sent for analysis | 256 | 0 |
| Stale result after a periodic crop | 256 | 0 |
| Premature new request before two timer votes | 0 | 0 |

The last two defects with nonzero counts on the old build overlapped
in 128 cases. The checks include the FEN and legal stack, saved text,
current indicator and requested engine position. The test sends a
previous result again after the intermediate crop. It uses real window
handlers with a simulated clock, board location, capture and engine
delivery. Both runs emitted the same Qt warning about a missing font
directory in the development wheels. No typography, native event
routing, live source or search latency is assessed by this replay.

### Skipping foreground work on quiet squares

A profile of 160 extractions attributed 572 of 1,737 ms to the
foreground mask. The new path tests all retained RGB bytes against
the measured background before creating floating-point arrays.
The margin leaves the contrast probe intact. The test reserves one
level for median rounding. The full path handles possible tint
corrections and non-byte data. The grid and obstruction checks still
run on the same bounded image as before.

The [raw pairs and input summary](evidence/feature-extraction.json)
compare the tracker at `860213b` with the revised extractor on the
same Windows 11 host. The process used CPython 3.15.2, OpenCV 4.14.0
with four threads, NumPy 2.5.5 and Qt offscreen. The same input went
to both versions in randomized order. Each column is a separate
statistic in milliseconds. The paired column gives the median of the
differences within each pair. Negative means faster.

| Set | Pairs | Earlier median | Revised median | Paired difference | Earlier p95 | Revised p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Study | 400 | 9.650 | 8.336 | −1.069 | 13.648 | 12.513 |
| Recolored tiles | 480 | 8.421 | 7.327 | −1.157 | 14.524 | 12.639 |
| JPEG | 64 | 8.456 | 7.970 | −0.315 | 10.040 | 11.485 |
| Noise | 32 | 7.912 | 8.936 | +0.289 | 18.134 | 20.423 |
| All | 976 | 8.866 | 7.764 | −1.067 | 13.862 | 12.873 |

Random noise rarely permits the shortcut. It pays for both the test
and the masks. JPEG artifacts can also prevent early classification.
The p95 increased in both small subsets. This is time spent inside
`BoardTracker.features`. Capture, search, orientation, move tracking
and Stockfish were outside the measurement.

For the matched trial, render each of the five `LINES` from
`tools/study_matrix.py` in each of its five `SCENES`. Reverse odd
zero-based lines. Also render each position in the slate palette
at 196, 244, 360, 480, 503 and 640 px. Round-trip the first two
positions in sage as JPEG quality 92 at 260 and 480 px. Add RGB
noise at 160 and 480 px using a fresh NumPy generator seeded with
the side length. Warm both paths once on each input. For 16 rounds
shuffle the inputs and then the order of the two calls on each input
with a single `random.Random(76588)` instance. Use nearest-rank p95.

Both paths also produced identical feature bytes or identical
exceptions on 666 different inputs, including boundary values,
strided and read-only arrays, check marks and fractional grids.
Both rejected 333 inputs in ordinary mode. All 666 matched in
reference-sheet mode. This checks equivalence. Recognition accuracy is measured separately.

### Exposure, orientation and localized changes

A manual reread can be interrupted by a mark on a piece. A board can also
flip and resize while a recording is paused. The [paired trials](evidence/exposure-recognition.json)
compare the earlier tracker with `25d240e` using one starting image, a clean
next frame and the same next frame with a small circle on a stationary
piece. Each case uses two observations. The expected transition comes from
python-chess. The generator uses 24 seeded games of 48 plies, half drawn
by the Study widget and half using independently placed Cburnett tiles.
These are direct lossless crops. They do not test the locator, a real display,
independent artwork or video compression.

| Lighting change | Correct clean transitions / 384 | Earlier stops with a successful control | Revised stops with a successful control |
| --- | ---: | ---: | ---: |
| Uniform shift | 340 | 212 | 309 |
| Different initial and final exposures | 338 | 198 | 307 |
| Small channel differences | 321 | 186 | 290 |
| Total | 999 | 596 | 906 |

All 1,152 image triples matched by SHA-256. The outcome on **every clean
control** was unchanged. The first frame was unclear in 23 cases and the
next clean frame was unclear in another 130. Exclude both from the paired
score. Of the 999 clean successes, **93 marks remained undetected**, down
from 403. Each produced the expected legal move, turn, orientation and
visible position. This still represents a missed interruption. The driver
returns 2 for incomplete results, including missed patches. Incorrect
moves, premature acceptance and broken evidence return 1. Do not generalize
these results to unseen sources. The trials informed development.

The renderer varied the direction of play, size and device scale. The
circles cover about 0.16 of the cell width in radius at 45% opacity with
black, white or dark gray paint. A separate grid moved one spot over a
queen through 25 nearby locations at each of three brightness settings.
After the fix all 75 variants suspended tracking. The independent ordinary
redraw workload still accepted 768 of 768 legal transitions. The grid is
a focused regression and does not add 75 independent boards to the table.

#### Palette changes and local contrast

The [paired recordings and independent checks](evidence/palette-changes.json)
use lossless synthetic crops with known starting state. A stationary piece
can lose its highlight even when the board also rotates, resizes or changes
color. The detector separates a possible background blend from the change
in the glyph. A stroke can darken along one edge and lighten along the
other during scaling. A narrow residual across one or two rows or columns
needs supporting evidence of a concentrated, signed light change.

The `--palette` workload uses six seeded games and 48 moves per game.
All 288 clean frames advanced by exactly one legal move on the second
read in both versions. The paired copy adds a circular mark at half
opacity using near-white or near-black ink on a stationary piece. The
old destination is preferred if it still holds the same piece. The
underlying Cburnett artwork is shared across the palettes.

| Input pair | Clear successes | Suspended at `434f376` | Suspended after correction | Missed marks |
| --- | ---: | ---: | ---: | ---: |
| Last-move colors to a plain palette | 96 | 67 | 94 | 2 |
| Different palettes at 480 px | 96 | 76 | 95 | 1 |
| Different palettes and board sizes | 96 | 49 | 82 | 14 |
| Total | 288 | 192 | 271 | 17 |

Every RGB triple matched by SHA-256. This is **incomplete** (exit 2).
A legal move under a visible mark still counts as a missed interruption.
Two earlier versions illustrate the trade-off. One stopped at ply 90
of seed 602 when the h8 rook changed size. A stricter check removed
that error but still stopped after 1.h3 b6 on a 253 to 312 px switch.
Both cases have dedicated regression tests. The first version caught two more marks on the 288 pairs
but failed the ordinary game replay.

The reviewer independently fixed 178 frames before the first change.
In 84 matched trials with oblique marks, the number of suspensions rose
from 53 at `c50f75b` to 68 at `434f376`. After examining those misses
we used the same images for regression. The final replay suspended
all 84, recovered on all 84 clean returns and passed all 84 controls.
This last result is specific to the reviewed cases.

The same revision preserved the 999 clean successes from the separate
1,152-case exposure trial above. Suspensions with a successful control
increased from 906 to 930, leaving 69 misses. All 768 ordinary redraws
and the 1,024 moves across eight games passed.

A separate check paired known piece labels at different sizes. Each
position used four styles at each size in both directions between sizes.
The corrected comparison flagged no clean retinted pieces in 12,672
pairs across 12 sizes, 19,200 pairs across 16 sizes and 29,568 pairs
across 22 additional sizes. The first two sets informed development.
The third set used four different positions at 243–819 px. These are
comparisons within a detection stage. They omit location search, glyph
classification, legal tracking and any real display.

#### Cost of checking a shifted image

Compare `86493cf` with `25d240e` on this host. Both used CPython 3.15.2,
NumPy 2.5.5, OpenCV 4.14.0 with up to four threads and offscreen Qt 6.12.1.
The dedicated workers requested a single BLAS thread. Four earlier
low-duty offscreen tests were still scheduled. A trial initializes a
tracker and observes two identical frames after one move. Three sizes
show e2–e4. The last task uses a6–c8 with a rotation, a change from
480 to 196 px and an RGB offset of −6. There is no screen capture,
location search, disk access or engine in the timed interval.

The [timing data](evidence/exposure-latency.json) include both experiments.
Eight blocks of eight pairs per size gave conflicting results between
blocks. The second experiment kept one warm process per version.
A balanced random order determined which worker ran first. The controller
sent the two requests consecutively. The 64 pairs per size
in this second run gave the following times in milliseconds. Median paired
differences are calculated before summarizing and can differ from the
difference of the medians.

| Input | Earlier median / p95 | Revised median / p95 | Median paired change | Isolated check change |
| --- | ---: | ---: | ---: | ---: |
| 246 px | 67.33 / 89.88 | 76.15 / 90.02 | +3.86 | +0.10 |
| 480 px | 81.25 / 107.83 | 81.63 / 109.03 | +1.35 | +0.13 |
| 625 px | 88.39 / 128.51 | 92.07 / 130.32 | +3.08 | +0.14 |
| Resize and flip | 83.10 / 107.18 | 86.09 / 106.74 | +2.69 | +0.54 |

The [isolated check](evidence/exposure-detail.json) used the same eight
image hashes, precomputed features, 48 paired batches of eight in a
single process, and the archived visibility modules. It timed two
sample extractions and one comparison, including the work previously
skipped when no colors matched. Profiling 128 revised comparisons plus
256 extractions attributed 138 ms to sample construction and 56 ms to
patch checks. The two full experiments differed in sign and showed wide
variation. The added inspection has a measurable cost. These trials
support no overall speedup claim.

#### Matching pieces in the same frame

[Paired measurements](evidence/piece-copies.json) compare `b19b158` and
`91a5287` on Windows x64. A small mark on a rook or pawn could survive a
redraw and two observations. The built-in set uses the same drawing for
each instance of a piece and color. Compare the 22 × 22 interiors only
on matching backgrounds. A strong, concentrated difference outside the
label corners suspends the read without deciding which copy changed.
A lone piece, differently tinted squares or matching damage on both
copies can defeat this check. User-trained pieces still use the usual
temporal and stroke checks.

| Direct crops | Clean controls accepted | Previous misses | Revised misses |
| --- | ---: | ---: | ---: |
| Palette or highlight change | 288 / 288 | 17 | 14 |
| Exposure and size change | 999 / 1,152 | 69 | 42 |
| Angled marks on fixed, redrawn and Study boards | 287 / 288 | 10 | 9 |

Only controls with the correct move, resulting state, orientation and
stack count toward detection. All three paired workloads exited 2.
No formerly detected mark was lost. All 1,024 ordinary plies and 768
clean redraws passed. The compact interruption workload still returned
2 with 27 out of 54 clean targets declined. All 82 patches accepted by
the independent symbol check suspended on resize and reversal. With the
same geometry, 65 suspended and 17 had an unreadable starting frame.

The angled marks use 12 other seeded games. Freeze the input before
classification and alternate a diagonal stripe and an ellipse at 35%,
55% or 80% opacity. The `--oblique` driver at `b8159cb` produced the
same 288 input hashes, patch specifications and outcomes as the separate
probe. These are controlled offscreen tests using the reference artwork.

On the 287 clean angled-test controls, alternate old/new and new/old
for two pairs per position. Time construction and both observations,
excluding image generation and engine work. Keep separate template
caches, with 1,156 hits and two misses each. Combined median time rose
from 40.063 to 40.727 ms and p95 from 48.175 to 48.843 ms. The first
trial shared a cache and showed order effects. The second isolates
the caches but still shares the host. Treat this as a local cost
estimate. It does not measure screen-to-result latency.

#### New paint inside one piece

The [small-area measurements](evidence/small-ink.json) compare
`b8159cb` with `fb2d985` on the same host and inputs. A queen with no
second copy could retain its outline under a partial cover. The revised
check looks for a small interior region with four exactly flat 3 × 3
neighborhoods. Check that the color is absent from other flat areas
outside the tile. Only apply this veto to the built-in drawings. A custom
queen with an intentional accent still followed the recorded move.

| Direct crops at `fb2d985` | Matched controls | Newly suspended | Still missed |
| --- | ---: | ---: | ---: |
| Palette and highlights | 288 | 13 | 1 |
| Exposure and size | 999 | 12 | 30 |
| Angled marks | 287 | 6 | 3 |

Each group returned 2. All earlier successful controls and suspensions
remained intact. The ordinary, redraw and compact interruption data
matched their earlier hashes. Of 4,176 additional clean renderings,
170 failed other extraction checks. None of the other 4,006 triggered
the new veto. This last trial checks the extracted features alone.

On 144 prepared frames, ignoring duplicate fills earlier reduced
the median cost of inspecting ink from 1.299 to 1.094 ms compared
with the first implementation. For construction and two observations,
the 574 pairs with independent caches gave a median of 41.770 ms before
the small-area change and 41.873 ms after. P95 went from 50.151 to
50.281 ms. The median of paired differences was −0.139 ms. The
measurement does not establish a general speedup or slowdown.

A separate Study check wrote four paired examples with and without
margins and reopened each through the image loader. All 48 crops had
the expected bounds. The eight clean PNGs and eight clean JPEGs at
quality 98 each produced two unique readings and six choices including
the expected position. All eight covered PNGs were refused. Four
covered JPEGs at 98 were offered for import. At quality 90 the reader
declined three clean frames and missed one cover. The figures describe
these examples and the specific Qt encoder. They provide no general
JPEG quality cutoff.

### Compressed diagrams

The [repeat on `336665c`](evidence/compressed-ink.json) used the same 48
files. All crops were exact. All eight marked JPEGs at quality 98
were refused, compared with four before. Each of the eight clean
copies still offered the right board and orientation. Six required
a choice. PNG results and quality 90 results were unchanged. At
quality 90 the queen with a 41 px top margin still passed with a
mark, and three clean diagrams were unavailable. Another test
shows a marked knight on a selected board getting through at
quality 96 and being blocked at 98. Prefer an unobstructed lossless
recording and confirm the placement before starting analysis.

In a separate OpenCV check, encode all three inputs of each angled
case with JPEG quality 90 for cases 0 and 1 in each group of four
and 98 for cases 2 and 3. The same 234 clean moves passed in both
versions. Count a suspension only if the clean pair succeeded.

| JPEG quality | Clean confirmed | Unclear start or move | Prior suspensions | Revised suspensions | Missed marks |
| --- | ---: | ---: | ---: | ---: | ---: |
| 90 | 97 | 47 | 92 | 93 | 4 |
| 98 | 137 | 7 | 131 | 132 | 5 |

The additional check costs time. With separate template caches and
reversed order on the second repetition, median elapsed time across
468 clean runs went from 52.77 to 57.78 ms for a new tracker and two
reads. The 95th percentile went from 67.85 to 72.17 ms. This measures
local recognition on compressed images, excluding the codec, UI and
engine. The misses preclude a general guarantee for covered positions.

### Castling after a return to the opening

The [paired check](evidence/castling-and-rewinds.json) offers the same
64 scenarios to two source archives. Knights make room for one or both
rooks to leave and return. Use all 16 castling combinations, both
orientations and two ways of arriving at the position. One begins on
a fresh marked frame. The other follows all 16 plies, sees a preview
of another knight move, then returns across a gap. The two orientations
exercise a blank read and a turn-only read respectively.

| Source | Held for confirmation | White and Black checks after explicit rights | Actual frame reads |
| --- | ---: | ---: | ---: |
| `7b7f6cc` | 0 / 64 | 128 / 128 | 3,552 |
| `e032419` | 64 / 64 | 128 / 128 | 3,424 |

Each version consumed 34 distinct streams. The first sight of the
marked position looks the same across all 16 combinations in each
orientation. The revised reader skipped two extra reads per case while
blocked. The controls check for premature readiness or analysis before
accepting an explicit answer. After developing the pieces, check the
legal castling moves on the tracker, the position sent to the worker
and the saved game reopened in Study. Qt ran offscreen with simulated
captures and intercepted worker starts. The earlier 512 practice cases
also reproduced byte for byte on the corrected source.

To test whether a glimpse could be a continuation, it suffices to
check moves between changed squares. A previous placement cannot
require another capture or pawn push to reach it going forward. The
restricted check agreed with full one- and two-ply enumeration on
3,919 comparisons, including 275 historical diagrams and six pairs
in which both sides castled. The paired timing used four position
pairs in both orientations with 16 repetitions, alternating execution
order and clearing the transition index. Median time fell from
1.670 to 0.099 ms and p95 from 7.506 to 0.156 ms. The exhaustive
prototype indexed up to 1,883 paths. The new check creates no index.
This comparison measures only the new decision on a cold cache.

Neither a new source nor a still image can establish a full history.
Some genuine rewinds still need a manual read. For example, going
back to marked `1...e5` in a recording of `1. e4 e5 2. Nf3 Nf6` and
then returning to `2...Nf6` can leave the reader paused.

### Offscreen study board

The [first run](evidence/studio-holdout1.json) rejected all 50 positive images.
A one-file shift looked like a second grid because the margin resembled a tile
color. Requiring alternation within every rank and file located the correct
board. A second problem remained at high DPI. Large white queens lost pale
interior details and failed the color margin. Area sampling to the reference
scale before feature extraction recovered the distinction.

The [retest](evidence/studio-holdout3.json) rendered the actual study widget,
including coordinates, a neutral bar, highlights and the check warning. Five
scenes cover different offsets, 100%, 125%, 150% and 200% logical scales, PNG
and a quality-94 JPEG. The known games include a start, a double push, a
Queen's Gambit position, a capture and checkmate, each in both orientations.
Forty cases returned one correct placement and orientation, ten post-capture
cases retained both plausible choices, and none returned a wrong position.
Thirty of the fifty required confirmation of the turn. All 30 obscured images
were rejected. The positive-file decode and recognition mean was 119.86 ms on
this run. This corpus now informs development and uses the same artwork as
the reference. Independent real-world accuracy remains unmeasured.

### Obstruction and recovery

The [pre-fix tracker](evidence/visibility-original.json) at `c602be6` and
the [retest](evidence/visibility-checked.json) use the same 120 sequences.
Each starts with a synthetic opening of known orientation, presents an
obstruction for three frames, checks recovery, then covers the position
after e4. A move under cover or after only one clear frame fails the
sequence. A second clear frame must confirm exactly e4. Ten patches include
a full empty tile, a title strip and light, dark, black and white panels.
Two renderers, both orientations and sizes of 271, 487 and 779 px exercise
the tracker directly. This test supplies the board crop. It does not test
desktop capture, location or how an unfamiliar set is confirmed by a user.

Originally 63 sequences passed, 37 advanced while covered and 20 could not
calibrate the 271 px geometric opening. All 120 passed after separating
visibility from classification, checking both observations, aligning
fractional cells and rejecting unexplained paint. A quality-83 JPEG with
last-move highlights and a simulated circular notification are additional
regressions. These are development cases. Small, transparent or textured
obstructions, or ones matching a legitimate shape and color, can still
be indistinguishable. Verify uncertain positions against a known game.

An independent reviewer then found a dark circular notification that
still resembled the knight underneath. A [second set of 120 sequences](evidence/badges-original.json)
on `018e5b3` exposed 50 moves committed under cover. These use the same
e4 and recovery checks with 271, 480 and 779 px crops. Ten opaque badges
have contrasting strokes and different sizes, colors and placements.
In the [retest](evidence/badges-checked.json), all 120 passed. The check
looks for a locally uniform patch of unfamiliar ink amid existing piece
colors. A first attempt broke seven endgame cases. A lone king can be the
only remaining piece of its color. The revised check tolerates two solid
ink colors even if one is unique. A two-color obstruction may escape this
check. These synthetic tests cannot estimate its prevalence in practice.

### Promotions under cover

An independent review found a black bishop promotion that was saved as a
knight under a circular mark. The wrong move remained after the frame cleared.
Two legal moves can differ only in the chosen piece. The
[comparison at `1c16a8c`](evidence/promotions-before.json) uses the same
fixture driver as the [retest](evidence/promotions-checked.json). Each of
320 scenarios combines a push or capture, a promotion to queen, rook,
bishop or knight, either color, either orientation, two sets and five sizes
from 240 to 779 px. The custom set uses a separate reference opening. The
turn and orientation are supplied. This measures cropped diagrams and
legal tracking, excluding location and automatic orientation.

Each scenario first obscures the new piece with a badge in its own fill
color, including a contrasting stroke. Two radii cover 24.5% and 33.5%
of a square's width from the badge center. An obscured import, a
confirmation while covered or an incorrect recovery counts as a failure.
On the first confirmed move the scenario stops, since the previous
position has already been lost. Of 155 original failures, 17 confirmed a
different piece and 138 confirmed the expected move under cover. The first
revision still accepted 22 covered white pieces. The revised tracker
requires the central pattern of dark strokes to agree with the reference.
All 320 scenarios now reject both obstructions and recover the exact move
on the second clean frame. These cases informed tuning. They provide no
guarantee against unseen shapes or an obstruction that resembles valid
artwork. A 271 px sage diagram encoded as quality-83 JPEG can still be
rejected. Prefer a larger lossless image or import the FEN.

### Similar custom pieces

A reviewer placed a small light dot near the edge of a geometric bishop.
The tracker committed a rook promotion and analyzed a position that was
actually drawn by insufficient material. This is a different condition
from a central obstruction. A [second comparison](evidence/edge-marks-before.json)
at `7a288c5` covers 176 scenarios on the geometric set with a separate,
oppositely oriented reference. Each uses four dot sizes, scaled from
radii of 3–6 px on a 480 px board. The test varies both orientations,
both sides, all promotion pieces and eleven sizes from 240 to 1,039 px.
The first confirmed move ends the trial. Of 148 premature confirmations,
64 chose the wrong piece. An import made the same mistakes.

For two close matches the tracker now compares the observed outline
with the reference range over each 2 × 2 neighborhood of the 24 × 24
samples. The [retest](evidence/edge-marks-checked.json) rejected every
marked image and recovered the right move in all 176 scenarios. These
are development cases. A subtle difference that looks exactly like a
valid piece can still escape detection. Small, compressed custom sets
may need a clearer image.

### Cost of the visibility checks

Two consecutive runs of the original 16-sample harness used the same
480 px board and engine on the shared Windows host. The raw
[pre-check sample](evidence/ink-bench-pre.json) used `c602be6`. The
[visibility sample](evidence/ink-bench-trial.json) includes the recovery
and ink checks. Median feature extraction rose from 15.423 to 19.698 ms
and an initialization plus two e4 observations rose from 53.246 to
64.193 ms. An unchanged crop took 0.028 and 0.030 ms respectively.
Five profiled calls spent 17.69 ms in visibility checks including the
two flat-region tests. Foreground extraction across 320 tiles took
45.81 ms. These are cumulative profiler timings including instrumentation.

The second sample also contained engine timings of 424.668, 286.369 and
185.138 ms with a 100 ms move budget. The two inputs used identical
analysis and engine logic. The anomaly has no established cause.
In a [separate 80-search diagnostic](evidence/uci-trace1.json) the median
total was 102.870 ms and p95 was 103.816 ms. Median time before sending
`go` was 0.529 ms. From sending to observing `bestmove` it was 100.424 ms.
The remaining work took 1.900 ms at the median. The largest total was
106.83 ms. Stockfish exited with code zero. CPU counters for the child and
application have coarse resolution on this host. This trace exercises
the Python worker synchronously on one warmed-up UCI connection. It
excludes GUI delivery and does not rule out intermittent scheduling delays.

### Batching square samples

The tracker now reduces corner and side samples for equally sized cells
together, computes the RGB maximum and mean without a general channel
reduction, and skips connected components if their combined area is below
the existing minimum. An uneven grid still samples each tile separately.
The [same 16-trial harness](evidence/ink-bench-batched.json) measured
8.858 ms for features and 33.797 ms for initializing and confirming e4.
The unchanged crop median was 0.027 ms. This sample's 100 ms UCI p95 was
106.081 ms.

An additional comparison loaded the tracker at `6294d3c` and its successor
in one interpreter. The [first experiment](evidence/ink-paired-first.json)
exposed an artifact. Alternating the extractor function evicted the only
cached reference sheet, putting rendering in every other transition.
Exclude those transition timings from the speed comparison. In the
[controlled run](evidence/ink-paired-prepared.json) the two independent
template banks matched element for element before use. Each implementation
had three untimed warmups. The first pair ran the earlier implementation
first. The order reversed with every subsequent pair.

| 40 pairs, 480 px Cburnett | Previous median / p95 ms | Batched median / p95 ms | Sum of parent CPU seconds, previous / batched |
| --- | ---: | ---: | ---: |
| Features after e4 | 18.436 / 19.216 | 9.411 / 9.862 | 1.281 / 0.781 |
| Initialize from opening and verify e4 twice | 60.653 / 62.210 | 33.329 / 34.804 | 4.484 / 2.359 |

Both operations were faster in each of the 40 pairs on this machine.
The [byte comparison](evidence/feature-parity.json) matched all 114 arrays
and 322 rejection messages. It used 15 sizes from 160 to 864 px, two
renderers, both orientations, panels, badges, highlights, JPEG and seeded
non-contiguous RGB and RGBA reference buffers. These inputs include
deliberately invalid images. The rejection count is a parity check and
does not measure accuracy.

## Offline study · Windows x64 · 2026-12-25

The [source sample](evidence/study-source.json) identifies the application files
at `ee8e496` by SHA-256. The driver starts each isolated CPython 3.15.2 process
with a new data directory. The first marker includes module loading, Qt startup
and rendering the study window to its own buffer. The second includes the 125 ms
debounce, verified Stockfish 19 startup and the initial three-line analysis with
700 ms, one thread and a 32 MiB hash. Close ends after the window and session
retire. Each launch produced a matching score, starting board and three markers.
Every child exited 0. The first attempt at instrumentation read engine metadata
too late and produced no qualifying sample. File caches were left intact.

| Elapsed since process launch unless stated | First run | Next five median | Next five p95 |
| --- | ---: | ---: | ---: |
| First offscreen frame | 814 ms | 1,302 ms | 1,492 ms |
| First analysis delivered | 1,943 ms | 2,424 ms | 2,632 ms |
| Close and retire, duration | 17.2 ms | 17.7 ms | 18.7 ms |

Resource sampling started after startup with psutil 7.2.2. Across six settled
idle intervals totaling 30.007 s, Windows recorded 0.03125 CPU seconds in the
app and zero in Stockfish at the resolution of its counters. Median resident
memory at interval end was 78.4 MiB for the app and 207.9 MiB for the engine.
Median private memory was 49.2 and 75.7 MiB respectively. The app had five
threads and 246–247 handles, the child two threads and 108 handles. These
short observations cannot establish long-run stability or disk-cold startup.
The machine also hosted ongoing low-rate stability tests.

Nine repetitions at each length used the same deterministic legal history
(seed 1472). A full replay of 2,048 plies took a median 71.292 ms. Validation
after an already verified prefix took 2.068 ms for the next ply and 0.275 ms
for a step back. At 80 plies the medians were 1.125, 0.187 and 0.097 ms.
File import still validates from the root. These measurements exclude rendering,
disk I/O and engine time.

### Candidate consistency

A 125 ms Sicilian search ended with depths 13, 13 and 12. The new best move
was absent from the complete depth-12 sweep. The first check therefore found
only two candidates for the study board. A recorded test now reproduces that
cutoff. Study compares the three fully scored depth-12 lines while practice
retains the two newer lines. Neither view borrows the other's scores.

The [post-fix engine run](evidence/engine-sweeps.json) covers ten positions
including castling, en passant, promotions, forced mates for both colors and
an imminent 75-move draw. Three time budgets and three requested strength
settings produced 81 three-line comparisons and nine one-legal-move results
in 16.755 s. The 3500 request falls back to full strength when above the
engine's Elo range. Each row stores move, depth, displayed White score and
principal variation. The check compares exact mover-relative scores before
rounding, replays every displayed line and checks orderly shutdown. Search
timing and exact choices can vary. This is separate from the earlier sample.

### Pawn validation

The [paired samples](evidence/pawn-paired.json) compare `22c4ccb` to the
shared pawn origin check. For each of 48 games from the standard position
use the same `random.Random(213006)` stream. Choose from
`tuple(board.legal_moves)` until game over or 125 plies and keep a
stack-free copy after each move. Both validators accepted all 5,660
positions. Of those, 2,682 had multiple friendly pawns on one file.

Alternate the two implementations of `valid_diagram` per pass and drop
the first pair. The median of 12 pass means rose from **5.00 to 16.74 µs**
per position overall and from **4.20 to 19.55 µs** on the doubled-pawn
subset. The new check assigns a distinct origin to each surviving pawn
and bounds captures by missing opposing pieces. It adds work at the
position boundary. These are local timings excluding move generation,
full history replay, image processing and engine search.

## Candidate labels on compact boards

The [paired geometry checks](evidence/score-labels.json) use the same 37
positions, seeded legal choices, two orientations and 10, 13 and 20 px fonts.
They include three special cases and positions reached in the Italian game
example. Standard uses five square sizes from 26 to 73 px. Wide uses nine sizes
with deliberately long signed values. All scores are synthetic. The baseline
is `593c143` with only the measurement script added.

| Workload | Labels | Touch a piece area | Cover its center | Cover arrow endpoints | More than two squares away |
| --- | ---: | ---: | ---: | ---: | ---: |
| Standard · baseline | 3,330 | 1,424 | 430 | 0 | 132 |
| Standard · revised | 3,330 | 85 | 39 | 0 | 27 |
| Wide · baseline | 5,994 | 3,301 | 1,415 | 4 | 468 |
| Wide · revised | 5,994 | 535 | 239 | 0 | 141 |

For each label we check a central rectangle 72% as wide and tall as each
occupied square. A distant label has an edge more than two squares from
the arrow tip along at least one axis. The checks also found no missing
labels, label pairs intersecting, insufficient text widths or boxes outside
the board. These are geometry checks. They cannot measure human readability.
In the standard workload, two of 1,110 default-size labels touched a piece
area and none reached its center. The 20 px setting accounts for the other
83 contacts. Selecting a piece temporarily clears the arrows and labels.
The evaluation and ranked list remain available beside the board.

### Protecting kings and reducing layout cost

A second [paired comparison](evidence/score-labels-update.json) compares
`67e0e2f` with `7c6222a`. The earlier geometry counts above refer to the
first revision. The second comparison also checks contacts with each
king's central 72% rectangle. It used the same test cases with the same
font in one offscreen process, in baseline, revised, revised, baseline
order. Each revision repeated its geometry counts exactly.

| Cases | Before and after | Touch artwork | Cover center | Touch king | Distant | Median ms per layout |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1,110 standard | Before | 85 | 39 | 10 | 27 | 0.739–0.766 |
| 1,110 standard | After | 52 | 17 | 0 | 27 | 0.483–0.491 |
| 1,998 long scores | Before | 535 | 239 | 29 | 141 | 0.936–0.938 |
| 1,998 long scores | After | 414 | 134 | 0 | 127 | 0.579–0.580 |

The standard workload covers 3,330 labels and the long workload covers
5,994. Both kept every label within the board without clipping or covering
another score or arrow endpoint. The standard workload had no artwork
contacts at 10 or 13 px after this change. Large text can still obscure
other pieces. Selecting a piece temporarily clears the markers.

The timer wraps marker calculation and building the piece map. It excludes
painting and engine analysis. Profiling found repeated point containment
checks across Python and Qt. The new layout converts point coordinates
once and tries additional placements only for crowded positions. A
two-worker compiler and two stability checks ran concurrently. Each
range shows the two process-local medians on this host.

A separate 3,600-case check uses seed 26122026 and 11 font sizes from
10 to 20 px. Half the boards are flipped. Of 10,800 scores, 453 touched
artwork, 99 covered a piece center, 135 were distant and none touched a
king. No label was lost or clipped, overlapped another label or covered an
arrow endpoint. These samples cannot guarantee all legal positions will fit.

### Keyboard focus and crowded score labels

The [third comparison](evidence/score-legibility-4663304.json) uses the
same 6,708 layouts at `f40ec69` and `4663304`. It adds an independent
intersection measurement. For each score rectangle, clip the centerline
of every arrow to its interior. A count is one score and arrow pair.
A tangent contributes zero. This detects a label crossing a shaft even
when both endpoints remain visible. It does not measure every pixel of
an arrowhead or determine what a person perceives.

| Metric across 20,124 scores | Before | After |
| --- | ---: | ---: |
| Cross another arrow | 856 | 487 |
| Cover at least half another arrow's centerline | 47 | 28 |
| Cross their own arrow | 554 | 237 |
| Another tip is closer by over half a square | 1,087 | 869 |
| Touch a piece's central 72% rectangle | 919 | 867 |
| Cover a piece center | 250 | 137 |
| Over two squares from own tip on either axis | 289 | 234 |
| Lost, clipped, overlapping another score, over a king or covering an endpoint | 0 | 0 |

Both repeats per version had identical geometry. The driver used one
Windows x64 process, CPython 3.15.2, offscreen Qt 6.12.1 and Segoe UI.
The two medians for 1,110 standard cases were 0.437 and 0.833 ms before,
0.392 and 0.833 ms after. For the 1,998 wide-score cases the medians were
0.826 and 0.939 ms before, 0.838 and 0.915 ms after. In the 3,600 seeded
cases they were 0.656 and 0.537 ms before, 0.572 and 0.457 ms after.
Four periodic endurance checks were active. The timing spread limits
any conclusion about speed. The evidence supports a reduction in
geometric conflicts.

An additional 6,000 legal positions from seed 909464 helped refine
the change. Other-arrow crossings fell from 748 to 372. The longest
tip-to-label distance in that set fell from 3.53 to 2.95 squares.
On a 26 px board grid with two promotions and 20 px text, one
label in the original set remains 4.48 squares from its arrow.
Use the rank, color and side panel together. Reducing the label size
or the number of candidates helps on short displays.

In a separate offscreen rendering comparison, simulated focus on f3
in the opening and b2 in a crowded position obscured 747 of 4,608
bright score pixels across 20 captures. After the change it obscured
none. Both coordinate margins identify the cursor. This checked two
orientations and five device pixel ratios from 1 to 2. Native focus
routing and screen readers still need a desktop test.

## Thread limits for Windows source setup

The [wheel measurements](evidence/source-numpy-threads.json) use the
source at `f40ec69`, a fresh process for each observation group and
the pinned NumPy wheels. Windows private memory was unexpectedly high
even before processing the Practice fixtures. Isolating
NumPy import reproduced the difference. In the first comparison each
Python version from 3.11 through 3.15 ran four times in ABBA order.
A had no thread options. B set `OPENBLAS_NUM_THREADS=1` before launch.

| Process medians across ten launches per setting | A | B |
| --- | ---: | ---: |
| Private memory immediately after import | 766.02 MiB | 26.62 MiB |
| Threads immediately after import | 24 | 1 |
| Private memory after recognition | 801.79 MiB | 61.83 MiB |
| Resident working set after recognition | 91.08 MiB | 89.04 MiB |
| Threads after recognition | 29 | 6 |

These are per-process measurements on the 32-logical-processor host.
Private committed memory differs from resident memory. For each process
one warmup preceded six samples. Every sample located the same board in
1080p and confirmed the same e4 transition. The initial 60 samples per
setting had median location times of 43.018 and 42.559 ms but p95 of
50.202 and 61.807 ms. A second trial with 192 samples per setting
also had a higher p95 with B. Some whole process runs were slower than
their neighbors.

For [closer timing comparisons](evidence/numpy-windows-pairs.json),
two warmed processes alternated each measurement without overlap, with
112 pairs per interpreter. The median paired change in combined time
was +0.843 ms on 3.11 and −0.141 ms on 3.15. Location p95 increased
from 96.998 to 103.217 ms and from 47.212 to 50.861 ms respectively.
These are noisy shared-host samples. Keep the slower tail visible and
monitor it on representative hardware. The benefit is lower private
memory and fewer threads. No speedup is claimed.

`install.bat`, `run_auto.bat` and `run_study.bat` apply this default
inside their existing local scope. Explicit settings for
[OpenBLAS](https://www.openmathlib.org/OpenBLAS/docs/runtime_variables/)
or OpenMP take precedence. Direct Python invocations and the
standalone build are unaffected. To compare with the source benchmark
below, use two fresh PowerShell processes. Leave the first unchanged
and set `$env:OPENBLAS_NUM_THREADS='1'` only in the second. Give each
run a fresh output directory and check for pre-existing limits.
Stockfish's search threads are controlled separately.

## Native NumPy and piece scoring

The [first run](evidence/numpy-paired-load.json) and
[repeat without a compiler](evidence/numpy-paired.json) compared the
NumPy 2.5.5 wheel with a local MSVC build using NumPy's internal BLAS
and LAPACK. These were two instrumented pilots with the code from
`51330ea`, identical patched Qt and identical OpenCV. Their manifests
differed only in the numerical modules, wheel notices and checksums.
Both ran four fresh processes per variant, alternating ABBA then BAAB,
with 12 samples per process. Two offscreen endurance trials continued.
The images, 64 features, costs and final FEN matched across all 16
processes. The largest absolute error in supplementary seeded solve,
SVD and FFT round trips was below 1.5 × 10⁻¹³.

| Workload | Wheel median ms | Source median ms | Wheel p95 ms | Source p95 ms |
| --- | ---: | ---: | ---: | ---: |
| Find board in 1080p | 54.902 | 57.551 | 62.270 | 64.331 |
| Recheck geometry | 2.792 | 2.756 | 4.107 | 3.760 |
| Extract features | 9.974 | 10.268 | 13.619 | 13.180 |
| Score new samples | 0.841 | 0.899 | 1.025 | 1.027 |
| Initialize and confirm e4 | 36.440 | 38.028 | 40.996 | 41.026 |
| Repeat identical board | 0.064 | 0.069 | 0.088 | 0.077 |

This table uses the second run. The first run under compiler load had
median search times of 65.953 and 67.734 ms. Search was slower in both
source trials. The profiles show most time in OpenCV component labeling,
range tests and grid fitting. Both builds used X86_V2 and dispatched
X86_V3. No direct BLAS call was found in the search loop. These timings
do not isolate a library cause.

### Piece scoring follow-up

An [initial pilot](evidence/tracker-paired.json) sped up the two-channel
weighting. Review found a missing shape check and different rounding for
strided input. The [corrected comparison](evidence/tracker-paired-reviewed.json)
uses the same private source-built runtime in both arms, with just
`tracker.py` changed from `a92012e`. It loads the same updated
`positions.py` in both. Each record identifies the pilot inventory and
the two external module hashes. The corrected run precedes an additional
guard on absent frames. The numbers below apply to the measured kernels.

| Workload | Prior median ms | Revised median ms | Prior p95 ms | Revised p95 ms |
| --- | ---: | ---: | ---: | ---: |
| New features against current templates | 0.877 | 0.682 | 1.040 | 0.804 |
| Prepare templates and score | 2.000 | 1.135 | 2.425 | 1.353 |
| Initialize and confirm e4 | 39.500 | 39.047 | 49.713 | 48.517 |
| Repeat identical board | 0.075 | 0.079 | 0.090 | 0.114 |

The scoring trials used 12 and four operations per sample respectively.
The full-tracker results varied between processes, including a 0.005 ms
increase on the repeat path which bypasses scoring. There was concurrent
compilation. The measured improvements concern the two scoring operations.
A separate comparison checked all 1,267,200 scores and the brightness
vectors byte for byte on 25 template banks and 66 boards or generated
feature arrays. Repeating this check after the guard preserved every value.

## Engine file and frame verification

The [paired test](evidence/digest-comparison.json) compared three
private Windows builds based on `19260df`. A used the original
CPython distribution selected for rc.5. B dropped the four optional
OpenSSL files. C used that smaller set and the Windows CNG changes.
The source and runtime digests in the record distinguish the prototypes
from the later sealed build. These tests covered engine file checks
and warm locator cache hits. They exclude process launch, chess search,
display capture and a cold board search.

| Operation | A median / p95 ms | B median / p95 ms | C median / p95 ms |
| --- | ---: | ---: | ---: |
| Verify 103,046,300-byte engine | 60.61 / 73.59 | 265.62 / 351.17 | 66.45 / 75.65 |
| 960 × 540 | 0.62 / 0.65 | 3.81 / 6.22 | 0.64 / 0.69 |
| 1920 × 1080 | 2.52 / 5.14 | 14.72 / 21.58 | 2.54 / 2.84 |
| 3840 × 2160 | 10.01 / 13.35 | 59.99 / 72.10 | 10.62 / 13.96 |

Use Windows 11 x64 on the i9-13900HX, embedded Python 3.15.3, and
the packaged Stockfish 19 file. Run each arm in a new offscreen
process in each of the six possible orders. Call the verified engine's
`command()` and compare the returned path with the resolved path.
Warm once. Construct contiguous BGR frames filled with (24, 36, 40).
Center a board whose squares measure one tenth the frame height.
Alternate (212, 227, 238) and (123, 173, 98) starting with the first
color at top left. Call `find` on each frame, reuse the returned region
twice, then time six lookups per process and frame. All 36 samples
per operation and arm used the same inputs. Cache hits had to return the
same object without ambiguity. The test retained raw wall and process
CPU times in `digest-cost-01`. Four periodic workloads on earlier
revisions were active. Process CPU measurements have coarse resolution.

We chose C to remove the four files while limiting the slowdown seen in
B. The removed files total 7,657,904 bytes before compression. Compared
with A, the median of the six paired differences in engine verification
was +2.07 ms. At 4K it was +0.45 ms per lookup. These figures do not
demonstrate an improvement in total startup time.

## Full-frame board search

[The reviewed search](evidence/locator-paired-reviewed.json) uses a
tight bounding rectangle for each foreground mask. It keeps every
matching square, including squares on another board. It restores
coordinates before size checks and preserves four-neighbour connectivity.
A search that would exceed 1,200 rectangles, 12 supported size groups
or 512 supported origins per fit reports uncertainty. An unsupported
coordinate after rescaling also suspends detection. The tracker retains
the last verified position while validation is pending.

The [initial comparison under compiler load](evidence/locator-paired-load.json)
and [repeat without the compiler](evidence/locator-paired.json) measured
an earlier implementation. Cluttered two-board tests subsequently exposed
a false acceptance due to dropping tied sizes. The
[guarded version](evidence/locator-paired-guards.json) covered those cases
and rejected unsupported fits. Overlapping pitch bands now have to be
checked. The 477-pixel case rose from 74.74 to 80.42 ms. Instrumentation
found 321 native candidate checks for 96 distinct boxes. The final change
eliminates only exact duplicate sampling within each fit, preserving the
origin limit and all decisions. These comparisons have separate receipts.

The comparison below alternated four new processes per arm in ABBA BAAB
order. Each process did one untimed search per case then 12 timed rounds.
Each search started with an empty cache. The programs used the same
source-built numerical and GUI pilot and the same synthetic image bytes.
The sole difference was `board_locator.py`, with the earlier file drawn
from `a92012e`. Each receipt
records the normalized module hashes, runtime inventory, processor, OS,
versions, raw run hashes and per-process medians. All 960 timed decisions
matched the warm-up decisions and the opposite arm, including a blank
frame and a pair of boards. The two existing offscreen endurance runs
were active. There was no concurrent project compilation. Values are
wall times in milliseconds, grouped over 48 observations per arm and case.
The results measure search only, excluding capture and engine computation.

| Case | Earlier median | Revised median | Earlier p95 | Revised p95 |
| --- | ---: | ---: | ---: | ---: |
| standard | 60.42 | 42.86 | 63.09 | 45.34 |
| center | 55.80 | 39.04 | 58.58 | 43.10 |
| large | 78.25 | 58.36 | 82.76 | 60.63 |
| odd | 79.15 | 61.37 | 84.29 | 63.88 |
| corner | 77.21 | 48.66 | 80.51 | 51.76 |
| busy | 76.24 | 67.99 | 80.13 | 71.40 |
| noisy | 68.88 | 71.44 | 72.64 | 77.79 |
| full | 15.01 | 15.00 | 15.68 | 16.03 |
| empty | 12.91 | 13.00 | 13.67 | 13.79 |
| two | 74.29 | 55.08 | 78.23 | 58.51 |

The largest proportional drop was at the corner. A 480-pixel board
on random noise cost an extra 2.56 ms at the median and 5.15 ms at
p95. Masks spanning most of the frame still pay for bounding each
colour. There was little change for the full board or empty frame.

Use `tools/locator_benchmark.py` below for the deterministic input
generator, geometry checks and a single-process measurement. To
compare revisions, keep the environment fixed, vary only the locator
module, repeat the process order above and verify matching image hashes.
Fresh full applications also need their own integration checks.

## Reproduction

Use a new local output folder and the environment in [testing](testing.md).
The optional resource sampler uses psutil if present. Set `STOCKFISH_TEST_ENGINE`
to a verified local engine for UCI measurements. Paths must be new.

```powershell
& $py -B tools/locator_benchmark.py --samples 12 --output "$out/locator.json"
& $py -B tools/vision_matrix.py --output "$out/vision.json"
& $py -B tools/recording_matrix.py --output "$out/recording.json"
& $py -B tools/recording_matrix.py --sequences --output "$out/sequences.json"
& $py -B tools/practice_matrix.py --output "$out/practice.json"
& $py -B tools/practice_matrix.py --castling --output "$out/castling.json"
& $py -B tools/recording_matrix.py --redraw --output "$out/redraw.json"
& $py -B tools/recording_matrix.py --compact --output "$out/compact.json"
& $py -B tools/recording_matrix.py --interruptions --output "$out/small-marks.json"
& $py -B tools/recording_matrix.py --exposure --output "$out/exposure.json"
& $py -B tools/recording_matrix.py --palette --output "$out/palette.json"
& $py -B tools/recording_matrix.py --oblique --output "$out/oblique.json"
& $py -B tools/registration_matrix.py --output "$out/registration.json"
& $py -B tools/visibility_matrix.py --output "$out/interruptions.json"
& $py -B tools/visibility_matrix.py --badges --output "$out/badges.json"
& $py -B tools/promotion_matrix.py --output "$out/promotions.json"
& $py -B tools/promotion_matrix.py --edge-marks --output "$out/edge-marks.json"
& $py -B tools/study_matrix.py --output "$out/study-images.json"
& $py -B tools/label_matrix.py --output "$out/labels.json"
& $py -B tools/label_matrix.py --wide --output "$out/labels-wide.json"
& $py -B tools/label_matrix.py --randomized --output "$out/labels-random.json"
& $py -B tools/benchmark.py --samples 16 --label local --output "$out/local.json" --profile "$out/local.prof"
& $py -B tools/study_benchmark.py --samples 6 --idle-ms 5000 --output "$out/study"
& $py -B tools/engine_matrix.py --output "$out/engine.json"
& $py -B tools/engine_matrix.py --timings 80 --output "$out/uci-times.json"
```

Check each exit code before the next command. The recording driver
uses exit 1 for incorrect or unsafe results and 2 for incomplete
coverage. The compact and small-mark runs above returned 2 at `ab38472`.
Preserve both JSON files and review the refusals and surviving marks.

Study sampling and both engine checks need the exact Windows x64 Stockfish 19
executable in `STOCKFISH_TEST_ENGINE`. Study sampling and UCI timing require
psutil 7.2.2. Add
`--bundle <trusted-build-directory>` to time the private interpreter instead
of the checkout. That mode verifies the local build inventory, uses its own
engine and omits source history timings. Neither mode times the native launcher.

Use `--root` with a separate preserved source snapshot for comparison. Do not
run concurrent workloads during controlled comparisons. Preserve diagnostic logs
and profiler data locally. Profiles can contain full local paths.
