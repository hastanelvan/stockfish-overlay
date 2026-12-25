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
environment's site-packages on the test process's PYTHONPATH only. Use
`python -m coverage run --branch --source=analysis,engine,positions,tracker,board_locator,game_history -m unittest discover -s tests -v`
followed by `python -m coverage report -m`. Set COVERAGE_FILE under the output directory.
A subprocess launched with isolated Python does not inherit coverage through PYTHONPATH.
The source install and application require none of these tools.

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
    & $py -B -m coverage run --branch --source=analysis,engine,positions,tracker,board_locator,board_visibility,game_history,study,study_files,notation -m unittest discover -s tests -v *> "$out/covered.log"
    if ($LASTEXITCODE) { throw 'Check covered.log' }
    & $py -B -m coverage report -m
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

Use an immutable checkout or archive and a dedicated local environment containing
the runtime pins and psutil. `tools/stability.py` forces Qt offscreen and replaces
the capture method with a synthetic canvas. It verifies the initial position, three
legal plies, history on disk, occlusion, flip, movement, resizing, recovery and child
exit on every cycle. Tracking remains active between cycles. Raw JSONL records separate
parent and engine resource samples. Only count completed cycles and actual elapsed
time after checking the process exit, the final closed record and the diagnostic log.
An interrupted or short run cannot meet a 24-hour gate.

```powershell
& $py -B -u tools/stability.py --engine $env:STOCKFISH_TEST_ENGINE --commit (git rev-parse HEAD) --seconds 86400 --interval 60 --output "$out/soak" *> "$out/soak.log"
```
