"""Graphical setup for the standalone Windows executable."""

import ctypes
import json
from ctypes import wintypes
from dataclasses import replace
from pathlib import Path
from queue import Empty, SimpleQueue
import sys
from threading import Event, Thread
from time import monotonic
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import traceback
from typing import Callable
from urllib.error import URLError
import webbrowser

from scripts.download_llm import MODEL_PRESETS, QWEN_9B

from .branding import APP_NAME
from . import __version__
from .ai_setup import EngineDependencyError, prepare_ai
from .app_icon import set_window_icon
from .autostart import set_autostart
from .config import (
    APP_ROOT, DEFAULT_INSTALL_FOLDER, MODELS_DIR, REGISTERED_INSTALL_FOLDER,
    AppConfig, is_gguf, save_user_config, update_user_config,
)
from .gpu_check import GPU, detect_gpus, preferred_gpu
from .install_location import (
    RETAINED_CONFIG, UNINSTALLER_NAME, create_desktop_shortcut, has_retained_data,
    install_executable, installed_executable,
    remember_install_folder, setup_destination,
)
from .ui_style import BG_CARD, BODY_FONT, SEMIBOLD, style_dark_setup
from .windows_theme import darken_window_frame, high_contrast_enabled


VISUAL_CPP_DOWNLOADS = "https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist"
RECOMMENDED_MODEL = "qwen3.5-4b"
SETUP_TITLE = f"{APP_NAME} Setup"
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


def retained_preferences(root: Path) -> dict:
    """Validate a retained profile before installing binaries or replacing settings."""
    from .updates import version

    path = root / RETAINED_CONFIG
    if path.resolve() != path or (root / "data" / "config.json").exists():
        raise OSError("Check the installation folder. Its settings are redirected or already active.")
    settings = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(settings, dict) or not isinstance(settings.get("installed_version"), str):
        raise ValueError("Cannot restore these settings. The saved file has been left in place.")
    if version(settings["installed_version"]) > version(__version__):
        raise ValueError("These settings need a newer installer.")
    return settings


def restore_preferences(root: Path) -> None:
    settings = retained_preferences(root)
    retained = root / RETAINED_CONFIG
    active = root / "data" / "config.json"
    if settings["installed_version"] != __version__:
        update_user_config({"installed_version": __version__}, config_file=retained)
    retained.rename(active)
    try:
        remember_install_folder(root)
    except OSError:
        active.rename(retained)
        raise


