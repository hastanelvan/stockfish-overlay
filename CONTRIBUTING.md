# Contributing to Stockfish Overlay

A useful report starts with a position we can replay. Include Windows
architecture, application revision, Python version for a source install,
language, scale and engine version when relevant. Describe the expected and
observed results. Share only a synthetic image, a complete FEN or a small
PGN you have permission to publish. Use the [private reporting
instructions](SECURITY.md) for security concerns.

## Set up a change

1. Read the [current checkpoint](docs/development-status.md), [roadmap](ROADMAP.md)
   and [architecture decisions](docs/architecture.md). Use a feature branch
   and preserve existing work.
2. Use a trusted, writable local checkout outside a sync folder. Run
   `install.bat` with a standard x64 CPython 3.11–3.15. Start study with
   `run_study.bat`. See [setup and troubleshooting](README.md#start-from-source-on-windows).
3. Reproduce the problem in an isolated fixture. Add a regression test and
   keep the fix focused. Check both English and Turkish when changing text,
   layout, shortcuts or accessibility. Preserve authorship and include the
   source and license for any new asset.
4. Follow the [verification procedure](docs/testing.md). Keep a full log
   outside the checkout. Use a trusted Stockfish executable for integration
   tests. Report every skipped or blocked check, including any missing
   engine or Windows privilege. Use Ruff with the project's QA pins.

Use offline examples or explicitly authorized training material only. Keep
automated GUI tests offscreen. Visible window and installer exercises need
a clean, isolated Windows session. Never drive another user's desktop.

## Before review

Run `git diff --check`, inspect the patch and keep credentials, caches,
virtual environments, binaries, personal paths, private records and logs
out of commits. In the pull request describe the problem, evidence before
and after, affected versions and unresolved risks. Include workload details
for performance claims. For packaging changes, check the [third-party
notices](THIRD_PARTY_NOTICES.md) and reproduce the
[Windows integrity checks](docs/windows.md). A successful test run alone
does not authorize a release.
