# Stockfish Overlay · v1.0.0 development program

The release target is a local Windows x64 chess study application. Its own board, recorded games,
saved positions, screenshots and explicitly authorized practice sources are in scope. Never use
an engine in a game that prohibits assistance. Publication, signing and hosted tests that require a
push need a separate owner decision. [Current evidence and blockers](docs/development-status.md)
determine release readiness.

**Current milestone · preserve draw history across a view change.**
Keep [rc.8 on hold](docs/evidence/hold-a4198fa.json). A fivefold
draw must reopen as terminal in Study after a blank read, a flip,
an interrupted capture, a delay or invalid text. Verify the two
intentional resets independently. Recheck all
[16 combinations](docs/evidence/castling-and-rewinds.json), the
[practice controls](docs/evidence/paired-practice-78b6602.json) and
[compressed stills](docs/evidence/compressed-ink.json).
Repeat the [Windows SHA-256 checks](docs/evidence/digest-comparison.json)
and verify [seven exclusions](docs/evidence/native-and-profile-review.json)
after extraction. Compare the packaged recognizer against the
[color changes and angled marks](docs/evidence/piece-copies.json) and
the [paired recordings](docs/evidence/sequence-check-c925eae.json),
verify the embedded engine and inspect visual output. Physical Windows desktop,
installer lifecycle, security and redistribution checks remain open.
The owner removed all mandatory long-duration soak, endurance and
stress tests from release acceptance. The 24-hour test was skipped
at the owner's request. Preserve the four cancelled runs as partial
evidence and do not restart them.

| Phase | Acceptance gate |
| --- | --- |
| 0 · Recovery | Check the owner's snapshot against independent recovery data. Run the tag and the snapshot in isolation. Record defects and retain the original work. |
| 1 · Reliability | Validate complete standard FEN, legal moves, rights, outcomes and history. Reject stale engine results. Exercise cancellation, stalls, failures, shutdown and installer rollback. |
| 2 · Recognition | Measure location and piece accuracy on labeled offline boards. Start when an authorized source is selected. Keep manual input available. |
| 3 · Orientation | Use independent orientation evidence or legal continuity. Preserve the board and move stack across flips, DPI changes and resizing. Expose unresolved state. |
| 4 · Recovery | Test displacement, occlusion, ambiguity and source changes. Clear indicators on the first uncertain frame and resume after validation. |
| 5 · Performance | Keep reproducible raw workload data and machine metadata. Compare latency and resource use separately from the UCI process. |
| 6 · Architecture | Compare Python, hybrid and full Rust desktop paths against measurements, testability, Windows integration and licensing. Record the decision before migrating. |
| 7 · Boundaries | Separate state, persistence, vision, engine output, presentation and installation. Add focused static and coverage checks. |
| 8 · Desktop | Review English and Turkish, scaling, keyboard navigation, contrast, errors, themes and first use. Distinguish offscreen evidence from native desktop checks. |
| 9 · Evaluation | Use one White-perspective engine snapshot, signed scores, mate and terminal states. Test orientation, placement, sizing, visibility and invalidation. |
| 10 · Candidates | Show up to three legal ranked lines with green, orange and red indicators, ranks, scores and accessible controls. Keep practice preferences separate. |
| 11 · Study | Import and export FEN and PGN, replay saved history, navigate, explore legal moves, inspect variations and adjust resources offline. |
| 12 · Security and licenses | Review inputs, dependency records, third-party notices, source obligations, temporary files, workflows and provenance. Block distribution on unresolved obligations. |
| 13 · Windows delivery | Build and verify local portable and installer artifacts. Exercise clean install, upgrade, interruption, reinstall and uninstall in a disposable Windows environment. |
| 14 · QA | Check supported interpreters, negative fixtures, engine integration, bounded resource cleanup and visual behavior. Obtain independent review. Target 90% critical logic coverage. |
| 15 · Release | Reconcile documentation with artifacts, checksums, measurements and open risks. Prepare local commits only. Report each unverified gate. |

Measurements precede optimization. Study and presentation depend on the state and engine contracts.
Security review and independent testing run throughout. The [engineering log](docs/engineering-log.md)
records the evidence leading up to candidate qualification. See the [architecture](docs/architecture.md),
[measurements](docs/benchmarks.md), [security findings](SECURITY.md),
[third-party notices](THIRD_PARTY_NOTICES.md) and [Windows acceptance procedure](docs/windows.md)
for the remaining gates. The following notes preserve the earlier quality work and its historical scope.

## v0.2.0 engineering quality update

## Baseline

The starting revision is `a38983f` (v0.1.0-beta.3). The automatic window sends screen captures to the locator and tracker. The tracker confirms legal transitions, then the window sends the observed move count to the session log and a board snapshot to the engine worker. Manual mode owns its own board and launches an engine per analysis. The Windows installer validates or replaces the project-local virtual environment.

