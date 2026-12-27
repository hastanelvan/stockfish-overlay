# Current engineering checkpoint

**Phases 14 and 15 · Windows x64 candidate qualification · 27 December 2026**

Local branch `feature/v0.2.0-quality`. **Hold publication.**

**Hold private rc.6.** The [sealed results](evidence/hold-bd25dde.json)
cover source `bd25dde`, 575 passing tests and one privilege skip per
interpreter, 12 embedded workloads and two identical builds. Independent
review found wrong-turn and expired en-passant errors in automatic
practice, an obstruction check lost during profile replacement and
stale PGN headers. See the [review log](engineering-log.md#27-december--hold-windows-rc6).
Verify the corrections on new source before building again.

**PGN correction.** Mainline edits refresh the supplied half-move
count. A forced conclusion now resolves a stale unfinished label.
See the [format check](engineering-log.md#27-december--pgn-mainline-metadata).

**Tracking corrections.** The revised [locator and retry checks](engineering-log.md#27-december--periodic-tracking-and-deferred-corrections)
passed the focused suites and independent reproductions. The
[practice replay](benchmarks.md#locator-crops-during-practice)
on `78b6602` suspended all 256 conflicting paths and preserved
256 legal controls. Recheck both practice and Study using an updated
package.

The [extraction comparison](evidence/feature-extraction.json) at
`22f885d` found identical features or identical rejection on 666
images. Median extraction fell from 8.866 to 7.764 ms in the local
paired workload. Check packaged behavior before drawing conclusions
about end-to-end latency.

**Recognition at `fb2d985`.** After the [matching-piece check](benchmarks.md#matching-pieces-in-the-same-frame)
and [small-area check](benchmarks.md#new-paint-inside-one-piece),
1,024 moves and 768 clean redraws passed. Python 3.11 and 3.15 each
passed 288 focused tests. The three matched trials still missed
1 of 288 palette marks, 30 of 999 exposure marks and 3 of 287 angled
marks. Include `--oblique` in the next packaged rehearsal. The Study
loader refused all eight covered PNGs but accepted four of their
quality-98 JPEG copies.

**Compressed diagrams at `336665c`.** The [paired repeat](benchmarks.md#compressed-diagrams)
refused all eight covered quality-98 files and preserved their clean
options. Nine of 234 legible JPEG sequences still missed a mark. The
two focused suites passed 290 tests each. Check the packaged reader
before changing the limits for supported images.

**Preparing the next standalone build.** The [offline comparison](evidence/digest-comparison.json)
covers the four OpenSSL exclusions and Windows SHA-256. Both Python
3.11 and 3.15 passed the 80 focused tests. The reviewer's positioned
stream finding was reproduced and resolved. Each follow-up ran 29
tests including the new regression. Review the updated runtime pin
and staged diagnostics before qualifying a new Windows build. The
[profile and native review](evidence/native-and-profile-review.json)
adds three optional compression modules to the exclusions. The prototype
has 298 files including the inventory and 61 native images. Its verified
profile round trip uses a generated black-bottom starting position.

**Private rc.5 is retained for comparison.** The [sealed receipts](evidence/comparison-19260df.json)
for `19260df` cover two identical builds, 547 passes and one privilege
skip per interpreter, and file-only MSI checks. This version includes
the extra native modules. The last tracking change in
`c925eae` suspended every conflicting stream in the
[256 paired recordings](evidence/sequence-check-c925eae.json) and
preserved every positive control. See the [test limits](benchmarks.md#intermediate-diagrams-and-hidden-moves).

**Private rc.4 is held.** The [sealed results](evidence/hold-aef8c8e.json)
for `aef8c8e` cover 528 passes and one privilege skip on each of
3.11–3.15, two byte-identical builds and file-only MSI validation.
[Independent review](engineering-log.md#27-december--hold-the-fourth-private-build)
found a stale idle engine result, an animated PNG accepted as a still,
and a missed intermediate position that could corrupt turn and rights.
The three corrections are `df843c8`, `13af064` and `c925eae` respectively.

The [post-seal corrections](engineering-log.md#27-december--submitted-corrections-and-engine-cancellation)
in `f88c29f` and `5a5743d` guard cancellation and keep retried
answers bound to the same diagram. The latter passed 128 focused
tests each on 3.11 and 3.15. At `25d240e` the
[paired image trials](benchmarks.md#exposure-orientation-and-localized-changes)
retained all 999 successful controls and detected 906 of the 999
matched patches. The exposure workload is incomplete. Ordinary
redraws passed 768 of 768. Focused suites passed 195 on 3.15 and
53 on 3.11.

The third private candidate is `86493cf06492cdf177859dd738d3536db266ccd1`. See the
[qualification log](engineering-log.md#27-december--windows-rc3-qualification),
[verified artifact digests](evidence/candidate-86493cf.json),
[timings](evidence/timings-86493cf.json) and
[packaged preview](evidence/study-86493cf.json). The source
matrix passed 505 tests on each Python version with one privilege skip.
The two ZIP files and MSI reproduced exactly. An independent reviewer
demonstrated a wrong player after an obstructed manual reread. Block this
candidate. The 28-module line and branch coverage run measured 93.80%.
Raw rc.3 data use `86493cf` in the names.

The second private candidate is `f40ec6988dddb8f32a43e97597b9b554093728b8`.
After that seal, `4663304` improved marker placement and keyboard focus,
`f04f4b2` limited default source-launch threads, `4a1e1e4` corrected
trusted castling evidence, `ab38472` improved recognition and recovery,
and `b3d6dd8` reused prepared references. Use the earlier
[qualification record](evidence/candidate-f40ec69.json) and
[raw timings](evidence/timings-f40ec69.json) for rc.2 only.

**24-hour endurance test · SKIPPED at the owner's request.** At the
08:36 UTC check no 86,400-second test was active. Preserve the four
separate shorter studies on older revisions and their logs. Do not
start another long run. Their durations cannot be combined.

The [compact recording comparison](evidence/compact-recognition.json)
includes 1,024 plies, 768 Study redraws and two intentionally difficult
input sets. The latest focused tests passed 239 on 3.15 and 43 on 3.11.
Still-image tests report incomplete coverage. Tiny marks may survive a
first read. See the [limits](benchmarks.md#compact-recordings-and-study-redraws).

The previous qualification covered **rc.1** at
`51330ea0ebd32d5d8c7cc6880427878fa67701fb`. Commit `aff3f83` updated
its benchmark driver and added regression tests. Results from that
package are historical.

On the same branch, `4efe7de` suspends analysis for conflicting recorded
moves and `e67c23c` adds en passant confirmation on partial diagrams.
The endurance checks in `68ce01c` and `ebde557` now validate the child
identity and count in the same observation. Checkpoint `c29b1dc` bounds
the lifetime of Windows diagnostic and benchmark descendants.
Checkpoints `f5e2c1e`, `296d73f`, `5467048` and `a105778` add the
native source recipes, Study interaction fixes, immediate mating reply
checks and further third-party notices. `7c6222a` and `4d46212` keep
candidate labels clear of kings and add seeded layout checks. `a92012e`
binds native OpenCV receipts to their original inputs. `a6e1bdb` rejects
missing frames before looking up cached scores and reduces recognition
cost. `0a43292` adds the missing right to recorded Study diagrams.
`27755d9` handles detector deletion on the GUI thread. `b44c52d`
reuses the QA event loop and checks observation deadlines. `a2ef2f5`
preserves the bundled engine pin across aliases. `aaf5f3c` verifies the
patched Qt, native dependencies and source companion before packaging.
`46a29a0` bounds complex searches and avoids duplicate verification.
See the [engineering log](engineering-log.md) for the reproductions,
reviews and focused tests.

## Second candidate qualification

* Across 3.11–3.15, the original 3.11 run and a separate 3.15 coverage
  run each had one unsuccessful UCI test and one symlink privilege
  skip. After compilation, one repeat of each passed 478 with the
  same skip. The other four first runs passed 478 with one skip each.
  `dd16a62` changed only the peer and tests. All five interpreters
  then passed 480 apiece, each with the same skip. Combined line and
  branch coverage over 28 modules was 93.73%.
* The independent clean builds of Qt, NumPy and OpenCV used the
  extracted source companion. All 192 corresponding packaged files
  matched. The portable ZIP, source ZIP and MSI matched byte for byte.
  The 304 members and 27 tables passed the read-only audit. The SDK
  ran 104 checks with no errors and 310 warnings. No installation ran.
  The [verification function](windows.md#check-a-portable-or-installed-copy)
  in `36ab2f9` handles the inventory without installing Python.
* Twelve embedded workloads completed. The engine returned 252 lines
  across 90 searches and all 2,865 SAN plies replayed. All 22 public
  stills retained their recorded outcomes, including the limitations
  with unfamiliar sets. The 55 software renders led to the follow-up
  [geometry and focus corrections](benchmarks.md#keyboard-focus-and-crowded-score-labels).
  Focused verification at `4663304` passed 64 tests and an independent
  reviewer confirmed the score text remains visible.

## Resume here

* The original release is `a38983f`. Commit `9c77c7f` preserves the owner's
  changes, including the roadmap. Recovery hashes, baseline tests, individual
  fixes and review records are in the [engineering log](engineering-log.md).
* Keep Python and Qt with a separate Stockfish UCI process. The
  [architecture decision](architecture.md) records the measured trade-offs.
  Study is the default offline window. Practice requires a selected source.
* The [testing procedure](testing.md) uses isolated environments, software
  rendering and synthetic input. Raw evidence for this run is under
  `%LOCALAPPDATA%\Temp\sfo-v1-944164b8`. Keep failures, logs, private
  paths and binaries outside the checkout. Selected measurements in
  [the measurement log](benchmarks.md) omit private paths.
* See [the roadmap](../ROADMAP.md), [what changed](../CHANGELOG.md)
  and the [Windows build and verification procedure](windows.md).
  No remote action is authorized by this checkpoint.

## Historical evidence at the first sealed revision

The [qualification record](evidence/candidate-51330ea.json) contains per-run
counts, hashes, coverage, package diagnostics and the ten embedded workloads.

| Area | Result and remaining check |
| --- | --- |
| Owner recovery | Verified the backup. The beta had 51 passes. The owner snapshot had 65 passes and one symlink privilege skip. |
| Rules, history and UCI | The [timer trials](evidence/uci-watch-windows.json) record two deadline corrections. On Python 3.11–3.15 each run had 376 passes and one privilege skip. Combined coverage was 93.22% over 28 modules. The two later benchmark tests passed separately on each interpreter. |
| Recognition and display | 288 correct moves, seven rejected negatives, 162 ambiguous board pairs, 480 custom-piece interruptions, 240 additional occlusion cases, 496 promotions. The [public stills](evidence/recorded-51330ea.json) exposed substantial limits with unregistered designs. |
| Source setup | [Five fresh installations and five reuse attempts](evidence/source-setup.json) passed with the current pins and isolated paths. A forced failure restored the previous environment. The isolation suite had 44 passes and one Windows symlink privilege skip. |
| Private delivery | Two builds matched byte for byte for portable, source and MSI. Reviewed all 335 MSI members. No installation attempted. Windows SDK validation had zero errors and 341 warnings. |
| Endurance | [Earlier interruptions and timeout](evidence/interrupted-runs.json). Tracking and Study runs on `51330ea` began at 01:41 and 01:43 UTC on 27 December. Each requests 81,000 seconds and rejects event gaps over 15 seconds. No 24-hour pass. |

## Next actions and release gates

1. Monitor the four tracking and Study jobs on `51330ea` and
   `f40ec69` in the private evidence directory. The latter pair
   started at 05:53 UTC for 65,200 and 65,190 seconds. Check final
   records, continuity, exits and cleanup individually. Compare private
   and resident memory. The [instrumented pilots](evidence/binding-allocations.json)
   identified a driver cost. Long-term native memory remains open.
   Check the cost of recognition and review the revised display on
   the next sealed build.
2. Use a disposable Windows desktop for [native acceptance](windows.md#disposable-windows-acceptance).
   Test display transitions, keyboard accessibility, focus, startup and
   maintenance. Offscreen checks cannot close these gates.
3. Preserve the verified [Qt patch](../SECURITY.md) when rebuilding.
   Development wheels and the first candidate still lack this fix.
   Resolve redistribution rights and durable source delivery in the
   [third-party notices](../THIRD_PARTY_NOTICES.md). The private build is
   unsigned. Review signing and repeat affected checks before distribution.
4. Keep hosted CI, feature publication, integration, tags and release
   separate. Ask the owner before any action requiring external writes.
