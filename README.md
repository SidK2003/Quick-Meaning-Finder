<p align="center">
  <img src="assets/new symbol.png" width="72" height="72" alt="">
</p>

<h1 align="center">TxtSense</h1>

<p align="center">
  <strong>Highlight a passage. Get an answer right beside it.</strong>
</p>

<p align="center">
  Look up words offline in PDFs, browsers and documents.<br>
  Add a local AI model to explain a passage, translate a message or ask a follow-up.
</p>

<p align="center">
  <strong><a href="https://github.com/SidK2003/Quick-Meaning-Finder/releases/latest/download/installTxtSense.exe">Download for Windows</a></strong>
  &nbsp; · &nbsp; <a href="https://sidk2003.github.io/Quick-Meaning-Finder/">Website</a>
  &nbsp; · &nbsp; <a href="#updating-txtsense">Upgrade from QMF</a>
  &nbsp; · &nbsp; <a href="CHANGELOG.md">Release notes</a>
</p>

<p align="center">
  Windows 10 &amp; 11 (x64) &nbsp; · &nbsp; Free and open source &nbsp; · &nbsp; No account required
</p>

<p align="center">
  <a href="https://sidk2003.github.io/Quick-Meaning-Finder/media/txtsense.mp4">
    <img src="docs/media/explain.webp" width="100%" alt="Watch the TxtSense demo. A PDF reader highlights “The proposal is contingent upon approval” and sees “The plan will only happen if it gets approved.”">
  </a>
  <br>
  <a href="https://sidk2003.github.io/Quick-Meaning-Finder/media/txtsense.mp4">▶ Watch the 48-second demo</a>
</p>

## Try it on a selection

