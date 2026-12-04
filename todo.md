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

---

## Upcoming Phases & Requested Features

- [x] **Phase 3 — Daily-Driver Polish, Tray Controls & SQLite Cache**
  - System tray icon (`pystray`) with Pause/Resume auto-button, manual Unload VRAM button, CPU vs Eco-GPU toggle, and clean Exit.
  - Local SQLite definition cache (`data/cache.db`) for `< 5 ms` repeat lookups (zero VRAM wake-up on cache hits).
  - Single-instance lock + editable `data/config.json` / exclusion list shortcut.

- [ ] **Later Packaging — One-Click `start.bat` & `end.bat` + Windows Auto-Start** *(User Request)*
  - Add `start.bat` so cloning the repo and clicking `start.bat` launches the app cleanly in the background (no terminal clutter).
  - Add `end.bat` so clicking `end.bat` cleanly stops the running app and `llama-server.exe`.
  - Add Windows Auto-Start support so the program launches automatically when Windows boots.

- [ ] **Later Feature — Follow-Up Chat Inside the Popup Card** *(User Request)*
  - Add an input box / follow-up bar inside the explanation card so you can ask follow-up questions about the highlighted word or phrase (multi-turn conversation context within the current popup session).

- [ ] **Later Analysis — Resource Usage Breakdown (VRAM & RAM)** *(User Request)*
  - Measure and document exact memory footprint across states:
    1. Python app idle memory (before model loads / after idle unload).
    2. `llama-server.exe` system RAM + RTX 4070 Super VRAM while model is loaded (`Qwen3.5-2B-Q4_K_M`).
    3. Exact RAM & VRAM freed after `IDLE_UNLOAD_SECONDS` triggers.

- [ ] **Phase 4 — Optional Wikipedia Fallback**
  - Add a **"Search Wikipedia"** button inside the popup (especially useful when the local model outputs `"Unknown term"` for obscure proper nouns).
