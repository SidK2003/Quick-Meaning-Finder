import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


def exercise_cards():
    # Tk needs a desktop on the interactive station to deliver key events.
    # Keep these windows off the user's desktop. No clipboard operations here.
    import ctypes
    import os
    from ctypes import wintypes
    from test_windows_clipboard import bind, require
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    create = bind(user32, "CreateDesktopW", wintypes.HANDLE, wintypes.LPCWSTR,
                  wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p)
    desktop = create(f"QmfReadingTest{os.getpid()}", None, None, 0, 0x02000000, None)
    if not desktop:
        print("Cannot create an isolated desktop", ctypes.get_last_error())
        sys.exit(77)
    require(bind(user32, "SetThreadDesktop", wintypes.BOOL, wintypes.HANDLE)(desktop))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from src.popup_ui import MeaningPopupManager
    from src.language_ui import choose_language

    cancelled = []
    follow = []
    manager = MeaningPopupManager(cancelled.append, on_follow_up=lambda *args: follow.append(args) or 9,
                                  on_retry_request=lambda *args: 10)
    root = manager.root
    try:
        for i in range(1, 5):
            manager.post_open_card(i, f"term {i}", 100, 100, "Loading", language="es")
            manager.post_begin_stream(i)
            manager._poll_queue()
            manager._active._toggle_pin()
            if i < 4:
                assert not manager.post_dismiss_on_input()
        assert len(manager._pins) == 3 and manager._active._current_request_id == 4
        first, second, third = manager._pins
        manager.post_token(1, "## Topic\n- **ma")
        manager.post_token(2, "unrelated")
        manager._poll_queue()
        first._render_reply()
        assert first._text_box.tag_ranges("h2")
        second.close_popup()
        manager.post_token(2, "late event")
        manager.post_token(1, "in** *point*")
        manager.post_done(1)
        manager.post_lookup_result(3, "**cached**", "Cached AI")
        manager._poll_queue()
        assert first._answer_on_card() == "Topic\n• main point"
        assert first._text_box.get("1.0", "end-1c") == first._answer_on_card(), ascii((first._text_box.get("1.0", "end-1c"), first._answer_on_card()))
        assert first._text_box.tag_ranges("bold") and first._text_box.tag_ranges("italic")
        assert third._text_box.get("1.0", "end-1c") == "cached"
        assert cancelled == [2]
        first._toggle_follow_up()
        first._follow_up_entry.insert(0, "Why?")
        first._submit_follow_up()
        assert follow[0][-1] == "es"
        manager.post_token(9, "cut off")
        manager.post_begin_stream(9)
        manager.post_token(9, "**complete**")
        manager.post_done(9)
        manager._poll_queue()
        assert first._answer_on_card().endswith("Why?\ncomplete")
        assert first._text_box.get("1.0", "end-1c") == first._answer_on_card(), ascii((first._text_box.get("1.0", "end-1c"), first._answer_on_card()))
        first._handle_retry_click()
        manager.post_token(10, "fresh")
        manager.post_done(10)
        manager._poll_queue()
        assert first._answer_on_card() == "fresh"
        first._toggle_pin()
        assert manager._active is first and cancelled == [2, 4]
        assert manager.post_dismiss_on_input()
        manager._poll_queue()
        assert manager._active is None and manager._pins == [third]
        chosen = []
        choose_language(root, "en", chosen.append)
        win = root.children["languages"]
        search = win.children["search"]
        frame = win.children["!frame"]
        choices = frame.children["!listbox"]
        scroll = frame.children["!scrollbar"]
        root.update()
        assert scroll.cget("style") == "Qmf.Vertical.TScrollbar" and scroll.winfo_ismapped()
        start = choices.curselection()[0]
        choose_language(root, "en", chosen.append)
        root.update()
        search.event_generate("<Down>")
        assert choices.curselection() == (start + 1,)
        choices.focus_force()
        root.update()
        choices.event_generate("<Up>")
        assert choices.curselection() == (start,)
        for _ in range(20):
            choices.event_generate("<Down>")
        root.update()
        assert choices.curselection() == (start + 20,) and choices.bbox(start + 20)
        search.focus_force()
        search.insert(0, "zzzzzz")
        root.update()
        search.event_generate("<Down>")
        assert not choices.curselection()
        search.delete(0, "end")
        search.insert(0, "Español")
        root.update()
        assert not scroll.winfo_ismapped()
        search.event_generate("<Down>")
        search.event_generate("<Return>")
        assert chosen == ["es"]
        third.close_popup()
    finally:
        root.destroy()