The recent history work spans `2ba2b73` (both sides' moves) and `ad412df` (persistent session logs). Installer commit `d811061` introduced version probing, backup and recovery. Commit `a38983f` moved reparse-point inspection to the environment entry to allow aliased ancestors. The Windows workflow requires five x64 Python minors, two installer runs, a selected-minor check and unittest discovery with a checksum-pinned Stockfish 19 archive.

On Windows x64 CPython 3.15.2, `install.bat` installed the requirements and a second run reused the environment. With Qt offscreen and the Stockfish 19 executable from the CI-pinned archive, `.venv\Scripts\python.exe -m unittest discover -s tests -v` passed all 51 existing tests in 39.175 seconds with zero skips.

## Phase 1 · Reproduce and fix correctness defects

| Area | Acceptance criteria |
| --- | --- |
| Game history | Check continuity across rereads, changed castling or en-passant rights, explicit resets, hidden boards and new sessions. Verify saved SAN, section headers and move numbering for both sides. |
| Windows setup | Exercise link and junction handling, a regular environment under an aliased ancestor, and rollback after a failed replacement in disposable directories. Check the original data and installer exit status. Record platform restrictions. |
| Move tracking | Compare confirmed moves and resulting boards against legal captures, castling, promotion, en passant and two-ply catch-up. An unresolved observation must preserve the last confirmed position. |
| Shutdown and errors | Exercise close with active workers, late results, engine failures and engine cleanup in both modes. Confirm that completed sessions release their engine. |
| Verification | Reproduce each defect before editing production code. Add targeted regressions, rerun discovery with Stockfish and native Qt smoke, and report interpreter coverage, skips and residual risks. Preserve the required five-version Windows CI matrix. |

**Owner-review checkpoint.** The master program authorizes ongoing local development and verification.

### Phase 1 validation

| Reproduction on beta.3 | Working-tree regression |
| --- | --- |
| Rereading identical pieces and turn with different castling rights or a lost legal en-passant capture appended SAN to the old section. Reading a different board and then returning before recording another move also joined the games. | The log compares the first four standard FEN fields. A successful explicit reset or an incompatible intermediate read ends the section. The next move writes the new FEN and move number to the existing session file. |
| A correction requested while the board was hidden was lost when tracking resumed. | The automatic window keeps the request pending until it can read the board. Ordinary hide, resize and two-ply catch-up still retain confirmed history. |
| After `a7a8n b8a8` between frames, the tracker recorded `a7a8q b8a8`. All four promotions produced the same visible result. | Equally plausible sequences leave the board and move log at the last confirmed state. Separate positive cases check Black's queenside castling, en passant and capture-underpromotion with Black at the bottom. |
| A dangling junction reached the environment creation step. A valid environment reached through two spellings of its parent failed prefix validation. | Inspect the environment entry before following links and compare resolved interpreter prefixes. Tests preserve existing junctions and their targets, check the generic reparse attribute, and restore the original environment after failed validation under an alias. |
| A failed first capture escaped the start button handler. Closing while the app hid its arrows for a capture could show the overlay again after close. | Initial capture failures use the detector error path so the timer can retry. Flushing pending overlay events leaves the close request to the main event loop. The close-during-capture regression also passed with native Qt on 3.15.2. |
| Manual analysis ignored a failed UCI quit. A local UCI fixture that ignored quit was still alive two seconds after the beta.3 worker returned. | Manual analysis uses the same quit and transport-close fallback as automatic analysis. The fixture exited after the fix. Separate tests close both windows during real Stockfish analysis, wait for the workers, verify the engine exit code and deliver queued Qt results. |
| Closing automatic mode waited for a delayed detector for the entire five-second test delay. The wait had no deadline. | After one second the close handler returns control to the window and keeps the worker alive. The test releases the worker and verifies that close then succeeds. |

**Evidence limits.** The tests use rendered boards on one Windows machine. Castling and legal en-passant rights affect continuity. Move counters and an en-passant target with no legal capture do not distinguish positions for this purpose. Two different games can still present the same position or a plausible legal continuation while the board is hidden. An explicit new tracking session establishes a file boundary. An independent midgame read cannot recover repetition history.

## Earlier proposal · Broaden validation

Replay owner-approved board samples across themes, scaling, interruptions and game changes. Record expected and observed moves, ambiguous frames and recovery outcomes. Acceptance requires reproducible inputs, per-case results and a disposition for every mismatch.

## Earlier proposal · Compatibility and release review

Review all five required Windows CI jobs, installer recovery evidence, engine integration and native UI checks. Reconcile documentation against those results. Acceptance requires a recorded owner decision on outstanding risks and release readiness.
