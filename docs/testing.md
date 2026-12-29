# Verification and isolation

Use a new output directory in local temporary storage. On Windows, run from a trusted
checkout in PowerShell 7 after source setup. Keep the project environment read-only
during tests. Supply an engine path only after verifying the archive and executable.

```powershell
$out = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ([guid]::NewGuid().ToString('N')))
$env:TEMP = $env:TMP = $out.FullName
$env:QT_QPA_PLATFORM = 'offscreen'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:OVERLAY_NO_PAUSE = '1'
$py = (Resolve-Path .venv/Scripts/python.exe).Path
& $py -B -m unittest discover -s tests -v *> "$out/tests.log"
$code = $LASTEXITCODE
if ($code) { Get-Content "$out/tests.log" ; throw "Suite exit $code" }
Get-Content "$out/tests.log" | Where-Object { $_ -cmatch 'skipped |^Ran |^OK' }
```

This keeps all diagnostics, including expected rollback output. A controlled comparison
on 2026-12-25 reduced a successful beta.3 log from 7,294 bytes to 32 bytes of summary
and the preserved tree's log from 10,316 to 266 bytes including the privilege skip.
These are UTF-8 bytes, not tokenizer measurements. Inspect warnings and the raw trace on
every failed run. The installer tests use disposable projects with offline pip fixtures.
Test child engines run from a local script under the current Python and exit at cleanup.

## Automatic overlay checks

### Desktop candidate rc.9

The 67 distinct checks at `9776d32` ran in targeted batches. To reproduce
the selection from that checkout with the command below, replace just
the contents of its `filters` string with these keys. Set
`STOCKFISH_TEST_ENGINE` to a verified local Stockfish 19 for the three
engine-dependent cases.

```text
test_forward_check_handles_castling test_castling_and_en_passant lifting_the_moving_piece
shortcut_cannot_restore_lost_castling cold_starting_layout first_read_conflict_survives
blank_reset_after_a_conflict resume_obstruction_changed ambiguous_jump_can_be_corrected
failed_manual_reread stopping_a_blocked_reread queued_engine_result_delivered
periodic_crop_clears retirement_failure_during_restart delayed_observation_cannot
fading_startup_marks periodic_check_keeps_a_contradictory repeated_forward_preview
test_auto_recovery opening_reply_and_continuous pause_preserves_black_turn_stack
PracticeTests.test_reopen_ automatic_start_revalidates stable_arrow_captures
rejected_capture_exclusion resumed_read_keeps_user_rights LanguageTests.test_
test_windows_open_and_close repeated_prompt_preserves
RuntimeTests.test_runtime_is_a_closed_selection RuntimeTests.test_source_selection_resists
RuntimeTests.test_app_and_revision_mismatches
RuntimeTests.test_launcher_version_requires_a_reviewed_runtime
RuntimeTests.test_native_icon_directory turn_exposes_only_possible unconfirmed_opening_tracks
first_move_between_locator new_game_after_first_move
test_black_special_moves_with_black_at_bottom test_resync_discards_the_previous_confirmed_frame
resume_preserves_legal_en_passant changed_native_window_does test_auto_ui.
test_close_during_analysis_reaps_engine
```

The single EXE accepts `--self-test`. Run it with temporary profile and
working directories, using a system-only PATH for the child process.
An initial run exercises extraction and a second run verifies cache reuse.
The offscreen checks exercise both application windows, a synthetic opening,
the filtered reply turn, the local history and bundled engine shutdown.

### Opening and reconnection

