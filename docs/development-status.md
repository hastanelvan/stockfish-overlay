# Current engineering checkpoint

**29 December 2026 · 1.0.0 release preparation**

The owner accepted the rc.9 Windows EXE on their desktop. They authorized
the release PR, integration, tag and publication. The accepted baseline
is `9776d32` with evidence at `1200a50`. Independent clean-machine and
other Windows configurations remain unverified. Keep the release limited
to the unsigned EXE, portable ZIP, matching source, notices and checksums.

The release review confirmed the rc.9 hash, all 301 staged files and
the 89-file Stockfish source and network inventory. No credentials,
private captures or packaged binaries were found in outgoing history.
The build keeps the original MIT grant and supplies the combined
application's GPL and LGPL materials. Check the separate Microsoft
runtime distribution entitlement before publishing any Windows binary.

The final-version launcher retained rc.9's executable code section. The
new resource sets 1.0.0 with the prerelease flag cleared. Pinned Ruff
passed. Fourteen focused checks passed in 2.48 s, zero skips, covering
versioning, archive pairing, source selection and the castling fixture.
The first Windows PR run exposed a redirected installer encoding error,
aliased temporary paths, an animation timing assumption and stale test
assumptions about opening metadata. The installer now escapes unprintable
paths. The fixtures verify the confirmation and two-ply opening boundaries
without changing the accepted tracker. Of 26 focused cases, 25 passed
and the corrected confirmation assertion passed on its isolated recheck.
Next check the updated Windows PR, then package the merged revision.

**29 December 2026 · Compact automatic tracker · rc.9 accepted**

At `554a33c` the owner confirmed stable arrows and Windows behavior,
two-turn evaluation, pause and same-session reopen. The original failure
frames are unavailable. Synthetic captures reproduced missing opening
rights, an animation veto, an early rook-only commit and a blocked
continuation beyond two half-moves. The configured opening now uses the
standard root once. Re-detect revalidates the current position, preserves
the log and separates a gap without inventing history. The compact window
keeps unresolved fields accessible. Local diagnostics omit images and FENs.

