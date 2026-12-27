# Current engineering checkpoint

**Windows x64 · qualification and release preparation · 27 December 2026**

Local branch `feature/v0.2.0-quality`. **Hold publication.** The last
private build is [rc.7 at `7b7f6cc`](evidence/hold-7b7f6cc.json).
Independent review reproduced an illegal castling option in analysis and
saved history after a manual reread of the opening layout. See the
[reproduction and build checks](engineering-log.md#27-december--hold-windows-rc7).
Do not promote this build or attribute its results to a later commit.

**Current corrections.** `4d4e322` protects manual and first reads.
`e032419` checks ambiguous replays and trusted evidence. The [castling
workload](benchmarks.md#castling-after-a-return-to-the-opening) in
`319d316` verified all 64 holds and 128 subsequent turns against the
corrected source. Python 3.11 and 3.15 each passed 245 focused tests.
Repeat the controls on the next standalone build.

**24-hour endurance test · SKIPPED at the owner's request.** No
86,400-second test was active at the 08:36 UTC check. Do not start one.
Keep the logs for the separate shorter runs on older revisions. Their
durations cannot be combined.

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

## Qualification history

The [engineering log](engineering-log.md) records failures, decisions,
evidence and corrections in order. The previous detailed checkpoint
is preserved at `7b7f6cc` in Git.

| Private version | Exact inputs and results | Reason to keep separate |
| --- | --- | --- |
| rc.7 | [7b7f6cc](evidence/hold-7b7f6cc.json) | 607 passes and one privilege skip on each interpreter. Two identical builds. Incorrect castling rights after rereading. |
| rc.6 | [bd25dde](evidence/hold-bd25dde.json) | Missed practice frames, stale corrections, profile changes and PGN metadata. [Practice comparison](evidence/paired-practice-78b6602.json). |
| rc.5 | [19260df](evidence/comparison-19260df.json) | Retains the seven optional modules removed after the [digest](evidence/digest-comparison.json) and [profile](evidence/native-and-profile-review.json) reviews. |
| rc.4 | [aef8c8e](evidence/hold-aef8c8e.json) | Idle worker exit, animated PNG and [missed transitions](evidence/sequence-check-c925eae.json). |
| rc.3 | [86493cf](evidence/candidate-86493cf.json) | Obstructed reread could select the wrong side. Historical [timings](evidence/timings-86493cf.json) and [screens](evidence/study-86493cf.json). |
| rc.2 | [f40ec69](evidence/candidate-f40ec69.json) | Includes the Qt source patch. Earlier [timings](evidence/timings-f40ec69.json) and [UI review](benchmarks.md#keyboard-focus-and-crowded-score-labels). |
| rc.1 | [51330ea](evidence/candidate-51330ea.json) | Earlier Qt wheels. [Source setup](evidence/source-setup.json), [UCI deadlines](evidence/uci-watch-windows.json) and [recorded diagrams](evidence/recorded-51330ea.json). |

## Remaining gates

1. Verify the castling corrections in the next private candidate. Use
   a new seal for the [practice](benchmarks.md#locator-crops-during-practice),
   [recording](benchmarks.md#new-paint-inside-one-piece),
   [compressed image](benchmarks.md#compressed-diagrams), visual,
   engine and resource checks. Compare against matched inputs.
   Recognition still misses some small obstructions.
2. Finish the four pre-existing tracking and Study runs on `51330ea`
   and `f40ec69`. Check each exit, continuity, process cleanup and
   memory trend independently. Preserve [earlier interruptions](evidence/interrupted-runs.json)
   and the [allocation probes](evidence/binding-allocations.json).
3. Use a disposable Windows environment for [native acceptance](windows.md#disposable-windows-acceptance).
   Test display changes, focus, keyboard access, installation, upgrade,
   rollback and uninstall. Offscreen tests cannot establish those results.
4. Keep the [Qt source patch](../SECURITY.md) and review the remaining
   dependency and [redistribution obligations](../THIRD_PARTY_NOTICES.md).
   The private build is unsigned. Signing would require fresh checks.
5. Hosted CI that needs a push, publication, integration, tags and
   releases require separate authorization.
