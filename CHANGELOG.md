# Changelog

## v1.1.0

- Added an offline English dictionary based on Open English WordNet 2025. Lookups check the entire selection in the dictionary, then the AI cache, then the configured local model.
- Renamed the popup action to **Retry with AI**. It generates a fresh AI answer even when the popup already shows a dictionary or cached answer.
- Added `Ctrl+Alt+Shift+Space` to toggle **Instant Explain Mode**.
- Added **Qwen3.5 9B Q6_K** as an experimental model in setup and **Switch Model**. The download is 7.46 GB. It uses more RAM or VRAM than the smaller presets and may be slow on CPU. Qwen3.5 4B remains the recommended setup choice.
- The Windows download is now named `installQMF.exe`. Setup places `QuickMeaningFinder.exe` and `Uninstall.exe` in the installation folder.

### Install or update

For a fresh install on 64-bit Windows 10 or 11, download `installQMF.exe` from the release assets and run it. Setup downloads the local engine and the model you choose. The dictionary is included with the installer.

For an existing installation, exit Quick Meaning Finder from the system tray. Copy `installQMF.exe` into your installation folder as `QuickMeaningFinder.exe`, replacing the previous executable. Open `QuickMeaningFinder.exe` to start the app.

See the [README](README.md) for shortcuts, settings, and source setup. [Dictionary attribution and licenses](assets/wordnet/NOTICE.txt)
