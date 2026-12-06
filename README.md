# Quick Meaning Finder

Quick Meaning Finder is a Windows tray app that explains selected text in plain English in a popup. It uses a local `llama-server` and saves explanations in `data/cache.db` for repeat lookups.

[**Download for Windows**](https://github.com/SidK2003/Quick-Meaning-Finder/releases)

![Quick Meaning Finder demo](assets/workingdemo.gif)



Find meaning of a word, a phrase or a sentence in one click without breaking your flow or changing your screen.

After setup, the app explains selected text offline using a local language model. By default, it shuts down the model server after 60 seconds without a request, freeing your RAM/VRAM. The server starts again when you request another explanation. Even if you allow the app to run at startup, it uses about 50 MiB of RAM while idle with the model unloaded, based on one test.

## Setup

### Windows executable

1. On the [Releases page](https://github.com/SidK2003/Quick-Meaning-Finder/releases), download `QuickMeaningFinder.exe` under **Assets**.
2. Double-click the file. Keep the suggested installation folder or click **Browse** to choose where setup should create a `QMF` subfolder. Setup keeps the executable, engine, model, settings, and cache in the installation folder.
3. Choose **Qwen3.5 4B** (recommended, about 2.74 GB) or **Qwen3.5 2B** (lower memory use, about 1.28 GB), then select how you want explanations to open.
4. Choose whether the app starts when you sign in to Windows or adds a desktop shortcut. You can turn off **Start on Windows Boot** from the tray menu at any time.
5. When setup confirms the chosen model is ready, click **Close** to start the app. Look for the blue magnifying glass in the Windows system tray and select some text to try it.

The executable supports 64-bit Windows 10 and 11 and includes Python. The suggested installation folder is `%LOCALAPPDATA%\QuickMeaningFinder`. After setup, launch `QuickMeaningFinder.exe` from the installation folder or use the desktop shortcut if you created one. Explanations work offline.

If setup reports a missing Windows library, use the link in the setup window to install Microsoft Visual C++ Redistributable (x64), then retry.

To uninstall, double-click **Uninstall.exe** in the installation folder and confirm. It closes Quick Meaning Finder and removes the saved Windows installation record, downloaded models, settings, cache, startup entry, and desktop shortcut. To update **Uninstall.exe** in an existing installation, exit from the system tray and open the latest downloaded **QuickMeaningFinder.exe** once.

### Run from source

Requires 64-bit Windows 10 or 11 and Python 3.10 or newer with Tkinter. Setup needs internet access to download dependencies, the server, and the model (everything get's stored in the project folder only). The app uses a compatible NVIDIA GPU when CUDA is available and runs on the CPU otherwise.

```powershell
git clone https://github.com/SidK2003/Quick-Meaning-Finder.git
cd Quick-Meaning-Finder
.\start.bat
```

`start.bat` opens setup and launches the app in the system tray. Choose Qwen3.5 2B (about 1.28 GB) or 4B (about 2.74 GB). Run `start.bat` again to change these settings. Press Enter to keep your current choices.

## Usage

- **Explain button** — Select text, then click the floating **Explain** button.
- **Instant Explain Mode** — Select text to open an explanation automatically.
- **Keyboard shortcut** — Select text and press `Ctrl+Shift+Space`. The shortcut works in all three modes.
- Right-click the tray icon to change modes at any time.
- The tray menu shows the configured model's filename under **Configured model**, even when the model is unloaded.
- Choose **Switch Model** from the tray menu to switch between Qwen3.5 2B and 4B. The app downloads the model if needed, keeps the previous download, and switches while staying in the tray.
- To quit, choose **Exit** from the tray menu or run `end.bat`.

Both the mouse trigger and the shortcut skip apps in `excluded_processes` and exclusive fullscreen Direct3D games.

## Settings

Open `data/config.json` from the tray menu to change the hotkey, excluded apps, or idle timeout. The model unloads after 60 seconds of inactivity by default in both CPU and GPU modes. The tray menu also lets you clear the cache, unload the model, switch between CPU and GPU when available, and enable launch at sign-in.

When running from source, use `powershell -ExecutionPolicy Bypass -File .\run.ps1` for console output.

## Build a Windows release

`QuickMeaningFinder.exe` packages the Python interpreter, app code, and dependencies as they were when you built it. Rebuild it after changing code or bundled dependencies if you want the EXE to include those changes. You can test code changes from source between builds. Changing your installed settings or downloading another model takes effect independently of the EXE.

On 64-bit Windows with Python 3.13 and Tkinter, install the build dependencies the first time and run the build script from the repo folder.

```powershell
python -m pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File .\scripts\build_windows.ps1
```

The executable is written to `dist/QuickMeaningFinder.exe`. The **Build Windows executable** GitHub Actions workflow can also build it on demand. Pushing a version tag such as `v1.0.0` creates a draft GitHub Release with the executable attached, ready to review and publish.