def run_first_setup(
    config: AppConfig, *, choose_folder: bool = False, parent: tk.Tk | None = None,
    apply_ai: Callable[[AppConfig], None] | None = None, enable_gpu: GPU | None = None,
    add_model: bool = False, locate: Path | None = None, devices: list[GPU] | None = None,
) -> Path | None:
    """Run the installer or open just its AI page from the running application."""
    window = tk.Tk() if parent is None else tk.Toplevel(parent)
    window.withdraw()  # Keep the unfinished window hidden during device discovery and layout.
    set_window_icon(window)
    title = SETUP_TITLE if choose_folder else "Set up AI"
    window.title(title)
    window.resizable(False, False)
    style = ttk.Style(window)
    if not high_contrast_enabled():
        window.configure(background=BG_CARD)
        if "Setup.Checkbutton.indicator" not in style.element_names():
            style_dark_setup(style)
            # Retain the checkbox images for subsequent setup windows.
            if parent is not None:
                parent.setup_style = style

        def style_title_bar(event: tk.Event) -> None:
            if event.widget is window:
                hwnd = _user32.GetAncestor(window.winfo_id(), GA_ROOT)
                if hwnd:
                    darken_window_frame(hwnd)

        window.bind("<Map>", style_title_bar)
    style.configure(".", font=BODY_FONT)
    style.configure("SetupTitle.TLabel", font=(SEMIBOLD, 19))
    text_wrap = window.winfo_pixels("5i")

    content = ttk.Frame(window, padding=(24, 16))
    content.grid(sticky="nsew")
    content.columnconfigure(0, weight=1)
    ttk.Label(content, text=f"{APP_NAME} {__version__}", style="SetupTitle.TLabel").grid(sticky="w")
    recovering_installation = choose_folder and REGISTERED_INSTALL_FOLDER is not None
    installation = ttk.Frame(content)
    installation.grid(sticky="ew")
    instructions = "Choose your preferences. AI setup is optional on the next screen."
    if recovering_installation:
        instructions = "Setup couldn’t find the previous installation’s settings. Review the installation folder and options below."
    setup_hint = ttk.Label(
        installation,
        text=instructions,
        wraplength=text_wrap,
        style="SetupHint.TLabel",
    )
    setup_hint.grid(sticky="w", pady=(4, 16))

    controls = []
    suggested_folder = DEFAULT_INSTALL_FOLDER if recovering_installation and not APP_ROOT.is_dir() else APP_ROOT
    legacy_root = DEFAULT_INSTALL_FOLDER.parent / "QuickMeaningFinder"
    if (choose_folder and not recovering_installation and not DEFAULT_INSTALL_FOLDER.exists()
            and has_retained_data(legacy_root)
            and not (legacy_root / "data" / "config.json").exists()):
        suggested_folder = legacy_root
    install_folder = tk.StringVar(window, str(suggested_folder))
    if choose_folder:
        storage = ttk.LabelFrame(installation, text="Installation location", padding=(12, 8))
        storage.grid(sticky="ew", pady=(0, 12))
        storage.columnconfigure(0, weight=1)
        ttk.Label(
            storage,
            text=f"Choose a parent for the {APP_NAME} folder, or select a previous folder to reuse settings and Saved Terms.",
            wraplength=text_wrap,
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        folder_entry = ttk.Entry(storage, textvariable=install_folder, state="readonly", width=44)
        folder_entry.grid(row=1, column=0, sticky="ew", padx=(0, 8))

        def browse() -> None:
            folder = filedialog.askdirectory(
                parent=window, title="Choose an installation location",
                initialdir=Path(install_folder.get()).parent, mustexist=False,
            )
            if folder:
                install_folder.set(str(setup_destination(Path(folder))))

        browse_button = ttk.Button(storage, text="Browse…", command=browse)
        browse_button.grid(row=1, column=1)
        controls.append(browse_button)

    modes = ttk.LabelFrame(installation, text=f"How would you like to use {APP_NAME}?", padding=(12, 8))
    modes.grid(sticky="ew", pady=(10, 12))
    mode = tk.StringVar(window, "hotkey")
    if config.auto_float_button:
        mode.set("instant" if config.instant_explain_mode else "button")
    hotkey = " + ".join(key.strip() for key in config.hotkey.split("+"))
    for value, label in (
        ("button", "Floating buttons · Explain or Ask (Ask requires local AI)"),
        ("instant", "Instant explain · Automatically explain text when selected"),
        ("hotkey", f"Keyboard only · Select text and press {hotkey} to explain"),
    ):
        choice = ttk.Radiobutton(modes, text=label, value=value, variable=mode)
        choice.grid(sticky="w", pady=2)
        controls.append(choice)
    shortcut_hint = f"With local AI, press {config.ask_hotkey} to ask about selected text."
    if config.selection_toggle_hotkey:
        shortcut_hint += f" Press {config.selection_toggle_hotkey} to switch between selection buttons and keyboard only."
    ttk.Label(
        modes,
        text=shortcut_hint,
        wraplength=text_wrap,
        style="SetupHint.TLabel",
    ).grid(sticky="w", pady=(5, 0))

    if choose_folder:
        def show_restore_options(*_args) -> None:
            if (Path(install_folder.get()) / RETAINED_CONFIG).is_file():
                modes.grid_remove()
                setup_hint.configure(text="Your previous settings and model choices will be restored. Review the launch options below.")
            else:
                modes.grid()
                setup_hint.configure(text=instructions)

        install_folder.trace_add("write", show_restore_options)
        show_restore_options()

    start_on_sign_in = tk.BooleanVar(window, True)
    desktop_shortcut = tk.BooleanVar(window, False)
    if choose_folder:
        launch_options = ttk.Frame(installation)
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

    ai_page = ttk.Frame(content)
    ai_page.grid(row=1, column=0, sticky="ew")
    ai_page.columnconfigure(0, weight=1)
    models = ttk.LabelFrame(ai_page, text="Set up AI", padding=(12, 8))
    models.grid(sticky="ew", pady=(10, 8))
    models.columnconfigure(0, weight=1)
    preset_labels = {
        RECOMMENDED_MODEL: "Qwen3.5 4B · Recommended · 2.74 GB",
        "qwen3.5-2b": "Qwen3.5 2B · Lightweight · 1.28 GB",
        QWEN_9B: "Qwen3.5 9B · Requires more resources · 7.46 GB",
    }
    paths = {key: MODELS_DIR / MODEL_PRESETS[key]["filename"] for key in preset_labels}
    installed = {key for key, path in paths.items() if add_model and is_gguf(path)}
    all_installed = len(installed) == len(paths)
    if add_model:
        selected = next((key for key in paths if key not in installed), None)
    elif choose_folder:
        selected = RECOMMENDED_MODEL
    else:
        selected = next((key for key, path in paths.items() if path == config.model_path), None)
        if locate is None and config.ai_enabled and not config.has_model():
            locate = config.model_path

    use_local = locate is not None or enable_gpu is not None or selected is None
    method = tk.StringVar(window, "local" if use_local else "download")
    model = tk.StringVar(window, "" if all_installed else selected or RECOMMENDED_MODEL)
    current_file = locate or config.model_path
    local_file = tk.StringVar(window, str(current_file) if use_local and not add_model else "")

    status = tk.StringVar(window)
    missing_message = tk.StringVar(window)

    picked_file = False

    def browse_model() -> None:
        nonlocal picked_file
        path = filedialog.askopenfilename(
            parent=window, title="Choose a local AI model", filetypes=[("GGUF models", "*.gguf")],
        )
        if path:
            if add_model and Path(path).resolve().parent == MODELS_DIR.resolve() and is_gguf(Path(path)):
                local_file.set("")
                status.set(f"This model is already in {APP_NAME}. Select it from Change AI Model.")
                return
            status.set("")
            missing_message.set("")
            picked_file = True
            local_file.set(path)
            location.xview_moveto(1)

    def update_method() -> None:
        status.set("")
        for name, frame in panels.items():
            if method.get() == name or (name == "download" and all_installed):
                frame.grid()
            else:
                frame.grid_remove()
        if method.get() == "skip":
            acceleration.grid_remove()
        else:
            acceleration.grid()

    panels = {}
    choices = [("download", "Download a recommended model"), ("local", "Use an existing GGUF model")]
    if choose_folder:
        choices.append(("skip", "Continue without AI"))
    for index, (key, label) in enumerate(choices):
        button = ttk.Radiobutton(models, text=label, value=key, variable=method, command=update_method)
        button.grid(row=index * 2, column=0, sticky="w", pady=4)
        if key == "download" and all_installed:
            button.state(["disabled"])
        else:
            controls.append(button)
        panels[key] = ttk.Frame(models)
        panels[key].grid(row=index * 2 + 1, column=0, sticky="ew", padx=(22, 0), pady=(0, 6))

    for key, label in preset_labels.items():
        choice = ttk.Radiobutton(panels["download"], text=label, value=key, variable=model)
        choice.grid(sticky="w", pady=2)
        if key in installed:
            choice.state(["disabled"])
        else:
            controls.append(choice)
    download_hint = f"{APP_NAME} reuses models already downloaded to its models folder."
    if installed:
        download_hint = f"Models already in your {APP_NAME} models folder are grayed out."
    ttk.Label(
        panels["download"], text=download_hint,
        style="SetupHint.TLabel", wraplength=text_wrap,
    ).grid(sticky="w")
    local = panels["local"]
    local.columnconfigure(0, weight=1)
    location = ttk.Entry(local, textvariable=local_file, state="readonly", width=42)
    location.grid(row=0, column=0, sticky="ew", padx=(0, 8))
    browse_file = ttk.Button(local, text="Browse…", command=browse_model)
    browse_file.grid(row=0, column=1)
    controls.append(browse_file)
    ttk.Label(
        local, text=f"Choose a chat or instruction-tuned GGUF. {APP_NAME} reads it in place. Response quality varies by model.",
        style="SetupHint.TLabel", wraplength=text_wrap,
    ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(5, 0))
    if locate is not None:
        missing_message.set("Model missing. Browse to locate it or choose another file.")
        ttk.Label(local, textvariable=missing_message, wraplength=text_wrap).grid(
            row=2, column=0, columnspan=2, sticky="w",
        )
    if choose_folder:
        ttk.Label(
            panels["skip"], text="Use the offline dictionary. Set up AI anytime from the tray menu.",
            style="SetupHint.TLabel", wraplength=text_wrap,
        ).grid(sticky="w")

    acceleration = ttk.Frame(ai_page)
    acceleration.grid(sticky="ew", pady=(0, 8))
    if devices is None:
        devices = detect_gpus()
    preferred = preferred_gpu(config, devices)
    gpu = enable_gpu or preferred or next(iter(devices), None)
    checked = bool(enable_gpu or (preferred and (config.gpu_layers or not config.ai_enabled)))
    use_gpu = tk.BooleanVar(window, checked)
    ttk.Label(
        acceleration, text=f"All model and engine downloads stay in your {APP_NAME} installation folder.",
        style="SetupHint.TLabel", wraplength=text_wrap,
    ).grid(sticky="w", pady=(0, 5))
    if gpu:
        checkbox = ttk.Checkbutton(
            acceleration, text=f"Use GPU acceleration - {gpu.name}", variable=use_gpu,
        )
        checkbox.grid(sticky="w")
        controls.append(checkbox)
        hint = "Uses your graphics card for AI responses. Leave unchecked to use the CPU."
        if gpu.backend == "cuda":
            hint = "GPU support may require a download. " + hint
        ttk.Label(
            acceleration, text=hint,
            style="SetupHint.TLabel", wraplength=text_wrap,
        ).grid(sticky="w")
    update_method()
    if choose_folder:
        ai_page.grid_remove()
    else:
        installation.grid_remove()

    ttk.Label(content, textvariable=status, wraplength=text_wrap).grid(sticky="w")
    progress_row = content.grid_size()[1]
    progress = ttk.Progressbar(content, maximum=100)
    buttons = ttk.Frame(content)
    buttons.grid(row=progress_row + 1, column=0, sticky="e", pady=(10, 0))

    events = SimpleQueue()
    cancelled = Event()
    worker = None
    completed_root = None

    def prepare(root: Path, preset: str, path: Path, gpu_enabled: bool, selection_mode: str) -> None:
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
            candidate = replace(config)
            if choose_folder:
                report("Preparing the installation folder")
                root.mkdir(parents=True, exist_ok=True)
                if (root / "data" / "config.json").exists():
                    raise FileExistsError("This folder already contains a settings file. Choose another folder.")
                target = installed_executable(root)
                if preset == "restore":
                    retained_preferences(root)
                elif (root / RETAINED_CONFIG).exists():
                    raise FileExistsError("Retained settings found. Restart setup to restore them.")
                candidate.server_exe = root / "runtime" / "llama" / "llama-server.exe"
                candidate.model_path = root / "models" / MODEL_PRESETS[RECOMMENDED_MODEL]["filename"]
                candidate.auto_float_button = selection_mode != "hotkey"
                candidate.instant_explain_mode = selection_mode == "instant"
            if preset != "restore":
                candidate = prepare_ai(
                    candidate, root, preset, path, gpu if gpu_enabled else None, report, cancelled,
                    relocate=locate if preset == "local" else None,
                    manually_added=picked_file and preset == "local",
                )
            if choose_folder:
                report(f"Installing {APP_NAME}")
                source = Path(sys.executable)
                install_executable(source, target)
                install_executable(source, root / UNINSTALLER_NAME)
            events.put(("ready", (root, candidate, preset == "restore")))
        except Exception as error:
            if not cancelled.is_set():
                traceback.print_exc()
            events.put(("failed", error))

    def show_error(error: Exception) -> None:
        nonlocal worker
        worker = None
        progress.stop()
        progress.grid_remove()
        if isinstance(error, URLError):
            status.set("Download failed. Check your connection or choose a local GGUF with CPU mode.")
        else:
            status.set(f"Setup couldn’t finish. {error}")
        if use_gpu.get():
            status.set(status.get() + " Clear Use GPU acceleration to try the CPU.")
        if isinstance(error, EngineDependencyError):
            runtime_link.grid(row=progress_row + 2, column=0, sticky="e")
        for control in controls:
            control.state(["!disabled"])
        start_button.configure(text="Try again", state="normal")
        start_button.focus_set()
        window.title(f"{title} failed")
        _present_setup_result(window)

    def show_completion(summary: str) -> None:
        for child in content.winfo_children():
            child.destroy()
        heading = "Installation complete" if choose_folder else "Setup complete"
        ttk.Label(content, text=heading, style="SetupTitle.TLabel").grid(sticky="w")
        ttk.Label(content, text=summary, wraplength=text_wrap).grid(sticky="w", pady=(10, 6))
        ttk.Label(
            content,
            text="After launch, look for the magnifying glass icon in your system tray.",
            wraplength=text_wrap,
        ).grid(sticky="w")
        launch_button = ttk.Button(
            content, text=f"Launch {APP_NAME}", command=window.destroy, style="SetupPrimary.TButton",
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
            root, candidate, restoring = payload
            try:
                if apply_ai is not None:
                    apply_ai(candidate)
                    completed_root = root
                    window.destroy()
                    return
                if restoring:
                    restore_preferences(root)
                else:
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
                executable = installed_executable(root)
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
            if restoring:
                show_completion("Your previous settings and model choices were restored.")
            elif candidate.ai_enabled:
                show_completion(f"Selected model · {candidate.model_path.name}")
            else:
                show_completion("Dictionary only · Set up AI anytime from the tray menu.")
            if failures:
                messagebox.showwarning(f"{APP_NAME} installed", "\n\n".join(failures), parent=window)
            return

    def start() -> None:
        nonlocal worker
        root = Path(install_folder.get())
        restoring = choose_folder and (root / RETAINED_CONFIG).is_file()
        if restoring:
            if not messagebox.askokcancel(
                "Restore previous settings",
                f"Reinstall {APP_NAME} in this folder?\n\n{root}\n\n"
                "Your previous selection mode, settings and model paths will be restored. "
                "The startup and desktop shortcut choices on this screen will apply. "
                "Only continue if you trust the files in this folder.",
                parent=window,
            ):
                return
        elif choose_folder and installation.winfo_manager():
            installation.grid_remove()
            ai_page.grid()
            update_method()
            back_button.pack(side="right", padx=8, before=cancel_button)
            start_button.configure(text="Install")
            return
        preset = model.get() if method.get() == "download" else method.get()
        if restoring:
            preset = "restore"
        if preset == "local" and not local_file.get():
            browse_model()
            if not local_file.get():
                return
        window.title(title)
        for control in controls:
            control.state(["disabled"])
        start_button.state(["disabled"])
        runtime_link.grid_remove()
        status.set("Checking for existing downloads…")
        progress.grid(row=progress_row, column=0, sticky="ew", pady=(8, 0))
        progress.configure(mode="indeterminate")
        progress.start(16)
        worker = Thread(
            target=prepare, args=(root, preset, Path(local_file.get()), use_gpu.get(), mode.get()),
            name="AISetup",
        )
        worker.start()
        window.after(75, poll)

    def close() -> None:
        if worker is None:
            window.destroy()
            return
        cancelled.set()
        cancel_button.state(["disabled"])
        status.set("Cancelling setup…")

    def back() -> None:
        ai_page.grid_remove()
        installation.grid()
        status.set("")
        runtime_link.grid_remove()
        back_button.pack_forget()
        start_button.configure(text="Next")

    back_button = ttk.Button(buttons, text="Back", command=back)
    controls.append(back_button)
    start_button = ttk.Button(
        buttons, text="Next" if choose_folder else "Set up AI", command=start, style="SetupPrimary.TButton",
    )
    start_button.pack(side="right", padx=(8, 0))
    cancel_button = ttk.Button(buttons, text="Cancel", command=close)
    cancel_button.pack(side="right")
    runtime_link = ttk.Button(
        content, text="Open Microsoft’s runtime downloads", command=lambda: webbrowser.open(VISUAL_CPP_DOWNLOADS)
    )
    window.protocol("WM_DELETE_WINDOW", close)
    window.update_idletasks()
    window.deiconify()
    if parent is None:
        window.mainloop()
    else:
        window.bind("<Destroy>", lambda event: cancelled.set() if event.widget is window else None)
        window.lift()
        window.focus_force()
        parent.wait_window(window)
    # Break the recursive callback cycle on the Tk thread before another setup.
    poll = None
    return completed_root
