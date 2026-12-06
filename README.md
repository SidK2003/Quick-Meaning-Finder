# Quick Meaning Finder

Quick Meaning Finder is a Windows tray app that explains selected text in plain English in a popup. It uses a local `llama-server` and saves explanations in `data/cache.db` for repeat lookups.

![Quick Meaning Finder demo](assets/workingdemo.gif)

Find meaning of a word, a phrase or a sentence in one click without breaking your flow or changing your screen.

After setup, the app explains selected text offline using a local language model. By default, it shuts down the model server after 180 seconds without a request, freeing your RAM/VRAM. The server starts again when you request another explanation. Even if you allow the app to run at startup, it uses about 50 MiB of RAM while idle with the model unloaded, based on one test. 

## Setup

Requires 64-bit Windows 10 or 11 and Python 3.10 or newer with Tkinter. Setup needs internet access to download dependencies, the server, and the model (everything get's stored in the project folder only). The app uses a compatible NVIDIA GPU when CUDA is available and runs on the CPU otherwise.

```powershell
git clone https://github.com/SidK2003/Quick-Meaning-Finder.git
cd Quick-Meaning-Finder
.\start.bat
```

`start.bat` opens setup and launches the app in the system tray. Choose Qwen3.5 2B (about 1.28 GB) or 4B (about 2.74 GB). Run `start.bat` again to change these settings. Press Enter to keep your current choices.

## Usage

- Select text and click **Explain** or press `Ctrl+Shift+Space`.
- Right-click the tray icon to choose the floating button, Instant Explain Mode (opens the popup when you select text), or hotkey-only mode.
- The tray menu shows the configured model's filename under **Configured model**, even when the model is unloaded.
- To quit, choose **Exit** from the tray menu or run `end.bat`.

Both the mouse trigger and the shortcut skip apps in `excluded_processes` and exclusive fullscreen Direct3D games.

## Settings

Open `data/config.json` from the tray menu to change the hotkey, excluded apps, or idle timeout. The model unloads after 180 seconds of inactivity by default in both CPU and GPU modes. The tray menu also lets you clear the cache, unload the model, switch between CPU and GPU when available, and enable launch at sign-in.

For console output, run `powershell -ExecutionPolicy Bypass -File .\run.ps1` after setup.
