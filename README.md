# Quick Meaning Finder

> **Platform Support:** Windows only (as of now).

A lightweight, system-wide Windows quick-definition tool powered by a local LLM (`llama-server`).
Highlight any word or phrase anywhere on Windows (browsers, PDFs, Word, editors, etc.), click the quick-search button (or press a hotkey), and get an instant, plain-English explanation in a small floating card.

## Key Features (Planned Phases)

- **Phase 0 (Foundation):** Git setup, Python 3.11 `.venv` + caches strictly on `D:\` (zero writes to `C:\`), and automated download of `llama-server` (CUDA) + a lightweight `.gguf` model.
- **Phase 1 (Core Engine & Popup):** Managed `llama-server` with Eco-GPU + customizable idle auto-unload timer (frees RTX VRAM when not in use), streaming explanation popup, anti-hallucination prompt (`"Unknown term"` fallback), **"Explain like I'm 10"** button, and a global hotkey trigger.
- **Phase 2 (System-Wide Floating Button):** Low-level mouse hook (`WH_MOUSE_LL`), `IDC_IBEAM` cursor filtering, Windows UI Automation + safe clipboard-preserving text capture, and a process blocklist (ignores terminals, fullscreen games, password managers).
- **Phase 3 (Daily-Driver Polish):** System tray controls, SQLite definition cache (`< 5 ms` repeat lookups), and settings editor.
- **Phase 4 (Optional Wikipedia Fallback):** Optional **"Search Wikipedia"** button inside the popup for obscure proper nouns.

## Project Structure

```text
Quick Meaning Finder/
├── .gitignore
├── README.md
├── requirements.txt
├── config.example.json
├── scripts/
│   ├── setup.ps1          # Creates .venv & installs deps strictly inside this folder
│   └── download_llm.py    # Downloads llama-server (CUDA) + lightweight .gguf model here
├── src/                   # Application source code (added phase by phase)
├── .venv/                 # [ignored] Local Python 3.11 environment
├── .cache/                # [ignored] Local pip & temp caches (keeps C: clean)
├── runtime/llama/         # [ignored] Bundled llama-server.exe + CUDA runtime DLLs
├── models/                # [ignored] Local .gguf model files
└── data/                  # [ignored] User config, SQLite cache, logs
```

## Quick Setup (Phase 0)

Run from PowerShell inside the project root:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

To download only the runtime & model later (or switch models):

```powershell
.\.venv\Scripts\python.exe .\scripts\download_llm.py
```
