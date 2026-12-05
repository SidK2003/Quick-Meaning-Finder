# Quick Meaning Finder

> **Find the meaning of a word, a phrase, or a sentence in one click without breaking your flow.**

Reading a research paper, PDF, article, or codebase and hit an unfamiliar word or dense sentence? **Quick Meaning Finder** is a lightweight, system-wide Windows utility that gives you instant, plain-English explanations right where you are—in browsers, PDFs, Word, VS Code, or any other app—without switching tabs or copy-pasting into a search bar.

Powered by a **100% local LLM** (`llama-server`), it runs privately on your own machine with zero API keys, zero subscriptions, and zero cloud tracking.

---

## Why Quick Meaning Finder?

- **One-Click Floating Button:** Highlight any word, phrase, or sentence with your mouse and a sleek, non-focus-stealing **Explain** button appears right beside your cursor.
- **Global Hotkey (`Ctrl+Shift+Space`):** Prefer the keyboard? Select text anywhere and press `Ctrl+Shift+Space` for an instant popup card.
- **"Explain Like I'm 10" (ELI10):** Simplify technical jargon or complex explanations into everyday language with a single click inside the card.
- **Eco-GPU & Idle Auto-Unload:** Streams fast responses on your NVIDIA GPU and automatically frees VRAM after `180s` of inactivity (customizable), so it never slows down your games or creative apps.
- **Sub-5 ms Repeat Lookups:** A local SQLite cache stores previous definitions for near-instant repeat lookups without even waking the model.
- **Smart & Unobtrusive:** Automatically stays out of your way in fullscreen games, terminals, and password managers (fully customizable via an exclusion list).
- **System Tray Controls:** Pause/resume the floating button, manually unload VRAM, switch between Eco-GPU and CPU mode, or edit settings directly from the tray.
- **Self-Contained & Clean:** Everything—Python `.venv`, pip caches, `llama-server`, models, and SQLite cache—lives inside the project folder.

---

## Installation

### Prerequisites
- **OS:** Windows 10 / 11
- **Python:** Python 3.11
- **GPU (Optional):** NVIDIA GPU with CUDA support for fast local inference (also supports CPU mode)

### Setup

1. **Clone the repository:**
   ```powershell
   git clone https://github.com/SidK2003/Quick-Meaning-Finder.git
   cd Quick-Meaning-Finder
   ```

2. **Run the automated setup script:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
   ```
   This creates an isolated `.venv` inside the project folder, installs all Python dependencies, and downloads `llama-server` (CUDA) along with the lightweight `Qwen3.5-2B-Q4_K_M.gguf` model.

   *(Optional)* To re-download or update the LLM runtime and model separately later:
   ```powershell
   .\.venv\Scripts\python.exe .\scripts\download_llm.py
   ```

---

## Usage

### Start the App
Run from PowerShell inside the project root:
```powershell
powershell -ExecutionPolicy Bypass -File .\run.ps1
```

### How It Works
- **Highlight & Click:** Select any word, phrase, or sentence in any app → click the floating **Explain** button that appears near your cursor.
- **Keyboard Shortcut:** Select text and press **`Ctrl+Shift+Space`**.
- **Simplify:** Click **"Explain like I'm 10"** on the popup card for a simpler breakdown.
- **System Tray:** Right-click the tray icon to:
  - Pause / Resume the floating button
  - Unload VRAM manually
  - Toggle Eco-GPU vs. CPU mode
  - Open `data/config.json` or exit cleanly

---

## Configuration

On first run, a local `data/config.json` file is created (based on `config.example.json`). You can customize:
- `hotkey`: Global trigger shortcut (default: `"Ctrl+Shift+Space"`)
- `idle_unload_seconds`: Seconds of inactivity before freeing GPU VRAM (default: `180`)
- `gpu_layers`: Number of model layers offloaded to GPU (`99` for full GPU, `0` for CPU mode)
- `auto_float_button`: Enable or disable the floating **Explain** button on text selection
- `excluded_processes`: Apps (such as terminals and password managers) where the floating button is disabled

---

## Project Structure

```text
Quick Meaning Finder/
├── .gitignore
├── README.md
├── requirements.txt
├── config.example.json    # Default configuration template
├── run.ps1                # Launches the app using the local environment
├── scripts/
│   ├── setup.ps1          # Creates local .venv, installs deps & downloads LLM
│   └── download_llm.py    # Downloads llama-server (CUDA) + .gguf model
├── src/                   # Application source code
├── .venv/                 # [ignored] Local Python 3.11 environment
├── .cache/                # [ignored] Local pip & temp caches
├── runtime/llama/         # [ignored] Bundled llama-server.exe + CUDA DLLs
├── models/                # [ignored] Local .gguf model files
└── data/                  # [ignored] User config, SQLite cache & logs
```
