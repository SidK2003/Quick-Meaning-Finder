# TxtSense

TxtSense is a Windows 10/11 x64 tray app. It explains selected text using an offline
English dictionary and an optional local llama.cpp server. Keep lookups local
and the dictionary usable without a model, network connection or GPU.

## Working in this repository

- Read [design.md](design.md) before designing or changing the website, Windows UI
  or brand assets. Keep the guide in sync when shared visual conventions change.
- Check `git status --short` before editing. Preserve unrelated changes, including
  local previews. Use `README.md` for user workflows and `CHANGELOG.md` for release history.
- Target Python 3.10+ with Tkinter. Prefer the standard library and the existing
  pinned dependencies in `requirements.txt`. Keep build tools in `requirements-build.txt`.
- Treat `data/`, `models/`, `runtime/`, `.venv/`, `.cache/` and `dist/` as local state.
  Keep downloads, logs, databases, generated bundles and executables out of Git.
  Use tracked scripts in `scripts/` for setup and releases. Local experiments in
  `.cache/` can target real installations or publish releases.

## Run and test

Use PowerShell from the repository root. On a fresh checkout, install just the
source dependencies with `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1`.
The tests do not require model downloads, a running tray app or live inference.

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

For a focused run, append `-p 'test_lookup.py'` and substitute the relevant filename.
Add regression tests alongside the behavior being changed. Use temporary folders,
mocked engines and synthetic selections. Run the full suite after Python changes.

| Change | Tests in `tests/` |
| --- | --- |
| Hooks, selection eligibility, copy ownership and cleanup | `test_capture.py`, `test_windows_clipboard.py` |
| Dictionary and cache routing, streaming, retry and cancellation | `test_lookup.py` |
| Prompts, card state, focus, Markdown and in-place upgrades | `test_reading.py` |
| Setup, model relocation, configuration, GPU selection and fallback | `test_ai_setup.py`, `test_processing.py` |

The clipboard integration test uses a private window station. The Tk card test
uses a separate desktop. A child exit code of 77 skips that check. If Windows
cannot create the isolated environment, retry in the build environment below
and report any remaining skips. Keep the tests off the user's active desktop.

For interactive testing, `.\start.bat` runs onboarding and launches the app.
`.\start.bat --no-launch` still changes settings and may download gigabytes.
After setup, `powershell -NoProfile -ExecutionPolicy Bypass -File .\run.ps1 --test-term sunrise`
launches with console output and opens a lookup. Exit through the tray or
`.\end.bat` when done with your instance.

## Desktop behavior to preserve

- **Capture.** `src/main.py` connects `mouse_hook.py` and `hotkey.py` to `capture.py`.
  Keep slow work out of low-level hooks. Check foreground window and process,
  exclusions, fullscreen state and password fields. Try UI Automation before
  Ctrl+C. Keep the original selection for copying and a whitespace-normalized
  version for lookup. Only Instant Explain applies the 400-character selection limit.
- **Clipboard.** In `src/clipboard.py`, verify ownership and sequence before reading
  or restoring. Preserve newer copies. Finish cleanup of a verified copy even
  after cancellation, and wait for cleanup before destroying the owner window.
  Preserve pointer-sized Win32 signatures and release only handles still owned by TxtSense.
- **Windows and threads.** Send worker results through `MeaningPopupManager.post_*`
  in `src/popup_ui.py`. Tk widgets belong on the main thread. Keep request IDs,
  cancellation, language and history independent for each card. Reuse `src/ui_style.py`
  and `src/windows_theme.py`. Check Ask keyboard focus, pinning, streaming scroll
  position and display scaling when changing the UI.
- **Lookups.** In `QuickMeaningApp._run_stream_worker`, English Explain checks
  WordNet, then the AI cache, then the model. Other languages skip WordNet.
  Ask can warm the server before submission. Ask and follow-ups bypass both
  lookup sources. Retry with AI skips both reads and updates the cache only
  after a fresh explanation completes.
- **Prompts and storage.** Treat highlighted text as quoted data. Keep
  `explanation_parts()` and `prompt_key()` in `src/llm_client.py` aligned. Preserve the
  full selection, case, model identity and language-specific prompt in cache keys.
  Never cache failed, cancelled or incomplete answers. Keep `src/saved_terms.py`
  independent of `src/cache_db.py`. Saved Terms survive cache clearing and uninstall.
- **Local AI.** Preserve loopback defaults, serialized generation and the
  `server.use()` lifetime guard in `src/llm_server.py`. Validate candidates in
  `src/ai_setup.py` before committing preferences. Temporary CPU fallback must leave
  the saved GPU choice intact. Keep selections, prompts, personal paths and raw
  logs out of diagnostics.