From the source root, run just the focused checks for `run_auto.bat` in a
separate PowerShell session. The display and game are synthetic. The Sicilian
fixture runs both workers with a local UCI test child. Three other checks
require a verified `STOCKFISH_TEST_ENGINE` and skip when unset.
This command groups the distinct checks from the opening and reconnection
pass. During development they ran in smaller batches with the same timeout.

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
$env:PYTHONUTF8 = '1'
@'
import subprocess, sys
filters = """
test_practice_overlay test_auto_ui GuiSmokeTests LanguageTests
game_history.GameHistoryTests.test_paused_history_ game_history.GameHistoryTests.test_repeated_pause
midgame_start_waits initial_detection_does entered_rights_survive no_history_or_analysis_while
view_only_flip_preserves stable_arrow_captures rejected_capture_exclusion new_theme_must_not
first_read_conflict_survives turn_only_edit_cannot blank_reset_after_a_conflict fading_startup_marks
a_different_diagram_does blank_read_keeps_a_fivefold resumed_read_keeps_user_rights
periodic_crop_clears delayed_observation_cannot queued_engine_result_delivered
retirement_failure_during_restart settings_after_a_gap failed_close_cannot auto_resync_invalidates
signed_bar_rank missing_stale_terminal lanes_and_crowded
""".split()
args = [arg for key in filters for arg in ('-k', key)]
result = subprocess.run([sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'tests', '-v', *args], timeout=175)
sys.exit(result.returncode)
'@ | .\.venv\Scripts\python.exe -B -
```

For broader display and recovery changes the earlier selection also included
`DisplayTests`, `rank_coordinates_in_tile_corners`, `repeated_prompt_preserves`,
`idle_exit_hides`, `hidden_board_rejects`, `ep_confirmation_retains` and
`rejected_rights_do_not`.

Use an isolated Windows desktop for the separate owner test. Offscreen rendering
cannot verify native capture exclusion, focus, taskbar behavior or live DPI changes.

## Tool choices

PowerShell 7.6.11, Git 2.56.1, Codex CLI 0.180.0, GitHub CLI 2.106.0, Rust and Cargo
1.100.1 were present. No shell, editor, user agent or repository hooks were installed.
The plugin-management directory check found no usable
[Codex Security](https://openai.com/business/plugins/codex-security/) tool in this
session. Local reviews and upstream advisory checks are reported separately.
SkillBisect and RTK were absent. No unreviewed skill or code was executed.

On 2026-12-25, upstream GitHub metadata showed activity that month for all of the
following projects. Star counts are rounded adoption signals, never a trust decision.

| Candidate | Review and decision |
| --- | --- |
| [RTK](https://github.com/rtk-ai/rtk) · 91k | The [installer](https://github.com/rtk-ai/rtk/blob/develop/install.sh) fetches releases and checksums. Codex hooks and optional proxy configuration exceed what the local log filter needs. Apache-2.0 core, separate [engine terms](https://github.com/rtk-ai/rtk/blob/develop/engine/LICENSE). Not installed. |
| [Superpowers](https://github.com/obra/superpowers) · 343k | MIT. Its [session hook](https://github.com/obra/superpowers/blob/main/hooks/session-start) and broad skill activation duplicate existing review and test practices. No global skill registration. |
| [BeautifulRust](https://github.com/morganlinton/BeautifulRust) · 2.4k | MIT. Codex-compatible skill layout. Reviewed the [Rust instructions](https://github.com/morganlinton/BeautifulRust/blob/main/skills/rust-best-practices/SKILL.md). No Rust code depends on this. No scripts or skill installation. |
| [coverage.py](https://github.com/coveragepy/coveragepy) · 3.4k | 7.18.0, Apache-2.0. Measures branch and line behavior. Its conditional startup file stays in a temporary tools environment. |
| [Ruff](https://github.com/astral-sh/ruff) · 52k | 0.17.8, MIT. Local, cache-free linting and targeted formatting. |
| [psutil](https://github.com/giampaolo/psutil) · 11k | 7.2.2, BSD-3-Clause. Optional process measurements for our own workload. |

The last three are development tools. Windows wheels were checked against PyPI SHA-256
records, inspected for entry points and startup scripts, then installed offline without
dependencies into a disposable environment. With a matching Python minor, expose that
environment's site-packages on the test process's PYTHONPATH only. The
example below measures branches and statements in all 29 application
and source setup modules. Windows build tools have their own checks.
A subprocess launched with isolated Python does not inherit coverage through PYTHONPATH.
The source install and application require none of these tools.

Source setup also pins the [PyPA pip](https://github.com/pypa/pip) version
used to process the runtime inputs. On 25 December 2026 this maintained
MIT project had about 10k GitHub stars. For 26.3.1 we checked the wheel hash
against PyPI, all 513 records, the two console scripts and the six bundled
distlib launchers. There were no startup path files. This dependency is
confined to source setup. See [security and privacy](../SECURITY.md) for
the remaining bootstrap trust boundary.

For a repeatable local run on x64 CPython 3.15, use the optional
[QA pins](../requirements-qa.txt) in a disposable directory. The temporary
module path applies only inside this PowerShell block and its children.

```powershell
$qa = Join-Path $out.FullName 'qa'
& $py -I -B -m venv $qa
if ($LASTEXITCODE) { throw 'Could not create QA environment' }
& "$qa/Scripts/python.exe" -I -B -m pip --isolated install --no-cache-dir --no-deps --only-binary=:all: --require-hashes -r requirements-qa.txt
if ($LASTEXITCODE) { throw 'QA dependency verification failed' }
& "$qa/Scripts/ruff.exe" check --no-cache .
if ($LASTEXITCODE) { throw 'Lint failed' }
$priorPath = $env:PYTHONPATH
$priorCoverage = $env:COVERAGE_FILE
try {
    $env:PYTHONPATH = "$qa/Lib/site-packages"
    $env:COVERAGE_FILE = "$out/.coverage"
    $modules = 'app,auto_app,analysis,engine,positions,game_history,tracker,board_visibility,board_locator,piece_templates,i18n,install,recognition,study,storage,study_files,notation,study_app,study_workspace,study_engine,study_widgets,study_import,board_layout,board_view,preferences,desktop,release_info,study_style,content_digest'
    & $py -B -m coverage run --branch --source=$modules -m unittest discover -s tests -v *> "$out/covered.log"
    if ($LASTEXITCODE) { throw 'Check covered.log' }
    & $py -B -m coverage report -m
    if ($LASTEXITCODE) { throw 'Coverage report failed' }
    & $py -B -m coverage json -o "$out/coverage.json"
    if ($LASTEXITCODE) { throw 'Coverage export failed' }
} finally {
    $env:PYTHONPATH = $priorPath
    $env:COVERAGE_FILE = $priorCoverage
}
```

## Manual checks

Use a clean, isolated Windows desktop. Test both languages and keyboard-only operation
at 100%, 125%, 150% and 200%. Include displays with negative origins, mixed scale, resize,
sleep and resume. Use only a local recorded board or the bundled study view. Verify
focus, tab order, accessible names, contrast, readable numbers, flipping, interruption
and close during search. Offscreen rendering does not establish any native desktop result.
Verify install, repair, upgrade, rollback and uninstall on disposable snapshots. Retain
settings and unrelated files, including data in similarly named directories.

## Isolated stability workload

Long-duration soak, endurance and stress tests are optional research
only. The owner removed them from release acceptance on 27 December
2026. The 24-hour test was skipped at the owner's request. Do not
restart cancelled runs or schedule replacements.

Keep the historical [interruption evidence](evidence/interrupted-runs.json)
and [allocation observations](evidence/binding-allocations.json).
The [engineering log](engineering-log.md#27-december--owner-requested-stop)
records the four cancellations. The previous procedure is available
in `fca8322`. The drivers remain in the repository for reproducibility.

For release review use bounded checks of worker ownership, engine
timeouts, cancellation, interruption recovery, stale response rejection
and shutdown. Report any observed leak or unresolved failure. Retain
separate records for different revisions and workloads.
