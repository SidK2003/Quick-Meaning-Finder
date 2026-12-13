# Quick Meaning Finder

Quick Meaning Finder is a Windows tray app that explains selected words, phrases, and sentences in a popup.

[**Download for Windows**](https://github.com/SidK2003/Quick-Meaning-Finder/releases/latest/download/installQMF.exe)

![Quick Meaning Finder demo](assets/workingdemo.gif)

After setup, lookups work offline. The app checks the whole selection against the built-in English dictionary, then checks for a saved AI answer from the configured model. It loads the local model only when it needs a fresh AI answer. The model unloads after 150 seconds of inactivity by default.

## Setup

### Windows installer

1. Click **Download for Windows** at the top of this page.
2. Double-click the file. Keep the suggested installation folder or click **Browse** to choose where setup should create a `QMF` subfolder. Setup keeps the executable, engine, model, settings, and cache in the installation folder.
3. Choose **Qwen3.5 4B** (recommended, about 2.74 GB), **Qwen3.5 2B** (lower memory use, about 1.28 GB), or **Qwen3.5 9B Q6_K** (experimental, 7.46 GB), then select how you want explanations to open. The 9B model uses more RAM or VRAM while running and may be slow on CPU.
4. The app is set to start when you sign in to Windows. Clear the checkbox during setup or turn off **Start on Windows Boot** from the tray menu at any time. You can also add a desktop shortcut during setup.
5. When setup confirms the installation is complete, click **Launch Quick Meaning Finder**. Look for the blue magnifying glass in the Windows system tray and select some text to try it.

Setup restores its window when the installation succeeds or fails. If Windows keeps another app in front, the setup button flashes in the taskbar.

The executable supports 64-bit Windows 10 and 11 and bundles the Python runtime it needs. The suggested installation folder is `%LOCALAPPDATA%\QuickMeaningFinder`. After setup, launch `QuickMeaningFinder.exe` from the installation folder or use the desktop shortcut if you created one. Explanations work offline.

If setup reports a missing Windows library, use the link in the setup window to install Microsoft Visual C++ Redistributable (x64), then retry.

To update existing installation, first uninstall everything, download new release and install again (sounds kind of dumb Ik)

To uninstall, double-click **Uninstall.exe** in the installation folder and confirm. It closes Quick Meaning Finder and removes everything.

### Run from source

Requires 64-bit Windows 10 or 11 and Python 3.10 or newer with Tkinter. Setup needs internet access to download dependencies, the dictionary, the server, and the model. Setup stores them in the project folder. The app uses a compatible NVIDIA GPU when CUDA is available and runs on the CPU otherwise.

```powershell
git clone https://github.com/SidK2003/Quick-Meaning-Finder.git
cd Quick-Meaning-Finder
.\start.bat
```

`start.bat` opens setup and launches the app in the system tray. Choose Qwen3.5 2B, 4B, or the experimental 9B Q6_K model. Run `start.bat` again to change these settings. Press Enter to keep your current choices.

## Usage

- Select text and click the floating **Explain** button.
- In **Instant Explain Mode**, selecting text opens the popup automatically. Selections longer than 400 characters are skipped to avoid accidental lookups.
- Press `Ctrl+Shift+Space` to look up selected text in any mode.
- The **Explain** button and hotkey use the full selection. If the AI needs more room to explain it, QMF asks you to select a shorter passage.
- Press `Ctrl+Alt+Shift+Space` to toggle **Instant Explain Mode**.
- Use **Copy Selected Text** to copy your highlight or **Copy Answer** to copy the explanation.
- Click **Save** to keep the selected text and explanation. Open **Saved Terms** from the tray to browse saves grouped by date, search the saved text and meanings, or sort alphabetically. Expand an entry to see its source and copy the text or meaning. Choose **Compact** or **Full meanings** to change how much text appears in the list.
- Click **Ask a Follow-Up** after a result to ask up to four questions in the same popup. Ask for simpler explanations, examples, or how a related idea works in practice. The local model uses the selected text and earlier turns as context. With long inputs, it uses the most recent turns that fit. **Copy Answer** and **Save** include completed replies.
- Click **Retry with AI** to generate a fresh explanation for the current selection. This skips the dictionary and AI cache.
- If the AI reaches its reply limit, QMF automatically tries once more when there is room for a longer reply. **Incomplete answer** marks a partial reply that QMF excludes from the cache and saved terms.
- Right-click the tray icon to change modes at any time.
- The tray menu shows the configured model's filename under **Configured model**, even when the model is unloaded.
- Choose **Switch Model** from the tray menu to choose Qwen3.5 2B, 4B, or 9B Q6_K. The app downloads the model if needed, keeps the previous download, and switches while staying in the tray.
- To quit, choose **Exit** from the tray menu or run `end.bat`.

Both the mouse trigger and the shortcut skip apps in `excluded_processes` and exclusive fullscreen Direct3D games.

## Settings

Open `data/config.json` from the tray menu to change the hotkey, excluded apps, or idle timeout. After saving manual edits, choose **Exit** from the tray menu and relaunch Quick Meaning Finder to apply them. The model unloads after 60 seconds of inactivity by default in both CPU and GPU modes. The tray menu also lets you clear the cache, unload the model, switch between CPU and GPU when available, and enable launch at sign-in.

`max_tokens` sets the reply limit for the initial explanation. `follow_up_max_tokens` sets the limit for each follow-up reply.

Saved terms and their window preferences are stored locally in `data/saved_terms.db`. The saved list is independent of the AI cache and stays in the installation folder if you uninstall the app. AI cache entries match the full selection, including capitalization, along with the configured model and lookup prompt. Extra spaces and line breaks are ignored. If an older build cached a partial reply, choose **Retry with AI** for that selection or **Clear Cache** from the tray menu.

When running from source, use `powershell -ExecutionPolicy Bypass -File .\run.ps1` for console output.

## Build the Windows installer

On 64-bit Windows with Python 3.13 and Tkinter, run these commands from the repository root.

```powershell
python -m pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File .\scripts\build_windows.ps1
```

The build prepares and bundles the offline dictionary, then writes `dist/installQMF.exe`. The first build needs internet access to fetch the pinned WordNet release. You can also build it on demand with the [GitHub Actions workflow](.github/workflows/windows-build.yml).

Use `-OutputDirectory .cache` with the build script to write the installer to `.cache`. Run the Windows tests with `python -m unittest discover -s tests -v`.

The dictionary uses Open English WordNet 2025 and Princeton WordNet. [Attribution and license notices](assets/wordnet/NOTICE.txt)

## Clipboard behavior

In floating button mode, highlighting text only shows **Explain**. Click it to start the lookup. Instant Explain and the lookup hotkey start capture directly.

Quick Meaning Finder first tries to read the selection without using the clipboard. If the app requires Ctrl+C, Quick Meaning Finder tries to back up the current clipboard item in memory, sends Ctrl+C, and checks where the copy came from. It restores supported formats, including rich text, images and file lists, before looking up the text. A newer copy made after the read stays in place.

Some PDF readers copy text without identifying a clipboard owner. During an automatic copy, Quick Meaning Finder accepts a fresh update without an owner only while the original window and process remain active and it has seen no unrelated writer. It also recognizes helpers that share the source app's Windows package identity.

**If the backup fails, the original item can be lost.** Quick Meaning Finder clears its temporary copy and continues the lookup. If Windows blocks cleanup or the source cannot be verified, the temporary text may remain.
