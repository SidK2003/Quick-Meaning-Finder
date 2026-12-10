"""Graphical setup for the standalone Windows executable."""

import ctypes
from ctypes import wintypes
from dataclasses import replace
from pathlib import Path
from queue import Empty, SimpleQueue
import subprocess
import sys
from threading import Event, Thread
from time import monotonic
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import traceback
import webbrowser

from scripts.download_llm import EXPERIMENTAL_MODEL, MODEL_PRESETS, SETUP_MODEL_PRESETS, download_llama_server, download_model

from . import __version__
from .autostart import set_autostart
from .config import APP_ROOT, DEFAULT_INSTALL_FOLDER, MODELS_DIR, REGISTERED_INSTALL_FOLDER, AppConfig, save_user_config
from .install_location import (
    EXECUTABLE_NAME, UNINSTALLER_NAME, create_desktop_shortcut, install_executable, remember_install_folder,
)
from .ui_style import BG_CARD, style_dark_setup
from .windows_theme import darken_window_frame, high_contrast_enabled


VISUAL_CPP_DOWNLOADS = "https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist"
RECOMMENDED_MODEL = "qwen3.5-4b"
SETUP_TITLE = "Quick Meaning Finder Setup"
GA_ROOT = 2
FLASHW_TRAY = 0x02
FLASHW_TIMERNOFG = 0x0C


class _FlashWindowInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("hwnd", wintypes.HWND),
        ("dwFlags", wintypes.DWORD),
        ("uCount", wintypes.UINT),
        ("dwTimeout", wintypes.DWORD),
    ]


_user32 = ctypes.WinDLL("user32")
_user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
_user32.GetAncestor.restype = wintypes.HWND
_user32.GetForegroundWindow.argtypes = []
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.SetForegroundWindow.argtypes = [wintypes.HWND]
_user32.SetForegroundWindow.restype = wintypes.BOOL
_user32.FlashWindowEx.argtypes = [ctypes.POINTER(_FlashWindowInfo)]
_user32.FlashWindowEx.restype = wintypes.BOOL


def _present_setup_result(window: tk.Tk) -> None:
    """Restore setup and request attention until the user sees its result."""
    if window.state() in ("iconic", "withdrawn"):
        window.deiconify()
    window.update_idletasks()
    widget_hwnd = window.winfo_id()
    hwnd = _user32.GetAncestor(widget_hwnd, GA_ROOT) or widget_hwnd
    if _user32.GetForegroundWindow() == hwnd or _user32.SetForegroundWindow(hwnd):
        return

    flash = _FlashWindowInfo(ctypes.sizeof(_FlashWindowInfo), hwnd, FLASHW_TRAY | FLASHW_TIMERNOFG, 0, 0)
    _user32.FlashWindowEx(ctypes.byref(flash))


class EngineDependencyError(RuntimeError):
    """Windows could not load a required DLL for the local engine."""


