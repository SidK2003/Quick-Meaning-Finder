# Quick Meaning Finder — Project TODO & Roadmap

## Completed
- [x] **Phase 0 — Project Foundation & D-Drive Isolation**
  - Git initialized, `.gitignore` configured to exclude `.venv/`, `.cache/`, `runtime/`, `models/`, `data/`.
  - Python 3.11 `.venv` created strictly on `D:\` (`scripts/setup.ps1`).
  - Bundled `llama-server.exe` (CUDA 12.4) + `Qwen3.5-2B-Q4_K_M.gguf` downloaded into `runtime/` and `models/` (`scripts/download_llm.py`).
- [x] **Phase 1 — Core Eco-GPU Engine, Popup UI & Hotkey**
  - Managed `llama-server.exe` with customizable `IDLE_UNLOAD_SECONDS` in `src/main.py`.
  - Streaming SSE client with anti-hallucination `"Unknown term"` guardrail and `"Explain like I'm 10"` button.
  - Sleek frameless dark `tkinter` card + global hotkey (`Ctrl+Shift+Space`).

- [x] **Phase 2 — System-Wide Floating Button & Smart Capture**
  - Low-level mouse hook (`WH_MOUSE_LL`) detecting drag selections, double-clicks, and Shift+Clicks anywhere on Windows (Brave, PDFs, Word, VS Code, Notepad, etc.).
  - `IDC_IBEAM` cursor filtering + automatic D3D fullscreen game detection (`QUNS_RUNNING_D3D_FULL_SCREEN`) + process exclusion list (terminals, password managers).
  - Non-focus-stealing (`WS_EX_NOACTIVATE`) floating `"Explain"` button near cursor with auto-timeout.

- [x] **Phase 3 — Daily-Driver Polish, Tray Controls & SQLite Cache**
  - System tray icon (`pystray`) with Pause/Resume auto-button, manual Unload VRAM button, CPU vs Eco-GPU toggle, Clear Cache, and clean Exit.
  - Local SQLite definition cache (`data/cache.db`) for `< 5 ms` repeat lookups (zero VRAM wake-up on cache hits) + Retry button to bypass cache.
  - Single-instance lock (`Local\QuickMeaningFinder_SingleInstance` + `data/app.pid`) + editable `data/config.json` / exclusion list shortcut.

---

## Upcoming Phases & Requested Features

- [ ] **Later Packaging — One-Click `start.bat` & `end.bat` + Windows Auto-Start** *(User Request)*
  - Add `start.bat` so cloning the repo and clicking `start.bat` sets up/launches the app cleanly in the background (no persistent terminal clutter).
  - Add clear first-run & runtime user notifications (Windows tray toast / brief startup status):
    - e.g., `"Setting up local environment / downloading model..."` on first launch when `.venv`, `llama-server.exe`, or `.gguf` is missing.
    - Automatic GPU check with clear fallback notice: e.g., `"No compatible NVIDIA GPU found — running in CPU mode"` vs `"Running on GPU (auto-unloads after 180s idle to free VRAM)"`.
    - Status notification when the model unloads due to idle timeout or is ready in the system tray.
  - Add `end.bat` so clicking `end.bat` cleanly and completely stops the running app and `llama-server.exe`.
  - Add Windows Auto-Start support so the program launches automatically when Windows boots. (Model doesn't get loaded just the program starts)
  - Even on a user's PC everything should be downloaded (models, cache, libraries) in the root directory of the project only, just like how it's for me.

- [ ] **Later Feature — Follow-Up Chat Inside the Popup Card** *(User Request)*
  - Add an input box / follow-up bar inside the explanation card so you can ask follow-up questions about the highlighted word or phrase (multi-turn conversation context within the current popup session).

- [ ] **Later Analysis — Resource Usage Breakdown (VRAM & RAM)** *(User Request)*
  - Measure and document exact memory footprint across states:
    1. Python app idle memory (before model loads / after idle unload).
    2. `llama-server.exe` system RAM + RTX 4070 Super VRAM while model is loaded (`Qwen3.5-2B-Q4_K_M`).
    3. Exact RAM & VRAM freed after `IDLE_UNLOAD_SECONDS` triggers.

- [ ] **Phase 4 — Optional Wikipedia Fallback**
  - Add a **"Search Wikipedia"** button inside the popup (especially useful when the local model outputs `"Unknown term"` for obscure proper nouns).

- [ ] **Later UI Polish — Copy Selected Term** *(User Request)*
  - Add an option in the popup card to copy the selected term itself (e.g., a copy icon next to the term header or a **"Copy Term"** button), alongside the existing option to copy the definition.

- [ ] **Later Feature — Instant Lookup Mode (Zero-Click Auto-Explain)** *(User Request)*
  - Add an **Instant Lookup Mode** toggle to the system tray menu (magnifying-glass icon).
  - When enabled, selecting any text skips the floating `"Explain"` button completely and pops up the explanation card directly and automatically.

- [ ] **Later Feature — Voice Input (Whisper STT) for Follow-Up Chat** *(User Request)*
  - Add local speech-to-text support (Whisper) so users can speak follow-up questions in the follow-up chat card.
  - **Strict Lazy Loading:** Load and run the Whisper model and STT code only when the user clicks the microphone icon in the follow-up card, minimizing idle RAM/VRAM usage.

- [ ] **Later Onboarding — Interactive First-Run Setup Wizard in `start.bat`** *(User Request)*
  - When `start.bat` runs for the first time, open a terminal window that briefly introduces the app and shows live status updates for what is happening (e.g., environment setup, `"Model is downloading..."`).
  - Provide simple one-time setup prompts in the terminal so the user can configure:
    - **Windows Auto-Start** on boot (`Yes` / `No`).
    - **Instant Lookup Mode** (`On` / `Off`), informing the user that this setting can also be toggled anytime from the system tray icon.
  - Once setup finishes and the app launches into the system tray, close the setup terminal cleanly.
