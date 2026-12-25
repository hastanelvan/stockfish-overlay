# Current engineering checkpoint

**Phases 14 and 15 · Windows x64 candidate qualification · 25 December 2026**

Local branch `feature/v0.2.0-quality`. The deadline fix supersedes
`2ee7548b733d4ba05f4304f85679e6c15ce5576e`. The label `1.0.0-rc.1`
identifies a private build under review. Public release remains on hold.
Use the full revision recorded by each artifact when comparing results.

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

## Evidence before the final matrix

| Area | Result and remaining check |
| --- | --- |
| Owner recovery | Verified the backup. The beta had 51 passes. The owner snapshot had 65 passes and one symlink privilege skip. |
| Rules, history and UCI | One Python 3.15.2 timeout failure at `2ee7548`. A delayed watchdog could separately accept a late move. The fix passed 64 focused tests and 17 independent schedules. Repeat all versions with the pinned engine. |
| Recognition and display | Synthetic tests covered reversals, both sides, custom references, promotion identity and obstructions. The latest diagnostic checks had 114 passes. A jump identical to a legal move may be indistinguishable. Real recordings and native display checks remain open. |
| Source setup | [Five fresh installations and five reuse attempts](evidence/source-setup.json) passed with the new pins and isolated paths. A forced failure restored the previous environment. The isolation suite had 44 passes and one Windows symlink privilege skip. |
| Private delivery | Earlier portable, source and MSI samples passed scoped file checks. Rebuild from one clean revision. Verify the exact package and independent reproduction before relying on it. |

## Next actions and release gates

1. Finish the five-version test runs, branch coverage, fixture
   checks, measurements and artifact reconciliation. Keep the two earlier
   stability workloads separate from any new build. Require actual elapsed
   time, final records, process exit and cleanup for each.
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
