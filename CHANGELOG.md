# Changelog

## v1.8.0

**Quick Meaning Finder is now TxtSense**

Run `installTxtSense.exe` to update without uninstalling first. New Windows installations use `TxtSense.exe`. Existing installations keep their folders, launchers, shortcuts, settings, models and Saved Terms. Older links to `installQMF.exe` deliver the same installer. Run only one.

Uninstall now asks whether to keep downloaded models, the AI engine and settings. Choose **Yes** and reinstall in the same folder to restore them. Saved Terms and external models survive either uninstall option.

**Selection shortcuts**

Press **Ctrl+Space** to switch between selection buttons and keyboard-only mode. This replaces the Ctrl+Alt+Shift+Space shortcut for Instant Explain. Automatic explanations remain available in the tray. Change or disable the new shortcut with `selection_toggle_hotkey` in Advanced Settings.

**Popup actions**

Copy Answer, Copy Selected Text, Save, Retry with AI and Follow Up now share one row of icons. A sliders icon appears in the same row when you need to set up AI or locate a model. Hover over an icon for one second to see its name in a rounded tooltip.

**Popup animations**

- Cards fade in with a slight upward movement and fade out when dismissed. Fast dictionary results can settle to their final height before the card appears.
- Action icons light up gently on hover. In Explain, clicking **Follow Up** reveals the input and Send button together. In Ask, the input is ready immediately.
- Newly sent questions briefly appear in gold in both Ask and Explain. Turning off Windows animation effects disables these transitions.
- Animated Explain and Ask popups stay off the Windows taskbar, including when pinned.

**Popup source labels**

Completed answers now show Dictionary, Local AI, Cached AI, and AI follow-up in soft gold. Loading and temporary messages stay gray.

**English translations in Explain**

With English selected and local AI set up, highlight a word, phrase or short sentence in another language and choose **Explain** to get an English translation. For example, “¿Dónde está la estación?” becomes “Where is the station?” If the English dictionary matches the selection first, choose **Retry with AI**.

English highlights still get plain-language explanations. Passage summaries, Ask, follow-ups and other language settings are unchanged. This update uses the existing local AI model and requires no extra download.

**Dark theme and readability improvements**

Setup, the language picker, popup cards and Saved Terms now share a refreshed dark theme with updated fonts, spacing and clearer keyboard focus indicators.

- Fixed a Windows issue where typing after opening **Ask** could send keystrokes to the previous app.
- Shortened long card titles and adjusted the two-line selection preview in **Ask** to keep it from wrapping onto a third line.
- Improved spacing in **Saved Terms** so the search field and dropdowns fit at higher Windows display scaling.

## v1.7.0

**Quick Ask**

Highlight text and choose **Ask** to ask a specific question, translate a message or rewrite a sentence. QMF loads the model while you type and waits for your request before generating a reply. Choose **Explain** for the usual explanation.

### What's new since v1.6.5

- Press `Ctrl+Alt+Space` to open Ask with the current selection. `Ctrl+Shift+Space` still opens Explain. Ask requires local AI.
- Review a two-line preview and ask about the full passage. Draft your next question while the first answer streams. Send up to four follow-ups.
- Pin a conversation to keep reading. Save keeps the original highlight, question, answer and completed follow-ups. Retry starts over with the original question.
- Explain now requests a short summary in everyday language for selections of 1,500 characters or more. The model's context limit still applies.
- Fixed a scrolling glitch that could make the popup jump to the top while an answer streamed.
- Renamed the tray options to **Show Buttons on Text Selection** and **Use Keyboard Shortcuts Only**. Removed **Copy Diagnostics**.

### Install or update on Windows 10 or 11 (x64)

