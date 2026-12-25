# Stockfish Overlay v0.2.0 engineering quality update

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

**Owner-review checkpoint.** Review the working-tree diff, regression evidence and limits of local validation before authorizing Phase 2.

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

## Phase 2 · Broaden validation (proposed)

Replay owner-approved board samples across themes, scaling, interruptions and game changes. Record expected and observed moves, ambiguous frames and recovery outcomes. Acceptance requires reproducible inputs, per-case results and a disposition for every mismatch.

## Phase 3 · Compatibility and release review (proposed)

Review all five required Windows CI jobs, installer recovery evidence, engine integration and native UI checks. Reconcile documentation against those results. Acceptance requires a recorded owner decision on outstanding risks and release readiness.
