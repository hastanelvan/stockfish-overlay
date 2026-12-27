# Current engineering checkpoint

**Phases 14 and 15 · Windows x64 candidate qualification · 27 December 2026**

Local branch `feature/v0.2.0-quality`. The last sealed inputs were
`6ab0bd0282c2bfa1c7c96d4645b235f59129ffb5`. The label `1.0.0-rc.1`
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

## Evidence before the next build

| Area | Result and remaining check |
| --- | --- |
| Owner recovery | Verified the backup. The beta had 51 passes. The owner snapshot had 65 passes and one symlink privilege skip. |
| Rules, history and UCI | The [timer trials](evidence/uci-watch-windows.json) record the original timeout and two deadline corrections. At `6ab0bd0` each of five Python versions had 339 passes and one privilege skip. Combined statement and branch coverage was 93.09% across 28 application modules. |
| Recognition and display | `bfe4114` fixes stale results, a false rewind and retained sessions after a long gap. `c6ee0f1` and `8399a64` improve pale pieces and registration after small shifts. A new competing-board check rejects adjacent diagrams, different pitches and wide-screen insets. Verify the packaged code against the same 22 external images and controlled fixtures. |
| Source setup | [Five fresh installations and five reuse attempts](evidence/source-setup.json) passed with the new pins and isolated paths. A forced failure restored the previous environment. The isolation suite had 44 passes and one Windows symlink privilege skip. |
| Private delivery | Two `6ab0bd0` builds matched byte for byte for portable, source and MSI. Rebuild after any application change. |
| Endurance | [Four interrupted runs and one timeout](evidence/interrupted-runs.json). No 24-hour pass. The updated drivers detect and reject long event-loop gaps. |

## Next actions and release gates

1. Freeze the revised source and rerun the
   five-version test runs, branch coverage, fixture checks, measurements
   and artifact reconciliation on the resulting clean revision. Require
   continuous observations, final records, process exit and cleanup.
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
