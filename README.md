# Quick Meaning Finder

> **Find the meaning of a word, a phrase, or a sentence in one click without breaking your flow.**

Reading a research paper, PDF, article, or codebase and hit an unfamiliar word or dense sentence? **Quick Meaning Finder** is a lightweight, system-wide Windows utility that gives you instant, plain-English explanations right where you are—in browsers, PDFs, Word, VS Code, or any other app—without switching tabs or copy-pasting into a search bar.

Powered by a **100% local LLM** (`llama-server`), it runs privately on your own machine with zero API keys, zero subscriptions, and zero cloud tracking.

---

## Why Quick Meaning Finder?

- **One-Click Floating Button (or Zero-Click Instant Explain):** Highlight any word, phrase, or sentence with your mouse and click the sleek, non-focus-stealing **Explain** button right beside your cursor—or enable **Instant Explain Mode** from the tray to open explanations directly upon selection.
- **Global Hotkey (`Ctrl+Shift+Space`):** Prefer the keyboard? Select text anywhere and press `Ctrl+Shift+Space` for an instant popup card.
- **"Explain Like I'm 10" (ELI10):** Simplify technical jargon or complex explanations into everyday language with a single click inside the card.
- **Eco-GPU & Idle Auto-Unload:** Streams fast responses on your NVIDIA GPU and automatically frees VRAM after `180s` of inactivity (customizable), so it never slows down your games or creative apps.
- **Sub-5 ms Repeat Lookups:** A local SQLite cache stores previous definitions for near-instant repeat lookups without even waking the model.
- **Smart & Unobtrusive:** Automatically stays out of your way in fullscreen games, terminals, and password managers (fully customizable via an exclusion list).
- **System Tray Controls:** Pause/resume the floating button, manually unload VRAM, switch between Eco-GPU and CPU mode, toggle Windows Auto-Start, or edit settings directly from the tray.
- **One-Click Launch & Clean Exit:** Double-click `start.bat` for guided first-time setup and background launch (with automatic GPU/CPU detection), and `end.bat` to stop everything cleanly.
- **Self-Contained & Clean:** Everything—Python `.venv`, pip caches, `llama-server`, models, and SQLite cache—lives inside the project folder.

---

## Installation

### Prerequisites
- **OS:** Windows 10 / 11
- **Python:** Python 3.10 or newer with Tkinter (3.11 recommended)
- **GPU (Optional):** NVIDIA GPU with CUDA support for fast local inference (also supports CPU mode)

### Setup (One-Click)

1. **Clone the repository:**
   ```powershell
   git clone https://github.com/SidK2003/Quick-Meaning-Finder.git
   cd Quick-Meaning-Finder
   ```