- **Settings and installs.** Use `PROJECT_ROOT` for bundled resources and `APP_ROOT`
  for writable state in `src/config.py`. Merge changes with `update_user_config()`.
  Update loading, saving, `config.example.json` and documentation together for new
  settings. Preserve external GGUF paths, legacy launcher names, downgrade checks
  and rollback in `src/updates.py`. Test upgrades and uninstall in disposable folders.

## Windows build and releases

Use x64 Python 3.13 with Tkinter and the x64 Visual C++ runtime for packaging.
With that interpreter as `python`, create the build environment once, then use it
for tests and PyInstaller.

```powershell
python -m venv .cache\windows-build
.\.cache\windows-build\Scripts\python.exe -m pip install -r requirements-build.txt
.\.cache\windows-build\Scripts\python.exe -B -m unittest discover -s tests -v
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_windows.ps1 -Python .\.cache\windows-build\Scripts\python.exe
```

The build packages `scripts/windows_app.py` into `dist/installTxtSense.exe` and the identical `dist/installQMF.exe` compatibility copy. Use
`-OutputDirectory .cache\build-check` for a scratch build. Source setup uses
`scripts/onboarding.py`. The packaged app uses `src/first_run.py` for graphical
setup and dispatches `Uninstall.exe` to `src/uninstall.py`. Check both setup paths
when changing downloads or defaults. Keep the WordNet and CPU/Vulkan checksums
and license notices intact. CUDA and GGUF model downloads are separate.

`.github/workflows/windows-build.yml` runs on manual dispatch or a `v*` tag, tests
startup with a clean profile and uploads the installer. Tag pushes also create a
draft release. Only tag or publish when requested. For releases, align
`src/__init__.py` (`__version__`), changelog and user-facing documentation.

## Website

`docs/` is the static GitHub Pages site. Keep the TxtSense name and both Windows download aliases.
Keep asset URLs relative and retain font and icon licenses.
Preview with `python -m http.server 8000 --bind 127.0.0.1 --directory docs`.
Check narrow and wide layouts, keyboard navigation, example buttons and captions,
the demo dialog and direct video link, and the `installQMF.exe` download target.

## Launch film

When present, `Demos/Launch Film/` is the editable local production workspace.
Git ignores all of `Demos/`, including source, storyboards, fonts and recordings.
Preserve it during cleanup. Check `planning/Production.md`, the requested cut,
its renderer and `references/` before editing. The film README labels an older
58-second fade edit as current. Confirm the intended variant from the task.

- **48.2-second Gold cut.** From `Demos/Launch Film/`, the `pause` variant in
  `tools/export-v3.py` runs `tools/draw-v3.cjs` with `scenes/inline.js`. The local
  Node renderer uses `@napi-rs/canvas`, bundled fonts and a 1920 × 1080 design
  space. Keep font licenses and check line breaks across languages.
- **Preview.** Check syntax with `node --check scenes/inline.js`. To render a
  silent 720p review, run `python -B tools/export-v3.py review pause`. This
  replaces `renders/pause-review.mp4`. Review timing around the 15-frame hold
  and check that the cursor, selection, popup and sound cues stay in sync.
- **Final export.** `python -B tools/export-v3.py final pause` writes silent
  1080p and 4K masters. `python -B tools/verify-v3.py pause` checks those masters.
  `python -B tools/chime.py` uses NumPy, SciPy and the archived WAV takes to
  write the Pen track and mux both Gold MP4s. These commands overwrite outputs.
  Check the final files separately for 48.2 seconds, 30 fps and 48 kHz stereo.
  The scripts look for FFmpeg under the repo's `.cache/video-test/imageio_ffmpeg/binaries/`.
- **Other cuts.** Keep preview exports separate from `docs/media/txtsense.mp4`.
  When asked to publish a different cut, update the website's displayed duration,
  accessible film description and audio assumptions to match.

## Project skills

The four optional skills in `.agents/skills/` come from
[github/awesome-copilot](https://github.com/github/awesome-copilot/tree/162f673bfd07588d9b5ae48517b5327cbe93dc54/skills).
When updating, review the upstream diff and scripts, retain the MIT license and
update the pinned link.

- `test-gap-audit` identifies missing regression tests. Its helper skips files named
  `main.py`, so inspect `QuickMeaningApp` and its callers directly.
- `ai-prompt-engineering-safety-review` reviews Explain, Ask and follow-up prompts.
- `github-actions-hardening` reviews build and release workflow permissions and inputs.
- `web-design-reviewer` checks the rendered website under `docs/`.