| Shortcut                                              | What it does                                                                                                           |
| ----------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| <kbd>Ctrl</kbd> + <kbd>Shift</kbd> + <kbd>Space</kbd> | **Explain** a word or passage. With English selected, local AI can also translate a short foreign phrase into English. |
| <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>Space</kbd>   | **[Ask](#quick-ask)** a question about the selection using local AI.                                                   |
| <kbd>Ctrl</kbd> + <kbd>Space</kbd>                    | **Switch** between selection buttons and keyboard-only mode.                                                           |

English explanations check the built-in dictionary and previously cached answers before loading the model. Ask starts loading the model while you type. All lookups run on your PC.

## Setup

### Windows installer

1. Click **Download for Windows** at the top of this page.
2. Double-click the file. Keep the suggested installation folder or click **Browse** to choose where setup should create a `TxtSense` subfolder.
3. Choose how explanations open, whether to start at sign-in, and whether to create a desktop shortcut. Click **Next**.
4. Choose how to set up AI. **Use GPU acceleration** defaults to a compatible dedicated graphics card. Leave it unchecked to use the CPU. CPU support and Vulkan for compatible AMD and Intel GPUs are included. NVIDIA acceleration uses CUDA and may require a download. TxtSense saves all model and engine downloads in its installation folder.

   - **Download a recommended model** offers Qwen3.5 4B (2.74 GB), 2B (1.28 GB), or 9B Q6_K (7.46 GB, requires more resources).
   - **Use an existing GGUF model** lets you browse for a chat or instruction-tuned model. TxtSense reads the file in place and checks that it generates text. Quality varies by model.
   - **Continue without AI** installs the offline dictionary. Choose **Setup AI** in the tray or **Set up AI** in a lookup popup whenever you're ready.

5. When setup confirms the installation is complete, click **Launch TxtSense**. Look for the gold magnifying glass in the Windows system tray and select some text to try it.

Setup restores its window when the installation succeeds or fails. If Windows keeps another app in front, the setup button flashes in the taskbar.

The executable supports 64-bit Windows 10 and 11 and bundles the Python runtime it needs. The suggested installation folder is `%LOCALAPPDATA%\TxtSense`. After setup, launch `TxtSense.exe` from the installation folder or use the desktop shortcut if you created one. Explanations work offline.

If setup reports a missing Windows library, use the link in the setup window to install Microsoft Visual C++ Redistributable (x64), then retry.

<a id="updating-qmf"></a>

### Updating TxtSense

**Quick Meaning Finder (QMF) is now TxtSense.** Save your open explanations and run `installTxtSense.exe` without uninstalling first. Confirm the update to restart the app in place. Your installation folder, models, Saved Terms, compatible cache entries and preferences stay in place. Existing shortcuts can keep their old names and continue to launch `QMF.exe` or `QuickMeaningFinder.exe`. New installations use `TxtSense.exe`.

Older links download `installQMF.exe`. Both files contain the same installer. Run just one.

The installer supports upgrades in place. It cannot install an older version over a newer one.

In 1.6.5 and later, **Check for Updates** in the tray checks GitHub for a newer stable release when you click it. Choose whether to open the release page. Download and run the installer yourself. TxtSense does not check in the background.

### Uninstalling TxtSense

Double-click **Uninstall.exe** in the installation folder and confirm. When asked whether to keep downloaded models and settings, choose one of these options.

- **Yes** (default) keeps the models, AI engine and settings for reinstalling offline.
- **No** removes downloaded presets, the AI engine and settings.
- **Cancel** leaves the app installed.

Both uninstall options remove cached explanations, the startup entry and app-created desktop shortcuts. Saved Terms and external GGUF files stay on disk.

To reinstall, select the previous installation folder itself in **Browse**. Confirm that you trust the folder to reuse its retained settings and models. Setup restores your selection mode and model paths. Choose startup and shortcut options again. If you kept settings, they are stored in `data/txtsense-settings.json` until setup restores `data/config.json`.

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
- Press **`Ctrl+Space`** to switch between **Show Buttons on Text Selection** and **Use Keyboard Shortcuts Only**. If automatic explanations are on, the first press switches to keyboard only. The next press restores the buttons. To turn automatic explanations back on, use the tray menu.
- The **Explain** button and hotkey use the full selection. If the AI needs more room to explain it, TxtSense asks you to select a shorter passage.
- For long selections (1,500 characters or more after extra whitespace is removed), TxtSense asks the AI for a short summary in everyday words. Use **Follow Up** to ask about details from the original text, including points the summary skipped.

### Quick Ask

Highlight a passage and click **Ask** or press **Ctrl+Alt+Space**. TxtSense starts loading the local model while you type. The popup previews up to two lines and uses the full selection as context. Press **Enter** to send a request of up to 400 characters or **Esc** to close. If the selection and request exceed the model's context, select a shorter passage.

Try “Why is this word used here?”, “Translate into Spanish” or “Rewrite this more politely”. Answers use your explanation language unless you request another.

After you send the first question, the input stays focused. You can draft your next question while the first reply streams. **Send** becomes available when the reply finishes. You can ask up to four follow-ups. **Retry with AI** starts over with the original question. **Save** keeps the selection, question, answer and completed follow-ups. Quick Ask skips the dictionary and explanation cache.

### Languages and popups

- Choose **Explanation Language** in the tray. Search 100 options by English or native name, use ↑ and ↓ to choose a result, then press **Enter** or click **Save**. The setting applies to new cards. Other languages bypass the English dictionary and need local AI for fresh answers. Quality varies by model and language. You can request a different language for a single follow-up.
- **Pin** up to three explanations and continue highlighting text for another lookup. Each card keeps its own history and language until closed. AI requests run one at a time. Closing a card cancels its request. Pinned cards last only until TxtSense exits.
- AI answers display bold, italics, bullets and headings as they stream. Copy and Save use readable plain text.
- Hover over an action icon for a second to see its name. Use **Copy Selected Text** to copy your highlight or **Copy Answer** to copy the explanation.
- Click **Save** to keep the selected text and explanation. Open **Saved Words & Explanations** from the tray to browse saves grouped by date, search the saved text and meanings, or sort alphabetically. Expand an entry to see its source and copy the text or meaning. Choose **Compact** or **Full meanings** to change how much text appears in the list.
- Click **Follow Up** after a result to send up to four questions or instructions in the same popup. Try “Suggest three alternatives” or “Explain it in simpler words”. The local model uses the selected text and earlier turns as context. With long inputs, it uses the most recent turns that fit. **Copy Answer** and **Save** include completed replies.
- Click **Retry with AI** to generate a fresh explanation for the current selection. This skips the dictionary and AI cache.
- In dictionary-only mode, **Retry with AI** and **Follow Up** show a short prompt beside **Set up AI**. Choose **Set up AI** to enable the feature without reinstalling TxtSense.
- If the AI reaches its reply limit, TxtSense automatically tries once more when there is room for a longer reply. **Incomplete answer** marks a partial reply that TxtSense excludes from the cache and saved terms.

### Tray controls

- Right-click the tray icon to change modes at any time.
- **AI Model** shows the current file. Choose **Setup AI** to configure local AI. If you move the file, choose **Locate model**. **Disable AI** keeps English dictionary lookups and matching cached answers available. Select English in **Explanation Language** for dictionary-only use.
- Choose **AI Processing Mode (CPU/GPU)** to switch between CPU and an available GPU without restarting. TxtSense keeps the same model and loads it on the next AI request. On systems with only integrated graphics, CPU is the default. You can try a listed integrated GPU at any time.
- **Change AI Model** lists GGUFs in the app’s `models` folder and files you’ve set up elsewhere. Choose **Locate** to reconnect a moved file or **Add Model** to browse for another file or download a missing preset. Presets already in the folder appear grayed out. Files you picked yourself are marked **(manually added)**.
- To quit, choose **Exit** from the tray menu or run `end.bat`.

Mouse lookups and the Explain and Ask shortcuts skip apps in `excluded_processes` and exclusive fullscreen Direct3D games.

## Settings

Choose **Advanced Settings (Restart Required)** to open `data/config.json` to change the shortcuts (`hotkey`, `ask_hotkey` and `selection_toggle_hotkey`), excluded apps, or idle timeout. After saving manual edits, choose **Exit** from the tray menu and relaunch TxtSense to apply them. The model unloads after 240 seconds of inactivity by default in both CPU and GPU modes. The tray menu also lets you clear the cache, unload the model, switch between CPU and GPU when available, and enable **Start with Windows**.

The selection toggle is global. If you use `Ctrl+Space` in another app, set `"selection_toggle_hotkey": "Ctrl+Alt+B"` or disable the toggle with `"selection_toggle_hotkey": ""`. If Windows cannot register the toggle, the tray menu still works. Explain and Ask take priority over a conflicting toggle shortcut.

TxtSense stores the active model in `model_path` and remembers previously configured files in `known_models`. The tray updates `ai_enabled` when you enable or disable AI. The `ai_hint_seen` setting records whether TxtSense has shown the first dictionary-miss explanation. [Example configuration](config.example.json)

`max_tokens` sets the reply limit for the initial explanation. `follow_up_max_tokens` sets the limit for each follow-up reply. Both default to 480 tokens. If a reply is cut off, TxtSense retries once with up to twice the limit if space permits. The 4,096-token context includes the prompt, selection, conversation history and answer. The first upgrade replaces saved values matching the former defaults (120, 240, 2,048 and 150 seconds) with the new defaults.

Saved terms and their window preferences are stored locally in `data/saved_terms.db`. The saved list is independent of the AI cache and stays in the installation folder if you uninstall the app. AI cache entries match the full selection, including capitalization, along with the configured model and lookup prompt. Extra spaces and line breaks are ignored. If an older build cached a partial reply, choose **Retry with AI** for that selection or **Clear Cache** from the tray menu.

When running from source, use `powershell -ExecutionPolicy Bypass -File .\run.ps1` for console output.

## Build the Windows installer

On 64-bit Windows with Python 3.13 and Tkinter, run these commands from the repository root.

```powershell
python -m pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File .\scripts\build_windows.ps1
```

The build writes `dist/installTxtSense.exe` and an identical `dist/installQMF.exe` for older links, both with the offline dictionary and CPU and Vulkan engines. The first build downloads pinned versions of WordNet and llama.cpp and verifies their checksums. The build machine supplies the x64 Visual C++ runtime DLLs. You can also build the installer on demand with the [GitHub Actions workflow](.github/workflows/windows-build.yml).

Use `-OutputDirectory .cache` with the build script to write the installer to `.cache`. Run the Windows tests with `python -m unittest discover -s tests -v`.

The dictionary uses Open English WordNet 2025 and Princeton WordNet. [Attribution and license notices](assets/wordnet/NOTICE.txt)

## Clipboard behavior

In floating button mode, TxtSense captures text when you click **Explain** or **Ask**. Instant Explain and the keyboard shortcuts start capture directly.

TxtSense first tries to read the selection without using the clipboard. If the app requires Ctrl+C, TxtSense tries to back up the current clipboard item in memory, sends Ctrl+C, and checks where the copy came from. It restores supported formats, including rich text, images and file lists, before looking up the text. A newer copy made after the read stays in place.

Some PDF readers copy text without identifying a clipboard owner. During an automatic copy, TxtSense accepts a fresh update without an owner only while the original window and process remain active and it has seen no unrelated writer. It also recognizes helpers that share the source app's Windows package identity.

**If the backup fails, the original item can be lost.** TxtSense clears its temporary copy and continues the lookup. If Windows blocks cleanup or the source cannot be verified, the temporary text may remain.