def check_engine(server_exe: Path) -> None:
    result = subprocess.run(
        [str(server_exe), "--version"],
        cwd=server_exe.parent,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if (result.returncode & 0xFFFFFFFF) in (0xC0000135, 0xC0000139):
        raise EngineDependencyError(
            "Windows couldn’t load a library needed by the local engine. Install or update "
            "Microsoft Visual C++ Redistributable (x64), then try again."
        )
    if result.returncode:
        print(result.stderr or result.stdout)
        raise RuntimeError(f"The local engine could not start (code {result.returncode}).")


def run_first_setup(config: AppConfig, *, choose_folder: bool = False) -> Path | None:
    """Set up the app and return its folder when setup succeeds."""
    window = tk.Tk()
    window.title(SETUP_TITLE)
    window.resizable(False, False)
    style = ttk.Style(window)
    if not high_contrast_enabled():
        window.configure(background=BG_CARD)
        style_dark_setup(style)

        def style_title_bar(event: tk.Event) -> None:
            if event.widget is window:
                hwnd = _user32.GetAncestor(window.winfo_id(), GA_ROOT)
                if hwnd:
                    darken_window_frame(hwnd)

        window.bind("<Map>", style_title_bar)
    style.configure(".", font=("Segoe UI", 10))
    style.configure("SetupTitle.TLabel", font=("Segoe UI", 18, "bold"))
    text_wrap = window.winfo_pixels("5i")

    content = ttk.Frame(window, padding=(24, 16))
    content.grid(sticky="nsew")
    content.columnconfigure(0, weight=1)
    ttk.Label(content, text=f"Quick Meaning Finder {__version__}", style="SetupTitle.TLabel").grid(sticky="w")
    recovering_installation = choose_folder and REGISTERED_INSTALL_FOLDER is not None
    instructions = "Once installed, look for the blue magnifying glass icon in your system tray."
    if recovering_installation:
        instructions = "Setup couldn’t find the previous installation’s settings. Review the installation folder and options below."
    ttk.Label(
        content,
        text=instructions,
        wraplength=text_wrap,
        style="SetupHint.TLabel",
    ).grid(sticky="w", pady=(4, 16))

    controls = []
    suggested_folder = DEFAULT_INSTALL_FOLDER if recovering_installation and not APP_ROOT.is_dir() else APP_ROOT
    install_folder = tk.StringVar(window, str(suggested_folder))
    if choose_folder:
        storage = ttk.LabelFrame(content, text="Installation location", padding=(12, 8))
        storage.grid(sticky="ew", pady=(0, 12))
        storage.columnconfigure(0, weight=1)
        ttk.Label(
            storage,
            text="Choose where to install Quick Meaning Finder. A QMF folder will be created automatically.",
            wraplength=text_wrap,
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        location = ttk.Entry(storage, textvariable=install_folder, state="readonly", width=44)
        location.grid(row=1, column=0, sticky="ew", padx=(0, 8))

        def browse() -> None:
            folder = filedialog.askdirectory(
                parent=window, title="Choose where to create the QMF folder",
                initialdir=Path(install_folder.get()).parent, mustexist=False,
            )
            if folder:
                install_folder.set(str(Path(folder) / "QMF"))

        browse_button = ttk.Button(storage, text="Browse…", command=browse)
        browse_button.grid(row=1, column=1)
        controls.append(browse_button)

    models = ttk.LabelFrame(content, text="Choose your AI model", padding=(12, 8))
    models.grid(sticky="ew")
    model_options = {
        RECOMMENDED_MODEL: (
            "Qwen3.5 4B · Recommended · 2.74 GB",
            "A balance between explanation quality and speed. Generally recommended.",
        ),
        "qwen3.5-2b": (
            "Qwen3.5 2B · Lightweight · 1.28 GB",
            "Uses less memory. Suitable for lower-end computers.",
        ),
        EXPERIMENTAL_MODEL: (
            "Qwen3.5 9B · Experimental · 7.46 GB",
            "Requires more memory and may be slow on computers without a dedicated GPU.",
        ),
    }
    selected_model = next(
        (key for key in SETUP_MODEL_PRESETS if config.model_path == MODELS_DIR / MODEL_PRESETS[key]["filename"]),
        None,
    )
    if not choose_folder and selected_model is None and config.has_model():
        selected_model = "configured"
        model_options[selected_model] = (
            f"Configured model · {config.model_path.name}",
            "Uses the model file from your current settings.",
        )
    model = tk.StringVar(window, RECOMMENDED_MODEL if choose_folder else selected_model or RECOMMENDED_MODEL)
    model_description = tk.StringVar(window, model_options[model.get()][1])

    def update_model_description() -> None:
        model_description.set(model_options[model.get()][1])

    description_label = ttk.Label(models, wraplength=text_wrap, style="SetupHint.TLabel")
    description_width = description_height = 0
    for key, (label, description) in model_options.items():
        choice = ttk.Radiobutton(models, text=label, value=key, variable=model, command=update_model_description)
        choice.grid(sticky="w", pady=2)
        controls.append(choice)
        description_label.configure(text=description)
        description_width = max(description_width, description_label.winfo_reqwidth())
        description_height = max(description_height, description_label.winfo_reqheight())
    # Reserve space for every description so the rest of the form stays in place.
    description_row = models.grid_size()[1]
    models.columnconfigure(0, minsize=description_width)
    models.rowconfigure(description_row, minsize=description_height + 2)
    description_label.configure(textvariable=model_description)
    description_label.grid(row=description_row, column=0, sticky="nw", pady=(2, 0))
    ttk.Label(
        models,
        text="Internet is required for setup only. All explanations work offline afterward.",
        wraplength=text_wrap,
        style="SetupHint.TLabel",
    ).grid(sticky="w", pady=(5, 0))

    modes = ttk.LabelFrame(content, text="How would you like to get explanations?", padding=(12, 8))
    modes.grid(sticky="ew", pady=(10, 12))
    mode = tk.StringVar(window, "hotkey")
    if config.auto_float_button:
        mode.set("instant" if config.instant_explain_mode else "button")
    hotkey = " + ".join(key.strip() for key in config.hotkey.split("+"))
    for value, label in (
        ("button", "Floating button · Select text and click the floating button"),
        ("instant", "Instant explain · Automatically explain text when selected"),
        ("hotkey", f"Keyboard shortcut · Select text and press {hotkey}"),
    ):
        choice = ttk.Radiobutton(modes, text=label, value=value, variable=mode)
        choice.grid(sticky="w", pady=2)
        controls.append(choice)
    ttk.Label(
        modes,
        text="The keyboard shortcut works in all modes. You can switch modes anytime from the system tray.",
        wraplength=text_wrap,
        style="SetupHint.TLabel",
    ).grid(sticky="w", pady=(5, 0))

    start_on_sign_in = tk.BooleanVar(window, True)
    desktop_shortcut = tk.BooleanVar(window, False)
    if choose_folder:
        launch_options = ttk.Frame(content)
        launch_options.grid(sticky="ew", pady=(0, 8))
        startup = ttk.Checkbutton(
            launch_options, text="Start automatically when I boot Windows", variable=start_on_sign_in,
        )
        startup.grid(sticky="w")
        ttk.Label(
            launch_options, text="You can change this anytime from the system tray.",
            wraplength=text_wrap, style="SetupHint.TLabel",
        ).grid(sticky="w", padx=(22, 0), pady=(0, 3))
        desktop = ttk.Checkbutton(launch_options, text="Create a desktop shortcut", variable=desktop_shortcut)
        desktop.grid(sticky="w")
        controls.extend((startup, desktop))

    status = tk.StringVar(window)
    ttk.Label(content, textvariable=status, wraplength=text_wrap).grid(sticky="w")
    progress_row = content.grid_size()[1]
    progress = ttk.Progressbar(content, maximum=100)
    buttons = ttk.Frame(content)
    buttons.grid(row=progress_row + 1, column=0, sticky="e", pady=(10, 0))

    events = SimpleQueue()
    cancelled = Event()
    worker = None
    completed_root = None

    def prepare(root: Path, preset: str, selection_mode: str) -> None:
        last_message = None

        def report(file_name: str, downloaded: int = 0, total: int = 0) -> None:
            nonlocal last_message
            if cancelled.is_set():
                raise InterruptedError("Setup cancelled.")
            now = monotonic()
            if downloaded and downloaded != total and last_message is not None and now - last_message < 0.1:
                return
            last_message = now
            events.put(("progress", (file_name, downloaded, total)))

        try:
            models_dir = root / "models"
            candidate = replace(
                config,
                server_exe=root / "runtime" / "llama" / "llama-server.exe" if choose_folder else config.server_exe,
                model_path=config.model_path if preset == "configured" else models_dir / MODEL_PRESETS[preset]["filename"],
                auto_float_button=selection_mode != "hotkey",
                instant_explain_mode=selection_mode == "instant",
            )
            if choose_folder:
                report("Preparing the installation folder")
                root.mkdir(parents=True, exist_ok=True)
                if (root / "data" / "config.json").exists():
                    raise FileExistsError("This folder already contains a settings file. Choose another folder.")
            if not candidate.server_exe.is_file():
                report("Preparing software for offline explanations")
                candidate.server_exe = download_llama_server(
                    progress=lambda _name, done, total: report("Downloading software for offline explanations", done, total),
                    runtime_dir=root / "runtime" / "llama",
                )
            report("Checking software for offline explanations")
            check_engine(candidate.server_exe)
            if not candidate.has_model():
                if preset == "configured":
                    raise FileNotFoundError(f"The configured model is missing from {candidate.model_path}.")
                report("Preparing the model download")
                download_model(
                    preset,
                    force=True,
                    progress=lambda _name, done, total: report("Downloading your model", done, total),
                    models_dir=models_dir,
                )
            if choose_folder:
                report("Installing Quick Meaning Finder")
                source = Path(sys.executable)
                install_executable(source, root / EXECUTABLE_NAME)
                install_executable(source, root / UNINSTALLER_NAME)
            events.put(("ready", (root, candidate)))
        except Exception as error:
            if not cancelled.is_set():
                traceback.print_exc()
            events.put(("failed", error))

    def show_error(error: Exception) -> None:
        nonlocal worker
        worker = None
        progress.stop()
        progress.grid_remove()
        status.set(f"Setup couldn’t finish. {error}")
        if isinstance(error, EngineDependencyError):
            runtime_link.grid(row=progress_row + 2, column=0, sticky="e")
        for control in controls:
            control.state(["!disabled"])
        start_button.configure(text="Try again", state="normal")
        start_button.focus_set()
        window.title(f"{SETUP_TITLE} failed")
        _present_setup_result(window)

    def show_completion(model_name: str) -> None:
        for child in content.winfo_children():
            child.destroy()
        heading = "Installation complete" if choose_folder else "Setup complete"
        ttk.Label(content, text=heading, style="SetupTitle.TLabel").grid(sticky="w")
        ttk.Label(content, text=f"Selected model · {model_name}", wraplength=text_wrap).grid(sticky="w", pady=(10, 6))
        ttk.Label(
            content,
            text="After launch, look for the blue magnifying glass icon in your system tray.",
            wraplength=text_wrap,
        ).grid(sticky="w")
        launch_button = ttk.Button(
            content, text="Launch Quick Meaning Finder", command=window.destroy, style="SetupPrimary.TButton",
        )
        launch_button.grid(sticky="e", pady=(16, 0))
        launch_button.focus_set()
        window.protocol("WM_DELETE_WINDOW", window.destroy)
        _present_setup_result(window)

    def poll() -> None:
        nonlocal completed_root
        while True:
            try:
                event, payload = events.get_nowait()
            except Empty:
                window.after(75, poll)
                return

            if not cancelled.is_set() and event == "progress":
                label, done, total = payload
                if total:
                    progress.stop()
                    progress.configure(mode="determinate", value=100 * done / total)
                    status.set(f"{label} · {done / 1e6:,.0f} of {total / 1e6:,.0f} MB")
                else:
                    if str(progress["mode"]) != "indeterminate":
                        progress.configure(mode="indeterminate")
                        progress.start(16)
                    status.set(f"{label} · {done / 1e6:,.0f} MB" if done else f"{label}…")
                continue
            if event == "progress":
                continue
            progress.stop()
            if cancelled.is_set():
                window.destroy()
                return
            if event == "failed":
                show_error(payload)
                return
            root, candidate = payload
            try:
                saved_config = save_user_config(candidate, root=root)
                if choose_folder:
                    try:
                        remember_install_folder(root)
                    except OSError:
                        saved_config.unlink(missing_ok=True)
                        raise
            except (OSError, ValueError) as error:
                show_error(error)
                return
            failures = []
            if choose_folder:
                executable = root / EXECUTABLE_NAME
                try:
                    set_autostart(start_on_sign_in.get(), executable=executable)
                except OSError:
                    traceback.print_exc()
                    failures.append("Couldn’t change Windows startup. You can change it from the tray icon.")
                if desktop_shortcut.get():
                    try:
                        create_desktop_shortcut(executable)
                    except (OSError, ImportError):
                        traceback.print_exc()
                        failures.append("Couldn’t create the desktop shortcut. You can launch the app from its installation folder.")
            completed_root = root
            selected = MODEL_PRESETS.get(model.get())
            show_completion(selected["name"] if selected else candidate.model_path.name)
            if failures:
                messagebox.showwarning("Quick Meaning Finder installed", "\n\n".join(failures), parent=window)
            return

    def start() -> None:
        nonlocal worker
        root = Path(install_folder.get())
        window.title(SETUP_TITLE)
        for control in controls:
            control.state(["disabled"])
        start_button.state(["disabled"])
        runtime_link.grid_remove()
        status.set("Checking for existing downloads…")
        progress.grid(row=progress_row, column=0, sticky="ew", pady=(8, 0))
        progress.configure(mode="indeterminate")
        progress.start(16)
        worker = Thread(target=prepare, args=(root, model.get(), mode.get()), name="FirstRunDownload")
        worker.start()
        window.after(75, poll)

    def close() -> None:
        if worker is None:
            window.destroy()
            return
        cancelled.set()
        cancel_button.state(["disabled"])
        status.set("Cancelling setup…")

    start_button = ttk.Button(buttons, text="Install & launch", command=start, style="SetupPrimary.TButton")
    start_button.pack(side="right", padx=(8, 0))
    cancel_button = ttk.Button(buttons, text="Cancel", command=close)
    cancel_button.pack(side="right")
    runtime_link = ttk.Button(
        content, text="Open Microsoft’s runtime downloads", command=lambda: webbrowser.open(VISUAL_CPP_DOWNLOADS)
    )
    window.protocol("WM_DELETE_WINDOW", close)
    window.mainloop()
    return completed_root
