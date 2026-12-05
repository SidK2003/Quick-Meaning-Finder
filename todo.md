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

- [x] **Packaging & First-Run Onboarding — One-Click `start.bat` & `end.bat` + Windows Auto-Start** *(User Request)*
  - Added `start.bat` (`scripts/launch_app.py`, `scripts/onboarding.py`) so cloning the repo and clicking `start.bat` runs an interactive first-time terminal walkthrough, sets up `.venv`/runtime/model strictly inside the project folder, then launches silently in the system tray. The setup window waits for a keypress when setup completes.
  - Added automatic NVIDIA GPU detection (`src/gpu_check.py`) with CPU fallback (both at download time in `scripts/download_llm.py` and at runtime in `src/main.py`) plus clear Windows tray toast notifications (`src/tray.py`) for startup mode and idle VRAM unload.
  - Setup offers Qwen3.5 2B and 4B in Q4_K_M, saves the selected model, and reuses it on the CPU when CUDA acceleration is unavailable.
  - Added `end.bat` (`scripts/stop_app.py` + `ShutdownSignal`) to cleanly and completely stop the tray app and project-local `llama-server.exe`.
  - Added Windows Auto-Start (`src/autostart.py`, `HKCU\...\Run`, also toggleable from the system tray) so the lightweight tray listener starts on boot without loading the AI model.

- [x] **Instant Explain Mode (Zero-Click Auto-Explain)** *(User Request)*
  - Added an **Instant Explain Mode** toggle in the system tray menu (`src/tray.py`, with a gold corner indicator on the tray icon when active), backed by `instant_explain_mode` in `src/config.py` / `config.example.json` and direct lookup dispatch in `src/main.py` (`_on_selection_candidate`).
  - Added the **Instant Explain Mode** prompt (`On` / `Off`) into `scripts/onboarding.py` alongside a note that it can be toggled anytime from the system tray icon.

- [x] **Dismiss the Explainer with Mouse or Keyboard**
  - Close the explainer when the user presses a key or clicks any mouse button outside the card.

- [x] **Resource Usage Breakdown (RAM & VRAM)**
  - Measured the tray app at about 73 MiB RAM while idle and 80 MiB with the explainer open. Simulating a PC without an NVIDIA GPU or driver reduced idle usage to about 48 MiB.
  - Benchmarked Qwen3.5 2B and 4B in Eco-GPU and CPU-only modes. Both used zero dedicated VRAM in CPU-only mode. After unloading, the model server exited and only the tray app remained. See [Memory Usage](README.md#memory-usage) for the benchmark figures.

---

## Upcoming Phases & Requested Features

- [ ] **Later Feature — Follow-Up Chat Inside the Popup Card** *(User Request)*
  - Add an input box / follow-up bar inside the explanation card so you can ask follow-up questions about the highlighted word or phrase (multi-turn conversation context within the current popup session).

- [ ] **Phase 4 — Optional Wikipedia Fallback**
  - Add a **"Search Wikipedia"** button inside the popup (especially useful when the local model outputs `"Unknown term"` for obscure proper nouns).

- [ ] **Later UI Polish — Copy Selected Term** *(User Request)*
  - Add an option in the popup card to copy the selected term itself (e.g., a copy icon next to the term header or a **"Copy Term"** button), alongside the existing option to copy the definition.

- [ ] **Later Feature — Voice Input (Whisper STT) for Follow-Up Chat** *(User Request)*
  - Add local speech-to-text support (Whisper) so users can speak follow-up questions in the follow-up chat card.
  - **Strict Lazy Loading:** Load and run the Whisper model and STT code only when the user clicks the microphone icon in the follow-up card, minimizing idle RAM/VRAM usage.
