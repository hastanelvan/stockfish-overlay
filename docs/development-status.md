# Current engineering checkpoint

**Phases 14 and 15 · Windows x64 candidate qualification · 27 December 2026**

Local branch `feature/v0.2.0-quality`. The sealed application source is
`51330ea0ebd32d5d8c7cc6880427878fa67701fb`. Commit `aff3f83` updates
the benchmark driver only and adds its regression tests. The label
`1.0.0-rc.1` identifies a private build under review. Public release
remains on hold. Use the full revision recorded by each artifact.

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
cost. The [engineering log](engineering-log.md) records the scoped tests.
These changes need a separate build and qualification.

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

## Verified evidence at the sealed revision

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

1. Monitor `tracking-51330ea` and `study-51330ea` in the private evidence
   directory. Check both final records, continuity, exit codes and cleanup.
   The [patched Qt pilot](engineering-log.md#27-december--private-native-build-trials)
   passed its isolated package checks. Two NumPy source builds reproduced
   165 files and removed the need for the wheel's older private Microsoft
   runtime. The staging preview matched the 266 non-project files and
   checked 68 native modules. Compare both patched Qt builds before
   committing the runtime pins. Confirm the replacement with the full
   source matrix, independent rebuild and runtime tests.
2. Use a disposable Windows desktop for [native acceptance](windows.md#disposable-windows-acceptance).
   Test display transitions, keyboard accessibility, focus, startup and
   maintenance. Offscreen checks cannot close these gates. Verify a full
   24-hour run of the final revision separately.
3. Resolve [Qt's advisory](../SECURITY.md), binding source provenance,
   redistribution rights and durable source delivery in the
   [third-party notices](../THIRD_PARTY_NOTICES.md). The private build is
   unsigned. Review signing and repeat affected checks before distribution.
4. Keep hosted CI, feature publication, integration, tags and release
   separate. Ask the owner before any action requiring external writes.
