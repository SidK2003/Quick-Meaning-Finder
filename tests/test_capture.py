from contextlib import ExitStack
import ctypes
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch

if sys.platform == "win32":
    from src import capture, clipboard, main


@unittest.skipUnless(sys.platform == "win32", "Windows selection capture")
class CaptureTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.foreground = stack.enter_context(patch.object(capture, "foreground_window", return_value=100))
        stack.enter_context(patch.object(capture, "_window_pid", side_effect={100: 10, 101: 10, 200: 20}.get))
        self.process = stack.enter_context(patch.object(capture, "_process_name", return_value="reader.exe"))
        self.package = stack.enter_context(patch.object(capture, "_package_family", return_value=None))
        self.uia = stack.enter_context(patch.object(capture, "try_uia_selected_text", return_value=None))
        self.focus = stack.enter_context(patch.object(capture, "_focused_control", return_value=None))
        self.native_password = stack.enter_context(patch.object(capture, "_is_native_password_field", return_value=False))
        self.fullscreen = stack.enter_context(patch.object(capture, "is_fullscreen_game_active", return_value=False))
        stack.enter_context(patch.object(capture, "_copy_keys_down", return_value=False))
        stack.enter_context(patch.object(capture, "COPY_WAIT_SECONDS", 0.025))
        self.request = capture.SelectionRequest(100, 10)
        self.backup = clipboard.ClipboardBackup(clipboard.BackupState.COMPLETE, 7, 200)
        self.snapshot = stack.enter_context(patch.object(capture, "backup_clipboard", return_value=self.backup))
        stack.enter_context(patch.object(capture, "sequence_number", return_value=7))
        stack.enter_context(patch.object(capture, "clipboard_owner", return_value=200))
        self.send = stack.enter_context(patch.object(capture, "_send_ctrl_c", return_value=True))
        self.fresh = stack.enter_context(patch.object(capture, "read_copied_text", return_value=("fresh text", 8)))
        self.finish = stack.enter_context(patch.object(capture, "finish_copy"))

    def read(self):
        return capture.capture_selected_text(("terminal.exe",), request=self.request, clipboard_hwnd=300)

    def test_accessible_selection_preserves_original_text_without_using_clipboard(self):
        self.uia.return_value = "two\r\nlines"
        self.assertEqual(self.read(), (capture.CapturedSelection("two lines", "two\r\nlines"), None))
        self.snapshot.assert_not_called()
        self.send.assert_not_called()

    def test_long_manual_selection_keeps_ending_but_instant_explain_skips_it(self):
        prefix = "shared text " * 40
        for ending in ("Monday", "Friday"):
            self.uia.return_value = prefix + "\r\n" + ending
            selection, reason = self.read()
            self.assertIsNone(reason)
            self.assertEqual(selection.lookup_text, prefix + ending)
            self.assertEqual(selection.original_text, self.uia.return_value)
            self.assertFalse(capture.is_meaningful_selection(selection.lookup_text))

    def test_focus_change_during_direct_read_discards_selection(self):
        for text in ("stale selection", None):
            with self.subTest(text=text):
                def switch_window(_hwnd):
                    self.foreground.return_value = 200
                    return text
                self.foreground.return_value = 100
                self.uia.side_effect = switch_window
                self.assertEqual(self.read(), (None, "window_changed"))
        self.snapshot.assert_not_called()
        self.send.assert_not_called()

    def test_ineligible_apps_skip_capture(self):
        for process, fullscreen in (("terminal.exe", False), (None, False), ("reader.exe", True)):
            with self.subTest(process=process, fullscreen=fullscreen):
                self.process.return_value = process
                self.fullscreen.return_value = fullscreen
                self.assertIsNone(self.read()[0])
        self.uia.assert_not_called()
        self.send.assert_not_called()

    def test_password_fields_skip_automatic_copy(self):
        self.native_password.return_value = True
        self.assertEqual(self.read(), (None, "password_field"))
        self.native_password.return_value = False
        self.uia.side_effect = capture.PasswordSelection
        self.assertEqual(self.read(), (None, "password_field"))
        self.snapshot.assert_not_called()
        self.send.assert_not_called()

    def test_focus_moves_to_password_field_during_backup(self):
        for password in ("uia", "native"):
            with self.subTest(password=password), patch.object(self.backup, "release") as release:
                self.uia.side_effect = [None, capture.PasswordSelection if password == "uia" else None]
                self.native_password.side_effect = [False, password == "native"]
                self.assertEqual(self.read(), (None, "password_field"))
                self.uia.assert_called_with(100, password_check_only=True)
                self.send.assert_not_called()
                release.assert_called_once()

    def test_focused_child_can_copy_from_another_process(self):
        with patch.object(capture.user32, "IsChild", side_effect=[True, False]):
            self.assertTrue(capture._copy_owner_check(self.request, 200)(200))
            self.assertFalse(capture._copy_owner_check(self.request, 200)(200))

    def test_packaged_webview_can_copy_but_unrelated_webview_cannot(self):
        self.package.side_effect = {10: "package-a", 20: "package-a"}.get
        self.assertTrue(capture._copy_owner_check(self.request, None)(200))
        self.package.side_effect = {10: "package-a", 20: "package-b"}.get
        self.assertFalse(capture._copy_owner_check(self.request, None)(200))

    def test_ownerless_copy_requires_current_source_and_no_seen_foreign_writer(self):
        matches = capture._copy_owner_check(self.request, None)
        self.assertTrue(matches(None))
        self.foreground.return_value = 101  # Same process, different window.
        self.assertFalse(matches(None))
        self.foreground.return_value = 100
        self.assertFalse(matches(200))
        self.assertFalse(matches(None))
        matches = capture._copy_owner_check(self.request, None)
        self.request.cancelled.set()
        self.assertFalse(matches(None))
        self.assertTrue(matches(101))  # Source-owned cleanup after cancellation.

    def test_reader_copy_without_owner_reaches_lookup_after_cleanup(self):
        self.fresh.side_effect = clipboard.read_copied_text
        text = ctypes.create_unicode_buffer("models\r\n")
        with patch.object(clipboard, "user32") as win, patch.object(clipboard, "kernel32") as kernel:
            win.GetClipboardOwner.return_value = None
            win.GetClipboardSequenceNumber.return_value = 8
            win.GetClipboardData.return_value = 42
            kernel.GlobalSize.return_value = ctypes.sizeof(text)
            kernel.GlobalLock.return_value = ctypes.addressof(text)
            app = self.make_app()
            app._capture_request = self.request
            def check_cleanup(*args):
                self.finish.assert_called_once_with(self.backup, 8, 300)
            app._start_lookup.side_effect = check_cleanup
            app._capture_selection(self.request, 12, 34, automatic=True)
            app._start_lookup.assert_called_once_with("models", 12, 34, "models\r\n")
            app.popup.post_notice.assert_not_called()
            self.send.assert_called_once()

    def test_changed_clipboard_before_send_replaces_snapshot(self):
        stale = clipboard.ClipboardBackup(clipboard.BackupState.COMPLETE, 6, 200)
        self.snapshot.side_effect = [stale, self.backup]
        with patch.object(stale, "release") as release:
            self.assertEqual(self.read()[0].lookup_text, "fresh text")
            release.assert_called_once()
        self.send.assert_called_once()
        self.finish.assert_called_once_with(self.backup, 8, 300)

    def test_failed_send_releases_backup_without_read_or_cleanup(self):
        self.send.return_value = False
        with patch.object(self.backup, "release") as release:
            self.assertEqual(self.read(), (None, "no_selection"))
            release.assert_called_once()
        self.fresh.assert_not_called()
        self.finish.assert_not_called()

    def test_unrelated_update_before_read_is_never_used_or_cleared(self):
        self.fresh.side_effect = clipboard.read_copied_text
        with patch.object(clipboard, "user32") as win:
            win.GetClipboardSequenceNumber.return_value = 8
            win.GetClipboardOwner.return_value = 200  # Another process, original window still active.
            for state in clipboard.BackupState:
                with self.subTest(state=state):
                    self.backup.state = state
                    self.assertEqual(self.read(), (None, "no_selection"))
            win.GetClipboardData.assert_not_called()
            self.finish.assert_not_called()

    def test_fallback_cleans_up_before_returning_in_all_backup_states(self):
        for state in clipboard.BackupState:
            with self.subTest(state=state), patch.object(self.backup, "release") as release:
                self.backup.state = state
                self.send.reset_mock()
                self.finish.reset_mock()
                self.assertEqual(self.read(), (capture.CapturedSelection("fresh text", "fresh text"), None))
                self.send.assert_called_once()
                self.finish.assert_called_once_with(self.backup, 8, 300)
                release.assert_called_once()

    def test_no_verified_copy_does_not_use_or_clear_old_contents(self):
        self.fresh.return_value = None
        with patch.object(self.backup, "release") as release:
            self.assertEqual(self.read(), (None, "no_selection"))
        self.finish.assert_not_called()
        release.assert_called_once()

    def test_cancelled_lookup_still_cleans_up_confirmed_copy(self):
        def cancel_and_read(*_args, **_kwargs):
            self.request.cancelled.set()
            return "fresh text", 8
        self.fresh.side_effect = cancel_and_read
        self.assertEqual(self.read(), (None, "window_changed"))
        self.finish.assert_called_once_with(self.backup, 8, 300)

    def test_shutdown_waits_for_confirmed_copy_before_closing_owner(self):
        app = self.make_app()
        app._shutdown_lock = threading.Lock()
        app._switch_cancel = threading.Event()
        app._cancel_active_stream = Mock()
        app.tray = app.cache = None
        app.mouse_monitor, app.hotkey_listener, app.server = Mock(), Mock(), Mock()
        copying, resume, stopped = threading.Event(), threading.Event(), threading.Event()
        app.popup.stop.side_effect = stopped.set
        def pause_read(*args):
            copying.set()
            resume.wait(2)
            return "confirmed", 8
        self.fresh.side_effect = pause_read
        app._on_selection_candidate(12, 34, 100)
        request = app._capture_request
        app._on_float_button_clicked(request, 12, 34)
        self.assertTrue(copying.wait(1))
        closer = threading.Thread(target=app.shutdown)
        closer.start()
        try:
            self.assertTrue(request.cancelled.wait(1))
            self.assertFalse(stopped.wait(0.05))
        finally:
            resume.set()
            closer.join(2)
        self.assertTrue(stopped.is_set())
        self.finish.assert_called_once_with(self.backup, 8, 300)
        app._start_lookup.assert_not_called()

    def test_explicit_click_accepts_single_letter_but_instant_filters_it(self):
        self.uia.return_value = "I"
        for instant in (False, True):
            app = self.make_app()
            app._instant_explain_enabled = instant
            app._capture_request = self.request
            app._capture_selection(self.request, 12, 34, automatic=True)
            self.assertEqual(app._start_lookup.call_count, 0 if instant else 1)
        self.snapshot.assert_not_called()

    def test_paused_only_allows_hotkey(self):
        app = self.make_app()
        app._auto_float_enabled = False
        self.uia.return_value = "direct"
        with patch.object(main.threading, "Thread") as thread:
            app._on_selection_candidate(12, 34, 100)
            app.popup.post_show_float_button.assert_not_called()
            thread.assert_not_called()
            app._on_hotkey_triggered(100)
            args = thread.call_args.kwargs
        args["target"](*args["args"])
        app._start_lookup.assert_called_once()
        self.snapshot.assert_not_called()

    def test_highlight_shows_button_and_only_first_click_starts_lookup(self):
        app = self.make_app()
        with patch.object(main.threading, "Thread") as thread:
            app._on_selection_candidate(12, 34, 100)
            pending = app._capture_request
            app.popup.post_show_float_button.assert_called_once_with(pending, 12, 34)
            thread.assert_not_called()
            self.uia.assert_not_called()
            self.snapshot.assert_not_called()
            app._on_float_button_clicked(pending, 12, 34)
            app._on_float_button_clicked(pending, 12, 34)
            thread.assert_called_once()
            thread.return_value.start.assert_called_once()
            args = thread.call_args.kwargs
        args["target"](*args["args"])
        app._start_lookup.assert_called_once_with("fresh text", 12, 34, "fresh text")
        self.finish.assert_called_once_with(self.backup, 8, 300)

    def test_ask_hotkey_conflict_does_not_disable_explain(self):
        from src import hotkey
        listener = hotkey.GlobalHotkeyListener("Ctrl+Shift+Space", Mock(), Mock(),
                                               ask_hotkey=("Ctrl+Alt+Space", Mock()))
        with patch.object(hotkey, "user32") as windows:
            windows.RegisterHotKey.side_effect = [True, False]
            windows.GetMessageW.return_value = 0
            listener._run_loop()
            self.assertFalse(listener._ask_registered)
            self.assertIsNone(listener._register_error)
            windows.UnregisterHotKey.assert_called_once_with(None, listener.HOTKEY_ID)

    def test_selection_toggle_pauses_both_mouse_modes_and_resumes_with_buttons(self):
        from src.config import AppConfig, update_user_config

        for instant in (False, True):
            with self.subTest(instant=instant), TemporaryDirectory() as folder:
                app = self.make_app()
                app._model_lock = threading.Lock()
                app.config = AppConfig(instant_explain_mode=instant)
                app.tray = Mock()
                app._instant_explain_enabled = instant
                pending = capture.SelectionRequest(100, 10)
                app._capture_request = pending
                config = Path(folder) / "config.json"
                config.write_text('{"custom":"keep"}')
                key, toggle = app._selection_shortcut()
                self.assertEqual(key, "Ctrl+Space")
                with patch.object(main, "USER_CONFIG_FILE", config), patch.object(
                    main, "update_user_config", side_effect=lambda changes: update_user_config(changes, config_file=config)
                ):
                    for enabled in (False, True):
                        toggle()
                        self.assertEqual(app._auto_float_enabled, enabled)
                        self.assertFalse(app._instant_explain_enabled)
                        saved = json.loads(config.read_text())
                        self.assertEqual(saved["auto_float_button"], enabled)
                        self.assertFalse(saved["instant_explain_mode"])
                        self.assertEqual(saved["custom"], "keep")
                    self.assertTrue(pending.cancelled.is_set())
                    app.popup.post_hide_float_button.assert_called()
                    self.assertEqual(app.tray.refresh.call_count, 2)
                    app._on_selection_candidate(12, 34, 100)
                    app.popup.post_show_float_button.assert_called_once()
                    app._start_lookup.assert_not_called()
                    app._set_selection_mode("instant")
                    self.assertTrue(app._instant_explain_enabled)

    def test_selection_toggle_registration_and_dispatch(self):
        from src import hotkey

        app = self.make_app()
        app.config = main.AppConfig()
        toggled = threading.Event()
        app._toggle_selection_buttons = Mock(side_effect=toggled.set)
        listener = hotkey.GlobalHotkeyListener(
            app.config.hotkey, Mock(), Mock(), additional_hotkey=app._selection_shortcut(),
            ask_hotkey=app._ask_shortcut(),
        )

        def toggle_message(msg, *_):
            self.assertTrue(listener.additional_registered)
            msg._obj.message = hotkey.WM_HOTKEY
            msg._obj.wParam = listener.ADDITIONAL_HOTKEY_ID
            return 1

        with patch.object(hotkey, "user32") as windows:
            messages = iter((True, False))
            windows.GetMessageW.side_effect = lambda *args: toggle_message(*args) if next(messages) else 0
            listener._run_loop()
            self.assertEqual(windows.RegisterHotKey.call_count, 3)
            windows.RegisterHotKey.assert_any_call(None, listener.ADDITIONAL_HOTKEY_ID,
                                                  hotkey.MOD_CONTROL | hotkey.MOD_NOREPEAT, 0x20)
            windows.UnregisterHotKey.assert_any_call(None, listener.ADDITIONAL_HOTKEY_ID)
            self.assertFalse(listener.additional_registered)
            self.assertTrue(toggled.wait(1))
            app._toggle_selection_buttons.assert_called_once_with()
            listener.callback.assert_not_called()

    def test_selection_toggle_conflicts_leave_lookup_shortcuts_available(self):
        from src import hotkey

        app = self.make_app()
        app.config = main.AppConfig(ai_enabled=False)
        for value in ("", "invalid", "Ctrl+Shift+Space", "Alt + Control + Space"):
            app.config.selection_toggle_hotkey = value
            self.assertIsNone(app._selection_shortcut())
        app.config = main.AppConfig()
        listener = hotkey.GlobalHotkeyListener(
            app.config.hotkey, Mock(), Mock(), additional_hotkey=app._selection_shortcut(),
            ask_hotkey=app._ask_shortcut(),
        )
        with patch.object(hotkey, "user32") as windows:
            windows.RegisterHotKey.side_effect = lambda _, ident, *_args: ident != listener.ADDITIONAL_HOTKEY_ID
            windows.GetMessageW.return_value = 0
            listener._run_loop()
            self.assertIsNone(listener._register_error)
            self.assertFalse(listener.additional_registered)
            windows.UnregisterHotKey.assert_any_call(None, listener.HOTKEY_ID)
            windows.UnregisterHotKey.assert_any_call(None, listener.ASK_ID)
            self.assertEqual(windows.UnregisterHotKey.call_count, 2)

    def test_ask_button_and_shortcut_warm_during_capture_without_explaining(self):
        for shortcut in (True, False):
            app = self.make_app()
            app._ai_action = Mock(return_value=None)
            app.popup.ask_from_active.return_value = False
            app._open_ask = Mock()
            self.uia.return_value = "a short selection"
            with patch.object(main.threading, "Thread") as thread:
                if shortcut:
                    app._auto_float_enabled = False
                    app._on_ask_hotkey(100)
                else:
                    app._on_selection_candidate(12, 34, 100)
                    app._on_float_button_clicked(app._capture_request, 12, 34, True)
                self.assertEqual(thread.call_args_list[0].kwargs["target"], app._warm_model)
                capture = thread.call_args.kwargs
            capture["target"](*capture["args"])
            app._open_ask.assert_called_once()
            app._start_lookup.assert_not_called()

    def test_dismissed_button_does_not_trigger_capture(self):
        app = self.make_app()
        app._on_selection_candidate(12, 34, 100)
        pending = app._capture_request
        app._dismiss_capture()
        with patch.object(main.threading, "Thread") as thread:
            app._on_float_button_clicked(pending, 12, 34)
        thread.assert_not_called()

    def test_hotkey_and_instant_explain_start_capture_directly(self):
        for instant in (False, True):
            with self.subTest(instant=instant), patch.object(main.threading, "Thread") as thread:
                app = self.make_app()
                app._instant_explain_enabled = instant
                if instant:
                    app._on_selection_candidate(12, 34, 100)
                else:
                    app._on_hotkey_triggered(100)
                thread.assert_called_once()
                app.popup.post_show_float_button.assert_not_called()

    @staticmethod
    def make_app():
        app = main.QuickMeaningApp.__new__(main.QuickMeaningApp)
        app.config = Mock(excluded_processes=())
        app.popup = Mock(clipboard_hwnd=300, setup_open=False)
        app.popup.post_dismiss_on_input.return_value = False
        app._capture_lock = threading.Lock()
        app._capture_request = None
        app._auto_float_enabled = True
        app._instant_explain_enabled = False
        app._is_shutting_down = False
        app._start_lookup = Mock()
        return app


