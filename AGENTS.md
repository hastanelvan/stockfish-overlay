# Stockfish Overlay

Read [the current checkpoint](docs/development-status.md) before continuing work. Record
verified milestones there and keep the [roadmap](ROADMAP.md) scoped to the release gates.

* Use Windows x64 standard CPython 3.11–3.15. Run tests from the repo root with
  `$env:QT_QPA_PLATFORM='offscreen'` and `.venv\Scripts\python.exe -B -m unittest discover -s tests -v`.
  `STOCKFISH_TEST_ENGINE` selects a verified external executable. Report skips explicitly.
* Work with local study boards, authorized practice, recorded games and synthetic images.
  No live games or global input automation. Native UI and installer exercises need an
  isolated desktop or clean disposable VM. Use unique temporary folders outside OneDrive.
* Reproduce before fixing. Add regression cases for ambiguous frames and stale replies
  as well as positive cases. Keep raw failure and benchmark logs outside source control.
* Preserve the last verified board, legal stack and history across view-only changes.
  Never promote an uncertain visual guess into a confirmed move. Treat an engine path
  as executable code. Clear obsolete analysis and join only workers the application owns.
* Check both languages and existing launchers. Keep the engine separate over UCI.
  Review source, attribution and licenses for every artifact. Never commit downloaded
  binaries, settings, private images or machine-specific paths.
* Inspect Git status and staged contents before local checkpoints. Preserve owner changes.
  Publication and remote changes need explicit authorization.