2. **Double-click `start.bat`** (or run `.\start.bat` from terminal):
   On your first launch, a short terminal walkthrough opens to:
   - Create an isolated Python `.venv` and install lightweight dependencies strictly inside this folder (`scripts/setup.ps1`).
   - Detect whether a compatible NVIDIA GPU is available and install the CUDA or CPU build of `llama-server` when needed.
   - Let you choose **Qwen3.5 2B Q4_K_M** (default, about 1.28 GB) or **Qwen3.5 4B Q4_K_M** (about 2.74 GB) and download the selected model if needed. When CUDA acceleration is unavailable, the app runs the selected model on the CPU.
   - Let you toggle **Windows Auto-Start** (`Yes` / `No`), **Instant Explain Mode** (`On` / `Off`), and **Auto Floating Button** (`On` / `Off`), then launch quietly into your system tray.

   Setup checks the configured model file. If an existing Python environment cannot run, setup saves it under `.cache/venv-backup-*` before creating a replacement.
   When setup finishes, press Enter or any other key to dismiss the setup prompt.

   *(Optional)* Run `.\start.bat` again to change the model or review your other settings. Press Enter to keep a saved choice. The wizard applies the settings by restarting the tray app if it is running. To manually run setup or re-download models via PowerShell:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
   .\.venv\Scripts\python.exe .\scripts\download_llm.py
   ```

---

## Usage

### Start & Stop the App
- **Start:** Double-click **`start.bat`** to review your settings and launch in the system tray. For console logs use `powershell -ExecutionPolicy Bypass -File .\run.ps1`.
- **Stop:** Double-click **`end.bat`** (cleanly stops both the tray app and `llama-server.exe`).

### How It Works
- **Highlight & Click (or Instant Explain):** Select any word, phrase, or sentence in any app → click the floating **Explain** button that appears near your cursor (or turn on **Instant Explain Mode** in the tray to skip the button and open explanations directly).
- **Keyboard Shortcut:** Select text and press **`Ctrl+Shift+Space`**.
- **Simplify:** Click **"Explain like I'm 10"** on the popup card for a simpler breakdown.
- **Dismiss the Popup:** Press any key, click outside the popup, or use its **×** button.
- **System Tray:** Right-click the tray icon to choose your selection behavior:
  - **Show "Explain" Button on Select** (default floating button)
  - **Instant Explain Mode (Skips "Explain" Button)** (zero-click popup on selection)
  - **Only hotkey explains** (use `Ctrl+Shift+Space` to open the popup)
  - Clear cached definitions (the menu shows the size of `data/cache.db`; an empty SQLite database still uses some space)
  - Unload VRAM manually
  - Toggle Eco-GPU vs. CPU mode
  - Toggle **Start on Windows Boot** (keeps model unloaded until first lookup)
  - Open `data/config.json` or exit cleanly

---

## Memory Usage

On a Windows PC with an RTX 4070 SUPER and a 2,048-token context, the tray app used about **73 MiB of RAM at idle** and **80 MiB with the explainer open**. Unticking Eco-GPU had little effect on the tray app itself. Simulating a PC without an NVIDIA GPU or driver lowered its idle RAM to about **48 MiB**.

During a short explanation, the separate model server used roughly **1.81 GiB RAM and 1.47 GiB VRAM** for 2B, or **3.24 GiB RAM and 2.93 GiB VRAM** for 4B in Eco-GPU mode. In CPU-only mode it used **2.05 GiB RAM** for 2B or **4.34 GiB RAM** for 4B, with **zero dedicated VRAM** for either model.

## Configuration

On first run, a local `data/config.json` file is created (based on `config.example.json`). You can customize:
- `model_path`: Local GGUF model selected during setup (default: `models/Qwen3.5-2B-Q4_K_M.gguf`)
- `hotkey`: Global trigger shortcut (default: `"Ctrl+Shift+Space"`)
- `idle_unload_seconds`: Seconds of inactivity before freeing GPU VRAM (default: `180`)
- `gpu_layers`: Number of model layers offloaded to GPU (`99` for full GPU, `0` for CPU mode)
- `auto_float_button`: Enable or disable automatic mouse-selection triggers
- `instant_explain_mode`: Skip the floating **Explain** button and open the explanation card directly upon selecting text (default: `false`)
- `tray_notifications`: Show Windows tray toast notifications for startup GPU/CPU mode and idle VRAM unload (default: `true`)
- `excluded_processes`: Apps (such as terminals and password managers) where the floating button is disabled

---

## Project Structure

```text
Quick Meaning Finder/
├── .gitignore
├── README.md
├── requirements.txt
├── config.example.json    # Default configuration template
├── start.bat              # One-click setup & background launcher
├── end.bat                # Cleanly stops the tray app and llama-server.exe
├── run.ps1                # Launches the app in console mode (for debugging)
├── scripts/
│   ├── setup.ps1          # Creates local .venv & installs deps inside this folder
│   ├── download_llm.py    # Auto-detects GPU/CPU & downloads llama-server + .gguf model
│   ├── onboarding.py      # Interactive first-run setup walkthrough
│   ├── launch_app.py      # Background launcher (used by start.bat & Windows Auto-Start)
│   └── stop_app.py        # Graceful stop helper (used by end.bat)
├── src/                   # Application source code
├── .venv/                 # [ignored] Local Python 3.11 environment
├── .cache/                # [ignored] Local pip & temp caches
├── runtime/llama/         # [ignored] Bundled llama-server.exe + CUDA DLLs
├── models/                # [ignored] Local .gguf model files
└── data/                  # [ignored] User config, SQLite cache & logs
```