class ReadingTests(unittest.TestCase):
    def test_prompt_routing(self):
        from src.llm_client import selection_instructions, TERM, SENTENCE, PASSAGE, explanation_prompt
        from src.languages import LANGUAGES
        self.assertEqual(len(LANGUAGES), 100)
        self.assertEqual(selection_instructions("break the ice"), TERM)
        self.assertEqual(selection_instructions("How are you?"), SENTENCE)
        self.assertEqual(selection_instructions("One line. Another line."), PASSAGE)
        self.assertIn("Spanish", explanation_prompt("apple", "es"))
        self.assertNotIn("injected", explanation_prompt("apple", "injected"))

    def test_plain_language_for_each_selection_and_language(self):
        from src.llm_client import explanation_prompt, selection_header
        from src.languages import LANGUAGES
        for text in ("ubiquitous", "break the ice", "Payment requires approval.", "One line. Another line."):
            for code, (name, _) in LANGUAGES.items():
                with self.subTest(text=text, language=code):
                    self.assertIn(f"simple {name}", explanation_prompt(text, code))
                    self.assertIn(f"plain {name}", selection_header(code))

    def test_markdown(self):
        from src.markdown import plain_text
        self.assertEqual(plain_text("## Title\n* **bold** *italic*\n- _more_"),
                         "Title\n• bold italic\n• more")
        self.assertEqual(plain_text("some_code_here and 2 * 3 **pending"), "some_code_here and 2 * 3 **pending")

    @unittest.skipUnless(sys.platform == "win32", "Windows cards")
    def test_independent_cards(self):
        result = subprocess.run([sys.executable, "-B", __file__], capture_output=True, text=True, timeout=30)
        if result.returncode == 77:
            self.skipTest(result.stdout.strip())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)


@unittest.skipUnless(sys.platform == "win32", "Windows installer")
class UpgradeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root / "installQMF.exe"
        self.app = self.root / "QMF.exe"
        self.uninstall = self.root / "Uninstall.exe"
        self.config = self.root / "data" / "config.json"
        self.config.parent.mkdir()
        self.config.write_text('{"max_tokens":120,"context_size":2048,"idle_unload_seconds":90,"custom":"keep"}')
        self.source.write_bytes(b"new")
        self.app.write_bytes(b"old")
        self.uninstall.write_bytes(b"old uninstall")

    def test_upgrade(self):
        from src.updates import upgrade
        self.assertEqual(upgrade(self.source, self.root), self.app)
        self.assertEqual(self.app.read_bytes(), b"new")
        self.assertEqual(self.uninstall.read_bytes(), b"new")
        data = json.loads(self.config.read_text())
        self.assertEqual((data["max_tokens"], data["context_size"]), (480, 4096))
        self.assertEqual((data["idle_unload_seconds"], data["custom"]), (90, "keep"))

    def test_legacy_path(self):
        from src.updates import upgrade
        legacy = self.app.rename(self.root / "QuickMeaningFinder.exe")
        self.assertEqual(upgrade(self.source, self.root), legacy)
        self.assertEqual(legacy.read_bytes(), b"new")

    def test_failed_commit(self):
        from src.updates import upgrade
        with patch("src.updates.update_user_config", side_effect=OSError):
            with self.assertRaises(OSError):
                upgrade(self.source, self.root)
        self.assertEqual(self.app.read_bytes(), b"old")
        self.assertEqual(self.uninstall.read_bytes(), b"old uninstall")

    def test_release_check_requires_confirmation(self):
        from unittest.mock import Mock
        from io import BytesIO
        from src.updates import check_updates

        popup = Mock()
        popup.post_callback.side_effect = lambda fn: fn()
        with patch("src.updates.urlopen", return_value=BytesIO(b'{"tag_name":"v1.10.0"}')), \
                patch("src.updates.messagebox.askyesno", return_value=False) as ask, \
                patch("src.updates.webbrowser.open") as browser:
            check_updates(popup)
            ask.assert_called_once()
            browser.assert_not_called()

    def test_offline_release_check(self):
        from unittest.mock import Mock
        from src.updates import check_updates

        popup = Mock()
        popup.post_callback.side_effect = lambda fn: fn()
        with patch("src.updates.urlopen", side_effect=OSError), patch("src.updates.messagebox.showerror") as error:
            check_updates(popup)
            error.assert_called_once()

    def test_no_downgrade(self):
        from src.updates import upgrade
        self.config.write_text('{"installed_version":"9.0.0"}')
        with self.assertRaises(ValueError):
            upgrade(self.source, self.root)
        self.assertEqual(self.app.read_bytes(), b"old")


if __name__ == "__main__":
    exercise_cards()