[67 distinct tests](testing.md#desktop-candidate-rc9) passed on Windows x64
CPython 3.15 offscreen, zero skips. Three used verified Stockfish 19 and
one used a UCI test process. The packaged runtime also tracked both
castles, a cover during Black's castle, the reply, a three-ply gap with
confirmation, a separate logged section and Pause/Resume in 13.69 s.

Built `Stockfish-Overlay-1.0.0-rc.9-windows-x64.exe` from
`9776d3207d1c2bd60bffe61ab4c62ecc8a7ed4a6` with both companion archives.
EXE SHA-256 `8f323144d23b7d08983cab1df5097d3db9e4474933ce99ca17544c1a1279df71`.
Offscreen `--self-test` outside the checkout exited 0 on extraction and
reuse (10.77 and 3.97 s). All 301 files matched. An unexpected file in
the isolated cache produced exit 13 before launch.

These results document rc.9. Verify the final package independently against
its tagged source, file version and SHA-256.

**29 December 2026 · Automatic overlay · Opening and reconnection**

At `c06745f` the owner confirmed orientation, ranked colors, stable arrows
and taskbar, unchanged Pause/Resume and Alt-Tab recovery in their scenario.
Offscreen reproduction separated a blocked opening and a missed first
locator move from a correctly tracked opponent turn with no search.
The automatic app now validates the opening or its first two plies, keeps
unresolved rights explicit, and evaluates both turns with one engine.
The thinner bar shows an ellipsis until the new score arrives. Clean close
can save a protected 12-hour candidate for the same board window and log.

[Focused checks](testing.md#automatic-overlay-checks) on Windows x64,
CPython 3.15.2 offscreen passed 66 distinct tests across bounded batches,
zero skips. Three used the configured digest-checked Stockfish (10.09 s),
including both turns and shutdown. The strength refresh check passed again
after its pending-bar change (3.00 s). The other 63 include the UCI fixture,
reconnection, stale evidence, history, colors, geometry and both languages.
The owner's follow-up is recorded above.

**29 December 2026 · Midgame startup on `b9a6135` · Owner verified.**
In the automatic tracker, a synthetic Sicilian diagram passed visibility
at 1.0 but both orientations were legal. Suspending detection alternated
the bottom-side question with validation. The tracker now keeps the
region, offers both sides and reads a fresh frame after selection.
The correction panel opens for an unresolved turn or en passant target.
Eight targeted offscreen tests passed on Windows CPython 3.15, zero
skipped, including both orientations, English and Turkish, a changed
frame and a stale engine reply. The owner confirmed midgame recognition
and subsequent move tracking. Publication stays on hold.

**Windows x64 · qualification and release preparation · 27 December 2026**

Local branch `feature/v0.2.0-quality`. **Hold publication.** The previous
private build was [rc.8 at `a4198fa`](evidence/hold-a4198fa.json).
The [build and review](engineering-log.md#27-december--hold-windows-rc8)
confirmed the castling fixes but reproduced lost repetition history.
No later build can inherit these results.

**Current correction.** At `0b4016a`, a view-only reread can retain
the verified game. Committed corrections and conflicts still separate
sections. Python 3.11 and 3.15 each passed 241 focused tests before a
Turkish wording adjustment, followed by six targeted language and retry
checks on 3.15. Independent review checked both failed capture and
invalid input. Repeat all seven history scenarios on the next private build.

**Stopped at the owner's request on 27 December 2026.** Long-duration
soak, endurance and stress tests are excluded from release requirements.
The 24-hour test was skipped at the owner's request. The four separate
runs on `51330ea` and `f40ec69` were cancelled. Do not restart them.
See the [preserved evidence](engineering-log.md#27-december--owner-requested-stop).
The last code checkpoint on 27 December was `0b4016a`. The experimental image filter
and launcher preflight stayed outside the checkout.

## Resume here

* The original release is `a38983f`. Commit `9c77c7f` preserves the owner's
  changes, including the roadmap. Recovery hashes, baseline tests, individual
  fixes and review records are in the [engineering log](engineering-log.md).
* Keep Python and Qt with a separate Stockfish UCI process. The
  [architecture decision](architecture.md) records the measured trade-offs.
  The single EXE opens the tracker. The ZIP launcher opens Study by default.
  Practice requires a selected source.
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
| rc.8 | [a4198fa](evidence/hold-a4198fa.json) | 623 passes and one privilege skip on each interpreter. Two identical builds. Five of seven history scenarios lost the draw. |
| rc.7 | [7b7f6cc](evidence/hold-7b7f6cc.json) | 607 passes and one privilege skip on each interpreter. Two identical builds. Incorrect castling rights after rereading. |
| rc.6 | [bd25dde](evidence/hold-bd25dde.json) | Missed practice frames, stale corrections, profile changes and PGN metadata. [Practice comparison](evidence/paired-practice-78b6602.json). |
| rc.5 | [19260df](evidence/comparison-19260df.json) | Retains the seven optional modules removed after the [digest](evidence/digest-comparison.json) and [profile](evidence/native-and-profile-review.json) reviews. |
| rc.4 | [aef8c8e](evidence/hold-aef8c8e.json) | Idle worker exit, animated PNG and [missed transitions](evidence/sequence-check-c925eae.json). |
| rc.3 | [86493cf](evidence/candidate-86493cf.json) | Obstructed reread could select the wrong side. Historical [timings](evidence/timings-86493cf.json) and [screens](evidence/study-86493cf.json). |
| rc.2 | [f40ec69](evidence/candidate-f40ec69.json) | Includes the Qt source patch. Earlier [timings](evidence/timings-f40ec69.json) and [UI review](benchmarks.md#keyboard-focus-and-crowded-score-labels). |
| rc.1 | [51330ea](evidence/candidate-51330ea.json) | Earlier Qt wheels. [Source setup](evidence/source-setup.json), [UCI deadlines](evidence/uci-watch-windows.json) and [recorded diagrams](evidence/recorded-51330ea.json). |

## Release checks and known limitations

1. Check the release PR on Windows. Build from the resulting main revision.
   Verify both inventories, the bundled engine and a short recovery path.
2. Keep the [Qt patch](../SECURITY.md), [terms and notices](../THIRD_PARTY_NOTICES.md)
   and corresponding source available together. Use the same revision for
   the tag, EXE and source archive. Verify uploaded bytes before announcing.
3. Small obstructions can escape detection. See the [recording](benchmarks.md#new-paint-inside-one-piece)
   and [compressed image](benchmarks.md#compressed-diagrams) evidence.
   The earlier [installer qualification](windows.md#disposable-windows-acceptance)
   is outside this portable release. Do not infer independent desktop results
   from offscreen diagnostics.