@unittest.skipUnless(sys.platform == "win32", "Windows clipboard")
class ClipboardTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.win = stack.enter_context(patch.object(clipboard, "user32"))
        self.win.OpenClipboard.return_value = True
        self.win.GetClipboardOwner.return_value = 101
        self.win.GetClipboardSequenceNumber.return_value = 8
        self.win.EmptyClipboard.return_value = True
        self.win.SetClipboardData.side_effect = lambda fmt, handle: handle
        self.history_fmt = 0xC114
        self.win.RegisterClipboardFormatW.return_value = self.history_fmt
        self.kernel = stack.enter_context(patch.object(clipboard, "kernel32"))
        self.kernel.GlobalAlloc.return_value = 789
        self.backup = clipboard.ClipboardBackup(clipboard.BackupState.COMPLETE, 7, 200)

    def test_restore_publishes_all_formats_and_transfers_ownership(self):
        self.backup.formats = {13: 123, 15: 345, 0xC113: 567}
        clipboard.finish_copy(self.backup, 8, 300)
        self.win.OpenClipboard.assert_called_once_with(300)
        self.win.EmptyClipboard.assert_called_once()
        self.win.RegisterClipboardFormatW.assert_called_once_with("CanIncludeInClipboardHistory")
        self.kernel.GlobalAlloc.assert_called_once_with(clipboard.GMEM_MOVEABLE | clipboard.GMEM_ZEROINIT, 4)
        self.assertEqual([call.args for call in self.win.SetClipboardData.call_args_list],
                         [(13, 123), (15, 345), (0xC113, 567), (self.history_fmt, 789)])
        self.assertEqual(self.backup.formats, {})
        self.kernel.GlobalFree.assert_not_called()
        self.win.CloseClipboard.assert_called_once()

    def test_restore_replaces_previous_history_preference_once(self):
        self.backup.formats = {8: 123, self.history_fmt: 456}
        clipboard.finish_copy(self.backup, 8, 300)
        self.assertEqual([call.args for call in self.win.SetClipboardData.call_args_list],
                         [(8, 123), (self.history_fmt, 789)])
        self.backup.release()
        self.kernel.GlobalFree.assert_called_once_with(456)

    def test_history_flag_failure_preserves_image_and_releases_rejected_flag(self):
        self.backup.formats = {8: 123}
        self.win.SetClipboardData.side_effect = [123, None]
        with self.assertLogs(clipboard.logger, level="WARNING"):
            clipboard.finish_copy(self.backup, 8, 300)
        self.assertEqual(self.backup.formats, {self.history_fmt: 789})
        self.backup.release()
        self.kernel.GlobalFree.assert_called_once_with(789)

    def test_failed_history_allocation_still_restores_image(self):
        self.backup.formats = {8: 123}
        self.kernel.GlobalAlloc.return_value = None
        with self.assertLogs(clipboard.logger, level="WARNING"):
            clipboard.finish_copy(self.backup, 8, 300)
        self.win.SetClipboardData.assert_called_once_with(8, 123)

    def test_failed_restore_only_releases_rejected_handle(self):
        self.backup.formats = {13: 123, 15: 345, 0xC113: 567}
        self.win.SetClipboardData.side_effect = [123, None, 567, 789]
        with self.assertLogs(clipboard.logger, level="WARNING") as log:
            clipboard.finish_copy(self.backup, 8, 300)
        self.assertIn("format 15", log.output[0])
        self.assertEqual(self.backup.formats, {15: 345})
        self.backup.release()
        self.kernel.GlobalFree.assert_called_once_with(345)

    def test_partial_backup_is_discarded(self):
        self.win.EnumClipboardFormats.side_effect = [13, 0x80]
        with patch.object(clipboard, "_duplicate_format", side_effect=[123, None]):
            backup = clipboard.backup_clipboard()
            self.assertEqual(backup.state, clipboard.BackupState.FAILED)
            self.assertFalse(backup.formats)
            self.kernel.GlobalFree.assert_called_once_with(123)
        self.win.CloseClipboard.assert_called_once()

    def test_failed_or_empty_backup_leaves_clipboard_empty(self):
        for state in (clipboard.BackupState.FAILED, clipboard.BackupState.EMPTY):
            with self.subTest(state=state):
                self.win.EmptyClipboard.reset_mock()
                self.backup.state = state
                clipboard.finish_copy(self.backup, 8, 300)
                self.win.EmptyClipboard.assert_called_once()
                self.win.RegisterClipboardFormatW.assert_not_called()
                self.win.SetClipboardData.assert_not_called()

    def test_newer_contents_survive_cleanup_regardless_of_backup(self):
        self.win.GetClipboardSequenceNumber.return_value = 9
        for state in clipboard.BackupState:
            with self.subTest(state=state):
                self.backup.state = state
                clipboard.finish_copy(self.backup, 8, 300)
                self.win.EmptyClipboard.assert_not_called()
                self.win.RegisterClipboardFormatW.assert_not_called()
                self.win.SetClipboardData.assert_not_called()

    def test_unchanged_clipboard_is_rejected_even_if_the_old_owner_exits(self):
        self.backup.owner = 101
        self.win.GetClipboardSequenceNumber.return_value = 7
        for owner in (101, None):
            with self.subTest(owner=owner):
                self.win.GetClipboardOwner.return_value = owner
                self.assertIsNone(clipboard.read_copied_text(self.backup, lambda owner: True))
                self.win.GetClipboardData.assert_not_called()

    def test_verified_helper_can_render_delayed_text(self):
        self.win.GetClipboardOwner.return_value = 301
        self.win.GetClipboardSequenceNumber.side_effect = (7, 9)
        self.win.GetClipboardData.return_value = 123
        buffer = ctypes.create_unicode_buffer("fresh\r\ntext \U0001f4da")
        self.kernel.GlobalSize.return_value = ctypes.sizeof(buffer)
        self.kernel.GlobalLock.return_value = ctypes.addressof(buffer)
        self.assertEqual(clipboard.read_copied_text(self.backup, lambda owner: owner == 301), (buffer.value, 9))
        self.kernel.GlobalUnlock.assert_called_once()

    def test_disallowed_owner_is_rejected_before_reading_data(self):
        for owner in (200, None):
            with self.subTest(owner=owner):
                self.win.GetClipboardOwner.return_value = owner
                self.assertIsNone(clipboard.read_copied_text(self.backup, lambda owner: False))
        self.win.GetClipboardData.assert_not_called()

    def test_confirmed_source_copy_can_still_be_cleaned_after_cancellation(self):
        self.win.GetClipboardData.return_value = 123
        buffer = ctypes.create_unicode_buffer("fresh text")
        self.kernel.GlobalSize.return_value = ctypes.sizeof(buffer)
        self.kernel.GlobalLock.return_value = ctypes.addressof(buffer)
        self.assertEqual(clipboard.read_copied_text(self.backup, lambda owner: owner == 101), (buffer.value, 8))
