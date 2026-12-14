# Quick Meaning Finder

**Understand what you read on Windows—without leaving what you're reading.**

Highlight any word, phrase, or dense sentence in PDFs, browsers, or docs to get an instant popup explanation. Free, open-source, and 100% offline.

[**Download the Windows beta**](https://github.com/SidK2003/Quick-Meaning-Finder/releases/tag/v1.6.0-beta.1) · [Stable release](https://github.com/SidK2003/Quick-Meaning-Finder/releases/latest)

![Quick Meaning Finder demo](assets/workingdemo.gif)

After setup, lookups work offline. The app checks the whole selection against the built-in English dictionary, then checks for a saved AI answer from the configured model. It loads the local model only when it needs a fresh AI answer. The model unloads after 150 seconds of inactivity by default.

## Setup

### Windows installer

1. Click **Download for Windows** at the top of this page.
2. Double-click the file. Keep the suggested installation folder or click **Browse** to choose where setup should create a `QMF` subfolder.
3. Choose how explanations open, whether to start at sign-in, and whether to create a desktop shortcut. Click **Next**.
4. Choose how to set up AI. **Use GPU acceleration** defaults to a compatible dedicated graphics card. Leave it unchecked to use the CPU. CPU and Vulkan support are included. NVIDIA acceleration may require a download. QMF saves all model and engine downloads in its installation folder.

   - **Download a recommended model** offers Qwen3.5 4B (2.74 GB), 2B (1.28 GB), or 9B Q6_K (7.46 GB, requires more resources).
   - **Use an existing GGUF model** lets you browse for a chat or instruction-tuned model. QMF reads the file in place and checks that it generates text. Quality varies by model.
   - **Continue without AI** installs the offline dictionary. Choose **Setup AI** in the tray or **Set up AI** in a lookup popup whenever you're ready.

5. When setup confirms the installation is complete, click **Launch Quick Meaning Finder**. Look for the gold magnifying glass in the Windows system tray and select some text to try it.

Setup restores its window when the installation succeeds or fails. If Windows keeps another app in front, the setup button flashes in the taskbar.

The executable supports 64-bit Windows 10 and 11 and bundles the Python runtime it needs. The suggested installation folder is `%LOCALAPPDATA%\QuickMeaningFinder`. After setup, launch `QMF.exe` from the installation folder or use the desktop shortcut if you created one. Explanations work offline.

If setup reports a missing Windows library, use the link in the setup window to install Microsoft Visual C++ Redistributable (x64), then retry.

To update, exit QMF, uninstall the previous version, then run the new installer. Uninstalling removes downloaded presets and settings.

To uninstall, double-click **Uninstall.exe** in the installation folder and confirm. QMF removes its downloaded presets, engine, settings, and cache. Saved Terms and GGUF files selected outside the installation folder stay on disk.

### Run from source

Requires 64-bit Windows 10 or 11 and Python 3.10 or newer with Tkinter. Setup needs internet access to download dependencies, the dictionary, the server, and the model. Setup stores them in the project folder. The app prefers a compatible dedicated GPU and can also run on the CPU.

```powershell
git clone https://github.com/SidK2003/Quick-Meaning-Finder.git
cd Quick-Meaning-Finder
.\start.bat
```

`start.bat` opens setup and launches the app in the system tray. Choose Qwen3.5 2B, 4B, or 9B Q6_K (requires more resources). Run `start.bat` again to change these settings. Press Enter to keep your current choices.

## Usage

- With **Show Explain Button on Text Selection**, highlight text and click **Explain**.
- In **Explain Automatically on Text Selection**, selecting text opens the popup automatically. Selections longer than 400 characters are skipped to avoid accidental lookups.
- Choose **Explain Using Keyboard Shortcut Only** to turn off both mouse triggers. Press `Ctrl+Shift+Space` to look up selected text in any mode.
- The **Explain** button and hotkey use the full selection. If the AI needs more room to explain it, QMF asks you to select a shorter passage.
- Press `Ctrl+Alt+Shift+Space` to toggle **Explain Automatically on Text Selection**.
- Use **Copy Selected Text** to copy your highlight or **Copy Answer** to copy the explanation.
- Click **Save** to keep the selected text and explanation. Open **Saved Words & Explanations** from the tray to browse saves grouped by date, search the saved text and meanings, or sort alphabetically. Expand an entry to see its source and copy the text or meaning. Choose **Compact** or **Full meanings** to change how much text appears in the list.
- Click **Follow Up** after a result to send up to four questions or instructions in the same popup. Try “Suggest three alternatives” or “Explain it in simpler words”. The local model uses the selected text and earlier turns as context. With long inputs, it uses the most recent turns that fit. **Copy Answer** and **Save** include completed replies.
- Click **Retry with AI** to generate a fresh explanation for the current selection. This skips the dictionary and AI cache.
- In dictionary-only mode, **Retry with AI** and **Follow Up** show a short prompt beside **Set up AI**. Choose **Set up AI** to enable the feature without reinstalling QMF.
- If the AI reaches its reply limit, QMF automatically tries once more when there is room for a longer reply. **Incomplete answer** marks a partial reply that QMF excludes from the cache and saved terms.
- Right-click the tray icon to change modes at any time.
- **AI Model** shows the current file. Choose **Setup AI** to configure local AI. If you move the file, choose **Locate model**. **Disable AI** keeps dictionary lookups and matching cached answers available.
- Choose **AI Processing Mode (CPU/GPU)** to switch between CPU and an available GPU without restarting. QMF keeps the same model and loads it on the next AI request. On systems with only integrated graphics, CPU is the default. You can try a listed integrated GPU at any time.
- **Change AI Model** lists GGUFs in the app’s `models` folder and files you’ve set up elsewhere. Choose **Locate** to reconnect a moved file or **Add Model** to browse for another file or download a missing preset. Presets already in the folder appear grayed out. Files you picked yourself are marked **(manually added)**.
- **Copy Diagnostics** copies technical details and the last recorded engine error for troubleshooting. You decide whether to share them. It excludes file paths, custom model filenames, selections and AI replies.
- To quit, choose **Exit** from the tray menu or run `end.bat`.

Both the mouse trigger and the shortcut skip apps in `excluded_processes` and exclusive fullscreen Direct3D games.

## Settings

Choose **Advanced Settings (Restart Required)** to open `data/config.json` to change the hotkey, excluded apps, or idle timeout. After saving manual edits, choose **Exit** from the tray menu and relaunch Quick Meaning Finder to apply them. The model unloads after 150 seconds of inactivity by default in both CPU and GPU modes. The tray menu also lets you clear the cache, unload the model, switch between CPU and GPU when available, and enable **Start with Windows**.

QMF stores the active model in `model_path` and remembers previously configured files in `known_models`. The tray updates `ai_enabled` when you enable or disable AI. The `ai_hint_seen` setting records whether QMF has shown the first dictionary-miss explanation. [Example configuration](config.example.json)

`max_tokens` sets the reply limit for the initial explanation. `follow_up_max_tokens` sets the limit for each follow-up reply.

Saved terms and their window preferences are stored locally in `data/saved_terms.db`. The saved list is independent of the AI cache and stays in the installation folder if you uninstall the app. AI cache entries match the full selection, including capitalization, along with the configured model and lookup prompt. Extra spaces and line breaks are ignored. If an older build cached a partial reply, choose **Retry with AI** for that selection or **Clear Cache** from the tray menu.

When running from source, use `powershell -ExecutionPolicy Bypass -File .\run.ps1` for console output.

## Build the Windows installer

On 64-bit Windows with Python 3.13 and Tkinter, run these commands from the repository root.

```powershell
python -m pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File .\scripts\build_windows.ps1
```

The build writes `dist/installQMF.exe` with the offline dictionary and CPU and Vulkan engines. The first build downloads pinned versions of WordNet and llama.cpp and verifies their checksums. The build machine supplies the x64 Visual C++ runtime DLLs. You can also build the installer on demand with the [GitHub Actions workflow](.github/workflows/windows-build.yml).

Use `-OutputDirectory .cache` with the build script to write the installer to `.cache`. Run the Windows tests with `python -m unittest discover -s tests -v`.

The dictionary uses Open English WordNet 2025 and Princeton WordNet. [Attribution and license notices](assets/wordnet/NOTICE.txt)

## Clipboard behavior

In floating button mode, highlighting text only shows **Explain**. Click it to start the lookup. Instant Explain and the lookup hotkey start capture directly.

Quick Meaning Finder first tries to read the selection without using the clipboard. If the app requires Ctrl+C, Quick Meaning Finder tries to back up the current clipboard item in memory, sends Ctrl+C, and checks where the copy came from. It restores supported formats, including rich text, images and file lists, before looking up the text. A newer copy made after the read stays in place.

Some PDF readers copy text without identifying a clipboard owner. During an automatic copy, Quick Meaning Finder accepts a fresh update without an owner only while the original window and process remain active and it has seen no unrelated writer. It also recognizes helpers that share the source app's Windows package identity.

**If the backup fails, the original item can be lost.** Quick Meaning Finder clears its temporary copy and continues the lookup. If Windows blocks cleanup or the source cannot be verified, the temporary text may remain.
