# Quick Meaning Finder

**Understand what you read on Windows—without leaving what you're reading.**

Highlight a word, phrase or passage in a PDF, browser or document. Get a plain-language explanation, ask a follow-up or pin it while you keep reading. Lookups run locally on Windows.

**New in 1.7.0 · [Quick Ask](#quick-ask)** — Highlight text and press `Ctrl+Alt+Space` to ask a question, translate a message or rewrite a sentence.

[**Download for Windows**](https://github.com/SidK2003/Quick-Meaning-Finder/releases/latest/download/installQMF.exe) · [Stable release notes](https://github.com/SidK2003/Quick-Meaning-Finder/releases/latest) · [Update QMF](#updating-qmf)

![Quick Meaning Finder demo](assets/workingdemo.gif)

After setup, lookups work offline. For English explanations, **Explain** checks the built-in dictionary and cached AI answers before loading the local model. **Ask** starts loading the model as soon as you click it. The model unloads after 240 seconds of inactivity by default.

## Setup

### Windows installer

1. Click **Download for Windows** at the top of this page.
2. Double-click the file. Keep the suggested installation folder or click **Browse** to choose where setup should create a `QMF` subfolder.
3. Choose how explanations open, whether to start at sign-in, and whether to create a desktop shortcut. Click **Next**.
4. Choose how to set up AI. **Use GPU acceleration** defaults to a compatible dedicated graphics card. Leave it unchecked to use the CPU. CPU support and Vulkan for compatible AMD and Intel GPUs are included. NVIDIA acceleration uses CUDA and may require a download. QMF saves all model and engine downloads in its installation folder.

   - **Download a recommended model** offers Qwen3.5 4B (2.74 GB), 2B (1.28 GB), or 9B Q6_K (7.46 GB, requires more resources).
   - **Use an existing GGUF model** lets you browse for a chat or instruction-tuned model. QMF reads the file in place and checks that it generates text. Quality varies by model.
   - **Continue without AI** installs the offline dictionary. Choose **Setup AI** in the tray or **Set up AI** in a lookup popup whenever you're ready.

5. When setup confirms the installation is complete, click **Launch Quick Meaning Finder**. Look for the gold magnifying glass in the Windows system tray and select some text to try it.

Setup restores its window when the installation succeeds or fails. If Windows keeps another app in front, the setup button flashes in the taskbar.

The executable supports 64-bit Windows 10 and 11 and bundles the Python runtime it needs. The suggested installation folder is `%LOCALAPPDATA%\QuickMeaningFinder`. After setup, launch `QMF.exe` from the installation folder or use the desktop shortcut if you created one. Explanations work offline.

If setup reports a missing Windows library, use the link in the setup window to install Microsoft Visual C++ Redistributable (x64), then retry.

### Updating QMF

**No uninstall is needed.** To upgrade a registered installation from 1.5.0 or 1.6.x, save any open explanations and run the new installer. Confirm the update to close and restart QMF in place. It keeps your models, Saved Terms, compatible cache entries and preferences. If you upgraded from 1.5.0, the launcher keeps its original name, QuickMeaningFinder.exe, so shortcuts still work.

The installer supports upgrades in place. It cannot install an older version over a newer one.

In 1.6.5 and later, **Check for Updates** in the tray checks GitHub for a newer stable release when you click it. Choose whether to open the release page. Download and run the installer yourself. QMF does not check in the background.

### Uninstalling QMF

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

Highlight “The experiment was terminated due to insufficient funding.” With local AI enabled, you might see “The experiment stopped because there wasn't enough money.” Choose **Pin** to keep that explanation visible while you look up another passage.

For a second language, try asking **Follow Up** to “Explain that in Spanish.” This changes one reply. Use **Explanation Language** in the tray to change the default for new lookups. AI can misread details, especially in translations and complex passages. Check important details against the source.

### Selection and shortcuts

- With **Show Buttons on Text Selection**, highlight text and choose **Explain** for a meaning or **Ask** for a question or task. Dictionary-only mode shows just **Explain**.
- In **Explain Automatically on Text Selection**, selecting text opens the popup automatically. Selections longer than 400 characters are skipped to avoid accidental lookups.
- Choose **Use Keyboard Shortcuts Only** to turn off both mouse triggers. In any mode, press `Ctrl+Shift+Space` to explain or `Ctrl+Alt+Space` to ask with local AI.
- The **Explain** button and hotkey use the full selection. If the AI needs more room to explain it, QMF asks you to select a shorter passage.
- For long selections (1,500 characters or more after extra whitespace is removed), QMF asks the AI for a short summary in everyday words. Use **Follow Up** to ask about details from the original text, including points the summary skipped.
- Press `Ctrl+Alt+Shift+Space` to toggle **Explain Automatically on Text Selection**.

### Quick Ask

Highlight a passage and click **Ask** or press **Ctrl+Alt+Space**. QMF starts loading the local model while you type. The popup previews up to two lines and uses the full selection as context. Press **Enter** to send a request of up to 400 characters or **Esc** to close. If the selection and request exceed the model's context, select a shorter passage.

Try “Why is this word used here?”, “Translate into Spanish” or “Rewrite this more politely”. Answers use your explanation language unless you request another.

After you send the first question, the input stays focused. You can draft your next question while the first reply streams. **Send** becomes available when the reply finishes. You can ask up to four follow-ups. **Retry with AI** starts over with the original question. **Save** keeps the selection, question, answer and completed follow-ups. Quick Ask skips the dictionary and explanation cache.

### Languages and popups

- Choose **Explanation Language** in the tray. Search 100 options by English or native name, use ↑ and ↓ to choose a result, then press **Enter** or click **Save**. The setting applies to new cards. Other languages bypass the English dictionary and need local AI for fresh answers. Quality varies by model and language. You can request a different language for a single follow-up.
- **Pin** up to three explanations and continue highlighting text for another lookup. Each card keeps its own history and language until closed. AI requests run one at a time. Closing a card cancels its request. Pinned cards last only until QMF exits.
- AI answers display bold, italics, bullets and headings as they stream. Copy and Save use readable plain text.
- Use **Copy Selected Text** to copy your highlight or **Copy Answer** to copy the explanation.
- Click **Save** to keep the selected text and explanation. Open **Saved Words & Explanations** from the tray to browse saves grouped by date, search the saved text and meanings, or sort alphabetically. Expand an entry to see its source and copy the text or meaning. Choose **Compact** or **Full meanings** to change how much text appears in the list.
- Click **Follow Up** after a result to send up to four questions or instructions in the same popup. Try “Suggest three alternatives” or “Explain it in simpler words”. The local model uses the selected text and earlier turns as context. With long inputs, it uses the most recent turns that fit. **Copy Answer** and **Save** include completed replies.
- Click **Retry with AI** to generate a fresh explanation for the current selection. This skips the dictionary and AI cache.
- In dictionary-only mode, **Retry with AI** and **Follow Up** show a short prompt beside **Set up AI**. Choose **Set up AI** to enable the feature without reinstalling QMF.
- If the AI reaches its reply limit, QMF automatically tries once more when there is room for a longer reply. **Incomplete answer** marks a partial reply that QMF excludes from the cache and saved terms.

### Tray controls

- Right-click the tray icon to change modes at any time.
- **AI Model** shows the current file. Choose **Setup AI** to configure local AI. If you move the file, choose **Locate model**. **Disable AI** keeps English dictionary lookups and matching cached answers available. Select English in **Explanation Language** for dictionary-only use.
- Choose **AI Processing Mode (CPU/GPU)** to switch between CPU and an available GPU without restarting. QMF keeps the same model and loads it on the next AI request. On systems with only integrated graphics, CPU is the default. You can try a listed integrated GPU at any time.
- **Change AI Model** lists GGUFs in the app’s `models` folder and files you’ve set up elsewhere. Choose **Locate** to reconnect a moved file or **Add Model** to browse for another file or download a missing preset. Presets already in the folder appear grayed out. Files you picked yourself are marked **(manually added)**.
- To quit, choose **Exit** from the tray menu or run `end.bat`.

Both the mouse trigger and the shortcut skip apps in `excluded_processes` and exclusive fullscreen Direct3D games.

## Settings

Choose **Advanced Settings (Restart Required)** to open `data/config.json` to change the shortcuts (`hotkey` and `ask_hotkey`), excluded apps, or idle timeout. After saving manual edits, choose **Exit** from the tray menu and relaunch Quick Meaning Finder to apply them. The model unloads after 240 seconds of inactivity by default in both CPU and GPU modes. The tray menu also lets you clear the cache, unload the model, switch between CPU and GPU when available, and enable **Start with Windows**.

QMF stores the active model in `model_path` and remembers previously configured files in `known_models`. The tray updates `ai_enabled` when you enable or disable AI. The `ai_hint_seen` setting records whether QMF has shown the first dictionary-miss explanation. [Example configuration](config.example.json)

`max_tokens` sets the reply limit for the initial explanation. `follow_up_max_tokens` sets the limit for each follow-up reply. Both default to 480 tokens. If a reply is cut off, QMF retries once with up to twice the limit if space permits. The 4,096-token context includes the prompt, selection, conversation history and answer. The first upgrade replaces saved values matching the former defaults (120, 240, 2,048 and 150 seconds) with the new defaults.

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

In floating button mode, QMF captures text when you click **Explain** or **Ask**. Instant Explain and the keyboard shortcuts start capture directly.

Quick Meaning Finder first tries to read the selection without using the clipboard. If the app requires Ctrl+C, Quick Meaning Finder tries to back up the current clipboard item in memory, sends Ctrl+C, and checks where the copy came from. It restores supported formats, including rich text, images and file lists, before looking up the text. A newer copy made after the read stays in place.

Some PDF readers copy text without identifying a clipboard owner. During an automatic copy, Quick Meaning Finder accepts a fresh update without an owner only while the original window and process remain active and it has seen no unrelated writer. It also recognizes helpers that share the source app's Windows package identity.

**If the backup fails, the original item can be lost.** Quick Meaning Finder clears its temporary copy and continues the lookup. If Windows blocks cleanup or the source cannot be verified, the temporary text may remain.
