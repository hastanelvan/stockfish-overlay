# Offline measurements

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

## Reproduction

Use a new local output folder and the environment in [testing](testing.md).
The optional resource sampler uses psutil if present. Set `STOCKFISH_TEST_ENGINE`
to a verified local engine for UCI measurements. Paths must be new.

```powershell
& $py -B tools/vision_matrix.py --output "$out/vision.json"
& $py -B tools/study_matrix.py --output "$out/study-images.json"
& $py -B tools/benchmark.py --samples 16 --label local --output "$out/local.json" --profile "$out/local.prof"
```

Use `--root` with a separate preserved source snapshot for comparison. Do not
run concurrent workloads during controlled comparisons. Preserve diagnostic logs
and profiler data locally. Profiles can contain full local paths.