Download [installQMF.exe](https://github.com/SidK2003/Quick-Meaning-Finder/releases/download/v1.7.0/installQMF.exe) and run it. Save open cards before updating. QMF restarts in place and keeps your models, saved terms and preferences. If you already installed the 1.7.0 test build, you have the same features and can skip this update.

## v1.6.5

Choose the language of your first explanation, keep several passages open and update QMF without uninstalling it.

### Install or update on Windows x64

Download **installQMF.exe** from the release assets and run it. If you already use v1.5.0 or v1.6.0-beta.1, save open explanations first. Confirm the update to restart QMF in place. Your models, saved terms and preferences stay in place. Choose **Check for Updates** in the tray to check GitHub for future stable releases.

### What's new since v1.5.0

- **Explanation languages (#4)** — Search 100 languages by English or native name. Use the arrow keys and Enter to choose one. New lookups and follow-ups use your choice. You can ask for a different language for one reply.
- **Multiple popups (#5)** — Pin up to three explanations and keep using a fourth popup for new selections. Each has its own follow-up history. AI requests run one at a time.
- **Readable answers (#6)** — AI prompts ask for everyday words first, followed by brief definitions where useful. Bold, italics, bullets and headings display while answers stream. Copy and Save keep plain text.
- **GPU support (#3)** — Switch between CPU and a compatible GPU from the tray. Vulkan support for AMD and Intel is bundled. NVIDIA uses CUDA. Beta testing confirmed the RX 9070 XT and RX 6800.
- **Longer replies** — The default context is 4,096 tokens. Initial answers and follow-ups get 480 tokens each, with one longer retry when space permits. The model unloads after four idle minutes by default.

The offline dictionary is English only. Other languages require local AI, and quality varies by model and language. This release supports one default language at a time and does not automatically color-code translations.

[Setup and usage guide](README.md)

## v1.6.0-beta.1

This Windows x64 beta adds GPU support for compatible AMD and Intel devices. Local testing covered an integrated AMD Radeon GPU, an NVIDIA RTX 4070 SUPER and CPU mode. Dedicated Radeon and Intel testing is still needed.

- Choose **AI Processing Mode (CPU/GPU)** to switch between CPU and compatible graphics cards. The installer includes Vulkan and an independent CPU engine. NVIDIA users can download CUDA support.
- The tray uses clearer labels for text selection, AI setup, model changes, saved explanations and Windows startup. **Setup AI** opens after the window is ready.
- **Change AI Model** identifies manually added files. **Follow Up** accepts questions and instructions. **Copy Diagnostics** prepares a local troubleshooting report.
- Launch the installed app with `QMF.exe`. The installer remains `installQMF.exe`.

## v1.5.0

- Install the dictionary on its own or use a local GGUF offline with the bundled CPU engine. GPU acceleration is selected by default on compatible NVIDIA PCs.
- Set up or disable AI from the tray. Dictionary-only lookups keep the AI buttons available and explain how to enable them.
- Switch between local models, reconnect moved files, and add new models from the tray. Setup saves downloads in the QMF installation folder.
- **Add Model** grays out presets already in the models folder. External GGUF files stay in place, and QMF keeps separate cached answers for files with the same name in different folders.
- The installer, app, setup windows, Saved Terms, and tray now share a gold magnifying-glass icon. The tray icon turns gray when paused and shows a gold dot during Instant Explain.

### Installing offline

Download [installQMF.exe](https://github.com/SidK2003/Quick-Meaning-Finder/releases/download/v1.5.0/installQMF.exe) and transfer it to the offline PC. Choose **Continue without AI** or **Use an existing GGUF model**. If the GPU option appears, clear it to use the bundled CPU engine. You can enable GPU support from the tray once you're online.

### Upgrading from v1.4.1

This update also improves clipboard restoration and uses the full selection for manual lookups. QMF retries cut-off answers when space permits and keeps incomplete replies out of the cache. If you retained a cache from v1.4.5 or earlier, choose **Clear Cache** once to remove older entries. Your saved terms stay available.

## v1.4.7

- Simplified AI cache lookups. QMF uses the case-sensitive key directly and skips a second capitalization check on each hit.
- **Upgrading with a cache from v1.4.5 or earlier?** Choose **Clear Cache** once from the tray menu. Older entries can mix up capitalization or contain incomplete answers. Clearing the cache leaves **Saved Terms** intact.

## v1.4.6

- When the AI runs out of room for a reply, QMF retries once if a longer reply can fit. It marks any remaining partial answer as **Incomplete answer** and keeps it out of the cache and saved terms.
- Manual lookups now use the full selection. QMF asks for a shorter passage if the model cannot fit the text and its explanation together.
- The AI cache now distinguishes capitalization, so phrases like “I work in IT.” and “I work in it.” get separate explanations.

## v1.4.5

- Fixed duplicate screenshots in Windows clipboard history after lookups. QMF marks automatic restores to skip history, so the original item stays available for Ctrl+V.

## v1.4.4

- Fixed a failed lookup that left the highlighted text on the clipboard in SumatraPDF and Kitab. Quick Meaning Finder now recognizes a fresh copy without an owner while the original window and process are still active.
- Added support for copies made by helpers that share the source app's Windows package identity, including WhatsApp's WebView2 helper.

## v1.4.3

- In floating button mode, selection capture starts when you click **Explain**. You can look up a single letter. Instant Explain still filters accidental selections.
- When a direct read fails, Quick Meaning Finder sends Ctrl+C automatically. It tries to restore the previous clipboard item, including formatting, images and file lists. If backup fails, it clears the verified temporary copy and continues the lookup.
- Capture checks the source window, password field and clipboard owner before using copied text. A newer item copied after the read stays in place. Exiting gives pending clipboard cleanup time to finish.

## v1.4.1

- Added dark mode to Windows setup and the tray menu. Setup uses clear checkmarks, radio indicators, and keyboard focus highlights. Windows contrast themes keep their system colors.
- Follow-up replies now default to one short sentence and follow the format you ask for. The highlighted text is the main source for facts about the passage.

### Install or update

Download `installQMF.exe` from the release assets. For a fresh installation, run the installer. To update an existing installation, exit Quick Meaning Finder from the tray, copy the installer over `QuickMeaningFinder.exe` in the installation folder, and launch it again.

See the [README](README.md) for setup and usage.

## v1.4.0

- Drag any edge or corner of the explanation popup to resize it. The text rewraps as you drag, and the size applies to the current lookup.
- Windows setup shows each model’s download size and updates the description when you select a model. The completion screen confirms the installation and provides a **Launch Quick Meaning Finder** button.
- The setup header and system tray menu show the app version.
- The local model now unloads after 150 seconds of inactivity by default. A saved idle timeout takes precedence.

### Install or update

Download `installQMF.exe` from the release assets. For a fresh installation, run the installer. To update an existing installation, exit Quick Meaning Finder from the tray, copy the installer over `QuickMeaningFinder.exe` in the installation folder, and launch it again.

See the [README](README.md) for setup and usage.

## v1.3.0

- Ask up to four follow-up questions in the explanation popup. Ask for a simpler explanation, a practical example, or how a related idea works. The conversation continues after the model unloads while idle. **Copy Answer** and **Save** include the completed conversation.
- **Pin** keeps the explanation open when you click or type in another window. Use **Ctrl+Backspace** to delete the previous word in the follow-up field.
- Expand a saved term to see which model generated its explanation or whether it came from the dictionary. Older saves without a recorded source show **Source unknown**.
- The explanation popup and **Saved Terms** use slim, dark scrollbars that appear when needed. The empty Saved Terms message stays in place when you scroll.
- Windows setup checks the start-at-sign-in option by default and uses clearer download messages. The settings file and tray menu remind you to exit and relaunch after manual edits.

### Install or update

Download `installQMF.exe` from the release assets. For a fresh installation, run the installer. To update an existing installation, exit Quick Meaning Finder from the tray, copy the new installer over `QuickMeaningFinder.exe` in the installation folder, and launch it again.

See the [README](README.md) for setup and usage.

## v1.2.0

- Added **Saved Terms** to the tray menu. Save the current text and explanation, browse entries grouped by date, search saved text and meanings, and sort alphabetically. The window remembers its size, sort order, and display preference. Saved terms are stored locally and survive clearing the AI cache.
- Added **Copy Selected Text** for the original highlight, including line breaks. **Copy Answer** copies the explanation.
- Added **Ask a Follow-Up**. The configured local model uses the selection and its explanation to answer one question below the original result.
- Revised the lookup and follow-up prompts for short, plain-English explanations. Highlighted questions are treated as text to explain. Answers made with the revised prompt have their own cache entries. Requests about a Wikipedia rollout report that Wikipedia lookup is unavailable.
- Setup restores its window on success or failure and flashes the taskbar button if Windows keeps another app in front.

### Install or update

Download `installQMF.exe` from the release assets. For a fresh install, run the installer and choose a model. To update an existing install, exit Quick Meaning Finder from the tray, copy the new installer over `QuickMeaningFinder.exe` in the installation folder, and launch `QuickMeaningFinder.exe` again.

See the [README](README.md) for setup, shortcuts, and saved terms.

## v1.1.0

- Added an offline English dictionary based on Open English WordNet 2025. Lookups check the entire selection in the dictionary, then the AI cache, then the configured local model.
- Renamed the popup action to **Retry with AI**. It generates a fresh AI answer even when the popup already shows a dictionary or cached answer.
- Added `Ctrl+Alt+Shift+Space` to toggle **Instant Explain Mode**.
- Added **Qwen3.5 9B Q6_K** in setup and **Switch Model**. The download is 7.46 GB. It uses more RAM or VRAM than the smaller presets and may be slow on CPU. Qwen3.5 4B remains the recommended setup choice.
- The Windows download is now named `installQMF.exe`. Setup places `QuickMeaningFinder.exe` and `Uninstall.exe` in the installation folder.

### Install or update

For a fresh install on 64-bit Windows 10 or 11, download `installQMF.exe` from the release assets and run it. Setup downloads the local engine and the model you choose. The dictionary is included with the installer.

See the [README](README.md) for shortcuts, settings, and source setup. [Dictionary attribution and licenses](assets/wordnet/NOTICE.txt)
