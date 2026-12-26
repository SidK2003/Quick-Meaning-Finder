import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


def check_stream_viewport(card):
    """Observe intermediate scrollbar positions, including jumps hidden by a final see()."""
    box = card._text_box
    root = card.root
    root.update()
    positions = []
    scrollbar = box.cget("yscrollcommand")

    def record(first, last):
        positions.append(float(first))
        root.tk.call(scrollbar, first, last)

    def stream(chunk):
        positions.clear()
        card._append_token(chunk)
        card._render_reply()
        root.update()

    box.configure(yscrollcommand=record)
    try:
        stream("Making videos on a server costs money for each person. " * 35)
        assert box.yview()[0] > 0
        for chunk in (" Another sentence.", "\n- **करार", "ाचा भंग**: ", "याचा अर्थ काय? " * 12):
            stream(chunk)
            assert all(top > 0 for top in positions), positions
            assert box.yview()[1] == 1, box.yview()
        assert box.tag_ranges("bold")
        assert box.get("1.0", "end-1c").strip() == card._answer_on_card()

        box.yview_moveto(0.25)
        root.update()
        anchor = box.index("@0,0")
        box.tag_add("sel", anchor, f"{anchor}+8c")
        selected = box.get("sel.first", "sel.last")
        stream("More text below the visible area. " * 20)
        assert box.index("@0,0") == anchor
        assert box.get("sel.first", "sel.last") == selected
    finally:
        box.configure(yscrollcommand=scrollbar)


def check_popup_motion(manager):
    """Run real Tk timers on the isolated desktop with a controlled frame clock."""
    from src import popup_ui as ui
    from types import SimpleNamespace
    import tkinter as tk

    root = manager.root

    def check_card_style(hwnd):
        # Check the actual Windows wrapper. Tk can rewrite its styles on alpha changes.
        style = ui._user32.GetWindowLongPtrW(hwnd, ui.GWL_EXSTYLE)
        assert style & ui.WS_EX_TOOLWINDOW, hex(style)
        assert not style & ui.WS_EX_NOACTIVATE, hex(style)

    def advance(ms):
        clock.return_value += ms / 1000
        done = tk.BooleanVar(root)
        root.after(32, done.set, True)
        root.wait_variable(done)
        root.update()

    def open_card(i, ask=False):
        manager.post_open_card(i, "short", 100, 100, "Loading", ask=ask)
        manager._poll_queue()
        root.update()
        check_card_style(manager._active._popup_hwnd)
        return manager._active

    with (patch.object(ui, "client_animations_enabled", return_value=True) as system,
          patch.object(ui, "POPUP_ANIMATIONS", True),
          patch.object(ui, "monotonic", return_value=0.0) as clock):
        card = open_card(51, ask=True)
        win = card._popup
        y = win.winfo_y()
        assert 0 < win.attributes("-alpha") < 1
        assert root.focus_get() == card._follow_up_entry
        card._follow_up_entry.event_generate("<KeyPress-a>")
        assert card._follow_up_entry.get() == "a"
        advance(60)
        assert 0.15 < win.attributes("-alpha") < 1
        advance(90)
        assert win.attributes("-alpha") == 1 and win.winfo_y() == y - card._rise
        assert root.focus_get() == card._follow_up_entry
        hwnd = card._popup_hwnd
        check_card_style(hwnd)
        card.close_popup()
        assert manager._active is None and manager._fading is win
        advance(45)
        assert 0 < win.attributes("-alpha") < 0.8 and win.attributes("-disabled")
        assert ui._user32.GetWindowLongPtrW(hwnd, ui.GWL_EXSTYLE) & ui.WS_EX_TRANSPARENT
        assert ui._user32.GetWindowLongPtrW(hwnd, ui.GWL_EXSTYLE) & ui.WS_EX_TOOLWINDOW
        advance(60)
        assert not win.winfo_exists() and manager._fading is None

        # Dictionary hits often arrive in the same queue batch as the open.
        definition = "A definition with several wrapped lines. " * 10
        manager.post_open_card(58, "word", 100, 100, "Looking up...")
        manager.post_lookup_result(58, definition, "Dictionary")
        manager._poll_queue()
        root.update()
        card = manager._active
        win = card._popup
        height = win.winfo_height()
        assert height > win.winfo_reqheight()
        assert win.attributes("-alpha") == 0
        assert card._text_box.get("1.0", "end-1c") == definition
        advance(25)
        assert 0 < win.attributes("-alpha") < 0.15
        advance(120)
        assert win.attributes("-alpha") == 1 and win.winfo_height() == height
        check_card_style(card._popup_hwnd)

        with patch.object(manager, "_on_follow_up", return_value=59):
            for ask in (False, True):
                if ask:
                    card = open_card(60, ask=True)
                    assert card._reveal.job is None
                    card._follow_up_entry.insert(0, "First question")
                    card._follow_up_entry.event_generate("<Return>")
                    manager.post_begin_stream(59)
                    manager.post_token(59, "First answer")
                    manager.post_done(59)
                    manager._poll_queue()
                else:
                    card._follow_up_btn.invoke()
                    root.update()
                    entry = card._follow_up_entry
                    assert card._reveal.job is not None and root.focus_get() == entry
                    entry.event_generate("<KeyPress-a>")
                    assert entry.get() == "a"
                    entry.delete(0, "end")
                    geometry = win.geometry()
                    y = card._follow_up_frame.winfo_y()
                    advance(60)
                    assert entry["highlightcolor"] not in (ui.BG_CARD, ui.FOCUS_RING)
                    advance(100)
                    assert win.geometry() == geometry and card._follow_up_frame.winfo_y() < y
                    assert entry["highlightcolor"] == ui.FOCUS_RING
                    assert card._reveal.job is None
                    entry.event_generate("<Escape>")
                    card._follow_up_btn.invoke()
                    entry.event_generate("<Escape>")
                    assert card._reveal.job is None and not card._editing_follow_up
                    card._follow_up_btn.invoke()
                box = card._text_box
                card._follow_up_entry.insert(0, "Example?")
                card._ask_btn.invoke()
                assert card._reveal.job is None
                assert box.tag_cget("sent", "foreground") == ui.BRASS
                manager.post_begin_stream(59)
                manager.post_token(59, "A reply")
                manager.post_done(59)
                manager._poll_queue()
                advance(150)
                assert box.get(*box.tag_ranges("sent")).strip() == "Example?"
                assert box.tag_cget("sent", "foreground") not in (ui.BRASS, ui.TEXT_PRIMARY)
                assert root.focus_get() == card._follow_up_entry
                text = box.get("1.0", "end-1c")
                advance(180)
                assert not box.tag_ranges("sent") and box.get("1.0", "end-1c") == text
                assert text.endswith("Example?\nA reply")

        card = open_card(52)
        manager.post_begin_stream(52)
        manager.post_token(52, "A long definition. " * 50)
        manager.post_done(52)
        manager._poll_queue()
        root.update()
        height = card._popup.winfo_height()
        button = card._copy_btn
        button.event_generate("<Enter>")
        advance(40)
        assert button["image"] not in (str(button.icon), str(button.hover_icon))
        button.event_generate("<Leave>")
        advance(90)
        assert button["image"] == str(button.icon)
        button.event_generate("<Enter>")
        advance(90)
        assert button["image"] == str(button.hover_icon)
        assert card._popup.winfo_height() == height
        card.close_popup()
        replacement = open_card(53)
        assert manager._fading is None
        replacement._start_drag(SimpleNamespace(x_root=120, y_root=130))
        replacement._drag_popup(SimpleNamespace(x_root=140, y_root=150))
        root.update()
        dragged = replacement._popup.geometry()
        advance(150)
        assert replacement._popup.geometry() == dragged
        replacement.close_popup()

        resizing = open_card(55)
        resizing._start_resize(SimpleNamespace(x_root=400, y_root=300))
        resizing._resize_popup(SimpleNamespace(x_root=460, y_root=360), 1, 1)
        resizing._end_resize(None)
        root.update()
        resized = resizing._popup.geometry()
        advance(150)
        assert resizing._popup.geometry() == resized

        early = open_card(56)
        win = early._popup
        assert early._transition.job is not None
        early.close_popup()
        assert manager._fading is win
        pinned = open_card(57)
        assert not win.winfo_exists()
        pinned._toggle_pin()
        assert pinned._popup.attributes("-alpha") == 1
        assert pinned._transition.job is None
        check_card_style(pinned._popup_hwnd)
        pinned.close_popup()
        advance(150)

        for preference, toggle in ((False, True), (True, False)):
            system.return_value = preference
            with patch.object(ui, "POPUP_ANIMATIONS", toggle):
                card = open_card(62)
                manager.post_lookup_result(62, "Definition", "Dictionary")
                manager._poll_queue()
                card._follow_up_btn.invoke()
                assert card._editing_follow_up and card._reveal.job is None
                card = open_card(54, ask=True)
                win = card._popup
                assert win.attributes("-alpha") == 1 and card._transition.job is None
                with patch.object(manager, "_on_follow_up", return_value=61):
                    card._follow_up_entry.insert(0, "No animation")
                    card._ask_btn.invoke()
                    assert not card._text_box.tag_ranges("sent")
                    assert card._send_transition.job is None
                card.close_popup()
                assert not win.winfo_exists()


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
    from src.ui_style import BRASS, TEXT_MUTED
    from src.language_ui import choose_language

    cancelled = []
    follow = []
    manager = MeaningPopupManager(cancelled.append, on_follow_up=lambda *args: follow.append(args) or 9,
                                  on_retry_request=lambda *args: 10)
    root = manager.root
    try:
        check_popup_motion(manager)
        cancelled.clear()
        for i in range(1, 5):
            manager.post_open_card(i, f"term {i}", 100, 100, "Loading", language="es")
            manager.post_begin_stream(i)
            manager._poll_queue()
            manager._active._toggle_pin()
            if i < 4:
                assert not manager.post_dismiss_on_input()
        assert len(manager._pins) == 3 and manager._active._current_request_id == 4
        first, second, third = manager._pins
        check_stream_viewport(first)
        manager.post_begin_stream(1)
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
        assert first._status_label.cget("fg") == third._status_label.cget("fg") == BRASS
        manager.post_status(3, "Waiting for AI...")
        manager._poll_queue()
        assert third._status_label.cget("fg") == TEXT_MUTED
        manager.post_lookup_result(3, "definition", "Dictionary")
        manager._poll_queue()
        assert third._status_label.cget("fg") == BRASS
        assert cancelled == [2]
        first._toggle_follow_up()
        first._follow_up_entry.insert(0, "Why?")
        first._submit_follow_up()
        assert first._status_label.cget("fg") == TEXT_MUTED
        assert follow[0][-2:] == ("es", "")
        manager.post_token(9, "cut off")
        manager.post_begin_stream(9)
        manager.post_token(9, "**complete**")
        manager.post_done(9)
        manager._poll_queue()
        assert first._answer_on_card().endswith("Follow-up: Why?\ncomplete")
        assert first._status_label.cget("fg") == BRASS
        assert first._text_box.get("1.0", "end-1c") == "Topic\n• main point\n\nWhy?\ncomplete"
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
        from unittest.mock import Mock
        manager._on_float_click = Mock()
        selection = Mock()
        manager._show_float_button(selection, 80, 90)
        root.update()
        assert manager._float_ask.winfo_ismapped()
        manager._float_ask.event_generate("<Button-1>")
        manager._on_float_click.assert_called_once_with(selection, 80, 90, True)
        # A private desktop has no system foreground window. Simulate Windows
        # granting activation only when Ask requests it, independently of Tk focus.
        with patch("src.popup_ui._user32.GetForegroundWindow", return_value=0) as foreground:
            def activate(hwnd):
                foreground.return_value = hwnd
                return True

            with patch("src.popup_ui._user32.SetForegroundWindow", side_effect=activate):
                manager.post_open_card(17, "short", 80, 90, "", ask=True)
                manager._poll_queue()
                root.update()
            draft = manager._active
            assert foreground() == draft._popup_hwnd
            assert not manager.post_dismiss_on_key()
            draft._popup.event_generate("<KeyPress-a>")
            manager._poll_queue()
            root.update()
            assert draft._follow_up_entry.get() == "a"
            assert manager.post_dismiss_on_input(draft._popup_hwnd)
            manager._poll_queue()
            assert manager._active is draft
            assert manager.post_dismiss_on_input(None)
            manager._poll_queue()
            assert manager._active is None
        manager._ai_action = lambda: "Set up AI"
        manager._show_float_button(selection, 80, 90)
        root.update()
        assert not manager._float_ask.winfo_ismapped()
        manager._float_label.event_generate("<Button-1>")
        manager._on_float_click.assert_called_with(selection, 80, 90, False)
        manager._on_setup_ai = Mock()
        manager.post_open_card(18, "short", 100, 100, "Loading")
        manager.post_lookup_result(18, "brief", "Dictionary")
        manager._poll_queue()
        root.update()
        card = manager._active
        setup = card._setup_btn
        assert setup.winfo_ismapped() and setup.cget("image")
        assert setup.winfo_rooty() == card._copy_btn.winfo_rooty()
        assert not card._setup_hint.winfo_ismapped()
        assert card._status_label.winfo_width() >= card._status_label.winfo_reqwidth()
        with patch("src.popup_ui.TOOLTIP_DELAY_MS", 0):
            for action in ("Set up AI", "Locate model"):
                manager._ai_action = lambda: action
                card._retry_btn.invoke()
                root.update()
                assert card._setup_hint.winfo_ismapped()
                assert card._setup_hint.cget("text").startswith(action)
                setup.event_generate("<Enter>")
                root.update()
                tip, = card._popup.place_slaves()
                assert tip.cget("text") == action
                setup.event_generate("<Leave>")
        setup.invoke()
        manager._on_setup_ai.assert_called_once_with()
        manager._ai_action = lambda: None
        card._set_streaming(False)
        root.update()
        assert not setup.winfo_ismapped() and not card._setup_hint.winfo_ismapped()
        card.close_popup()
        manager.post_open_card(14, "short", 100, 100, "Loading")
        manager._poll_queue()
        root.update()

        def replace(term, x, y, original):
            manager.post_open_card(15, term, x, y, "", original, ask=True)

        assert manager.ask_from_active(manager._active._popup_hwnd, replace)
        manager._poll_queue()
        root.update()
        manager._poll_queue()
        assert 14 in cancelled and manager._pins == [third]
        manager._poll_queue()
        root.update()
        draft = manager._active
        assert draft._text_box.get("1.0", "end-1c") == "short"
        assert root.focus_get() == draft._follow_up_entry
        draft._follow_up_entry.event_generate("<Escape>")
        root.update()
        assert manager._active is None
        manager._saved_terms = Mock()
        original = "Train\n" + "is late " * 100
        manager.post_open_card(11, " ".join(original.split()), 100, 100, "", original, "es", ask=True)
        manager._poll_queue()
        root.update()
        ask = manager._active
        assert ask._follow_up_entry.winfo_ismapped()
        assert not ask._actions_frame.winfo_ismapped()
        assert ask._text_box.get("1.0", "end-1c").endswith("…")
        assert ask._text_box.yview()[1] == 1, ask._text_box.yview()
        assert len(follow) == 1
        ask._follow_up_entry.insert(0, "Why?")
        ask._follow_up_entry.event_generate("<Return>")
        assert follow[-1] == (11, original, "", "Why?", (), "es", "Why?")
        root.update()
        assert ask._follow_up_entry.winfo_ismapped() and root.focus_get() == ask._follow_up_entry
        assert ask._follow_up_entry.get() == ""
        with patch("src.popup_ui.TOOLTIP_DELAY_MS", 0):
            ask._copy_btn.event_generate("<Enter>")
            root.update()
            assert not ask._popup.place_slaves()
            ask._copy_btn.event_generate("<Leave>")
        ask._follow_up_entry.insert(0, "Where?")
        ask._follow_up_entry.event_generate("<Return>")
        assert len(follow) == 2
        manager.post_token(9, "partial")
        manager.post_begin_stream(9)
        manager.post_token(9, "**Ice**")
        manager.post_done(9)
        manager._poll_queue()
        root.update()
        assert ask._actions_frame.winfo_ismapped()
        assert ask._text_box.get("1.0", "end-1c") == "Why?\nIce"
        # Check immediate hover and tooltip behavior with motion disabled.
        with patch("src.popup_ui.TOOLTIP_DELAY_MS", 0), patch("src.popup_ui.POPUP_ANIMATIONS", False):
            for button in (ask._copy_btn, ask._copy_selection_btn, ask._save_btn, ask._retry_btn):
                assert button.cget("image") and button.cget("compound") == "none"
                original_icon = button.cget("image")
                bounds = button.winfo_width(), button.winfo_height()
                button.event_generate("<Enter>")
                hover = button.cget("image")
                assert hover != original_icon
                assert root.tk.call(hover, "transparency", "get", 0, 0)
                assert not root.tk.call(hover, "transparency", "get", button.hover_icon.width() // 2, 2)
                assert not ask._popup.place_slaves()
                root.update()
                assert (button.winfo_width(), button.winfo_height()) == bounds
                tip, = ask._popup.place_slaves()
                assert tip.winfo_ismapped() and tip.cget("text") == button.cget("text")
                assert tip.cget("image")
                assert tip.winfo_x() + tip.winfo_width() <= ask._popup.winfo_width()
                assert root.focus_get() == ask._follow_up_entry
                button.event_generate("<Leave>")
                assert button.cget("image") == original_icon
                assert not ask._popup.place_slaves()
            button.event_generate("<Enter>")
            button.event_generate("<Leave>")
            root.update()
            assert not ask._popup.place_slaves()
        assert ask._answer_on_card() == "Ice"
        assert ask._follow_up_entry.winfo_ismapped() and root.focus_get() == ask._follow_up_entry
        assert not ask._follow_up_btn.winfo_ismapped()
        assert ask._copy_selection_btn.cget("text") == "Copy Selected Text"
        assert ask._follow_up_entry.get() == "Where?"
        assert ask._follow_up_frame.winfo_y() < ask._actions_frame.winfo_y()
        ask._ask_btn.invoke()
        assert follow[-1][1:] == (original, "**Ice**", "Where?", (), "es", "Why?")
        manager.post_token(9, "Outside")
        manager.post_done(9)
        manager._poll_queue()
        assert ask._text_box.get("1.0", "end-1c") == "Why?\nIce\n\nWhere?\nOutside"
        ask._save_current_answer()
        manager._saved_terms.save.assert_called_once_with(
            original, "Question: Why?\n\nIce\n\nFollow-up: Where?\nOutside", source=None)
        ask._handle_retry_click()
        assert follow[-1][1:] == (original, "", "Why?", (), "es", "Why?")
        ask.close_popup()
        manager.post_open_card(16, "short", 100, 100, "", ask=True)
        manager._poll_queue()
        root.update()
        ask = manager._active
        ask._follow_up_entry.insert(0, "Explain?")
        ask._ask_btn.invoke()
        manager.post_token(9, "Brief")
        manager.post_done(9)
        manager._poll_queue()
        root.update()
        assert ask._follow_up_entry.winfo_ismapped() and root.focus_get() == ask._follow_up_entry
        assert ask._follow_up_entry.get() == ""
        ask._follow_up_entry.event_generate("<Escape>")
        root.update()
        assert not ask._editing_follow_up
        assert ask._follow_up_btn.winfo_ismapped()
        assert ask._follow_up_btn.winfo_rooty() == ask._copy_btn.winfo_rooty()
        assert ask._follow_up_btn.cget("image") and ask._follow_up_btn.cget("compound") == "none"
        with patch("src.popup_ui.TOOLTIP_DELAY_MS", 0):
            ask._follow_up_btn.event_generate("<Enter>")
            root.update()
            tip, = ask._popup.place_slaves()
            assert tip.cget("text") == "Follow Up"
            ask._follow_up_btn.invoke()
            root.update()
            assert ask._reveal.job is None
            assert not ask._popup.place_slaves()
            assert root.focus_get() == ask._follow_up_entry
        assert ask._copy_selection_btn.cget("fg") == ask._copy_btn.cget("fg")
        assert ask._status_label.winfo_width() >= ask._status_label.winfo_reqwidth()
        ask.close_popup()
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

        from src.saved_terms import SavedTerm, SavedTermsView
        from src.saved_terms_ui import SavedTermsWindow
        store = Mock()
        store.load_view.return_value = SavedTermsView(width=460)
        sentence = "Wisdom. " + "x" * 150
        store.list.return_value = [SavedTerm(1, sentence, sentence, 1700000000)]
        saved = SavedTermsWindow(root, store)
        saved.show()
        root.update()
        title, meaning, _ = saved._wrap_widgets
        assert title.cget("text") == meaning.cget("text") == "Wisdom…"
        title.invoke()
        assert title.cget("text") == meaning.cget("text") == sentence
        toolbar = saved._search.master
        for column in (1, 2):
            selector = toolbar.grid_slaves(row=1, column=column)[0]
            assert str(selector.cget("anchor")) == "w"
            selector["menu"].invoke(1)
        root.update()
        assert (saved._sort.get(), saved._density.get()) == ("A to Z", "Full meanings")
        assert saved._wrap_widgets[1].cget("text") == sentence
        saved.close()
    finally:
        root.destroy()


class ReadingTests(unittest.TestCase):
    def test_shared_window_icon(self):
        from unittest.mock import Mock
        from src import app_icon

        artwork = app_icon.load_app_icon()
        self.assertEqual(artwork.size, (256, 256))
        self.assertEqual(artwork.getpixel((152, 92))[3], 0)  # Clear lens
        self.assertIsNotNone(artwork.getbbox())
        with patch.object(app_icon.ImageTk, "PhotoImage", side_effect=lambda image, master: image):
            for kind, default in ((app_icon.tk.Tk, True), (app_icon.tk.Toplevel, False)):
                window = Mock(spec=kind)
                app_icon.set_window_icon(window)
                inherited, *icons = window.iconphoto.call_args.args
                self.assertIs(inherited, default)
                self.assertEqual([icon.width for icon in icons], [16, 24, 32, 48, 64])

    def test_prompt_routing(self):
        from src.llm_client import selection_instructions, TERM, SENTENCE, PASSAGE, explanation_parts
        from src.languages import LANGUAGES
        self.assertEqual(len(LANGUAGES), 100)
        self.assertEqual(selection_instructions("break the ice"), TERM)
        self.assertEqual(selection_instructions("How are you?"), SENTENCE)
        self.assertEqual(selection_instructions("One line. Another line."), PASSAGE)
        self.assertIn("Spanish", explanation_parts("apple", "es")[0])
        self.assertNotIn("injected", explanation_parts("apple", "injected")[0])

    def test_translation_only_changes_english_short_selection_system_prompts(self):
        from src.languages import LANGUAGES
        from src.llm_client import (
            LONG_PASSAGE, LONG_PASSAGE_REQUEST, PASSAGE, SENTENCE, TERM, explanation_parts,
        )

        for text, template in (("bonjour", TERM), ("Où es-tu ?", SENTENCE),
                               ("Un. Deux.", PASSAGE), ("a" * 1500, LONG_PASSAGE)):
            for code, (name, _) in LANGUAGES.items():
                with self.subTest(text=text[:12], language=code):
                    system, before, after = explanation_parts(text, code)
                    original = template.format(language=name)
                    if code == "en" and template in (TERM, SENTENCE):
                        self.assertTrue(system.startswith(original))
                        self.assertIn("translate it into natural English", system)
                    else:
                        self.assertEqual(system, original)
                    if template == LONG_PASSAGE:
                        self.assertEqual(before, "Quoted text:\n")
                        self.assertEqual(after, LONG_PASSAGE_REQUEST.format(language=name))
                    else:
                        self.assertEqual((before, after), (f"Explain this to me in plain {name}:\n", ""))

    def test_long_passage_boundary_and_cache(self):
        from src.llm_client import LONG_PASSAGE, LONG_PASSAGE_CHARS, PASSAGE, prompt_key, selection_instructions
        from hashlib import sha256
        short = "a" * (LONG_PASSAGE_CHARS - 1)
        long = short + "b"
        self.assertEqual(selection_instructions(short), PASSAGE)
        self.assertEqual(selection_instructions(long), LONG_PASSAGE)
        self.assertEqual(selection_instructions(" " * 50 + short), PASSAGE)
        old = PASSAGE.format(language="English") + "Explain this to me in plain English:\n"
        self.assertEqual(prompt_key(short, "en"), sha256(old.encode()).hexdigest())
        self.assertNotEqual(prompt_key(long, "en"), prompt_key(short, "en"))
        self.assertNotEqual(prompt_key(long, "en"), prompt_key(long, "es"))
        with patch("src.llm_client.LONG_PASSAGE_REQUEST", "Different task"):
            changed = prompt_key(long, "en")
        self.assertNotEqual(changed, prompt_key(long, "en"))

    def test_plain_language_for_each_selection_and_language(self):
        from src.llm_client import explanation_parts
        from src.languages import LANGUAGES
        for text in ("ubiquitous", "break the ice", "Payment requires approval.", "One line. Another line.",
                     "A long article. " * 150):
            for code, (name, _) in LANGUAGES.items():
                with self.subTest(text=text, language=code):
                    system, before, after = explanation_parts(text, code)
                    self.assertIn(f"simple {name}", system)
                    self.assertIn(name, before + after)

    def test_markdown(self):
        from src.markdown import plain_text
        self.assertEqual(plain_text("## Title\n* **bold** *italic*\n- _more_"),
                         "Title\n• bold italic\n• more")
        self.assertEqual(plain_text("some_code_here and 2 * 3 **pending"), "some_code_here and 2 * 3 **pending")

    @unittest.skipUnless(sys.platform == "win32", "Windows focus")
    def test_ask_activation_releases_input_even_if_retry_fails(self):
        from unittest.mock import call
        from src.popup_ui import _activate_ask_window

        with patch("src.popup_ui._user32") as api:
            api.GetForegroundWindow.return_value = 10
            api.SetForegroundWindow.return_value = False
            api.GetWindowThreadProcessId.side_effect = [1, 2]
            api.AttachThreadInput.return_value = True
            _activate_ask_window(20)
            self.assertEqual(api.SetForegroundWindow.call_args_list, [call(20), call(20)])
            self.assertEqual(api.AttachThreadInput.call_args_list, [call(1, 2, True), call(1, 2, False)])

    @unittest.skipUnless(sys.platform == "win32", "Windows focus")
    def test_ask_activation_stops_when_foreground_changes(self):
        from src.popup_ui import _activate_ask_window

        with patch("src.popup_ui._user32") as api:
            api.GetForegroundWindow.side_effect = [10, 30]
            api.SetForegroundWindow.return_value = False
            _activate_ask_window(20)
            api.SetForegroundWindow.assert_called_once_with(20)
            api.AttachThreadInput.assert_not_called()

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
        self.assertEqual(data["selection_toggle_hotkey"], "Ctrl+Space")
        self.assertEqual((data["max_tokens"], data["context_size"]), (480, 4096))
        self.assertEqual((data["idle_unload_seconds"], data["custom"]), (90, "keep"))

    def test_upgrade_preserves_disabled_or_custom_selection_toggle(self):
        from src.updates import upgrade
        for value in ("", "Ctrl+Alt+B"):
            self.config.write_text(json.dumps({"selection_toggle_hotkey": value}))
            upgrade(self.source, self.root)
            self.assertEqual(json.loads(self.config.read_text())["selection_toggle_hotkey"], value)

    def test_legacy_path(self):
        from src.updates import upgrade
        legacy = self.app.rename(self.root / "QuickMeaningFinder.exe")
        self.assertEqual(upgrade(self.source, self.root), legacy)
        self.assertEqual(legacy.read_bytes(), b"new")

    def test_txtsense_upgrade_and_startup_targets(self):
        from src import autostart
        from src.install_location import installed_executable
        from src.updates import upgrade

        installer = self.source.rename(self.root / "installTxtSense.exe")
        app = self.app
        for name in ("QuickMeaningFinder.exe", "QMF.exe", "TxtSense.exe"):
            app = app.rename(self.root / name)
            with self.subTest(name=name), patch.object(autostart, "IS_FROZEN", True), patch.object(
                autostart, "REGISTERED_INSTALL_FOLDER", self.root
            ):
                self.assertEqual(upgrade(installer, self.root), app)
                self.assertEqual(installed_executable(self.root), app)
                self.assertEqual(autostart.get_autostart_command(), f'"{app}" --autostart')

    def test_multiple_launchers_block_upgrade(self):
        from src.updates import upgrade

        other = self.root / "TxtSense.exe"
        other.write_bytes(b"other")
        with self.assertRaises(OSError):
            upgrade(self.source, self.root)
        self.assertEqual(other.read_bytes(), b"other")
        self.assertEqual(self.app.read_bytes(), b"old")
        self.assertEqual(self.uninstall.read_bytes(), b"old uninstall")

    def test_new_folder_and_reinstall_with_retained_terms(self):
        from src.install_location import installed_executable, setup_destination

        parent = self.root / "custom folder"
        fresh = parent / "TxtSense"
        self.assertEqual(setup_destination(parent), fresh)
        self.assertEqual(setup_destination(fresh), fresh)
        self.assertEqual(installed_executable(fresh), fresh / "TxtSense.exe")
        retained = parent / "QMF"
        (retained / "data").mkdir(parents=True)
        (retained / "data" / "saved_terms.db").touch()
        self.assertEqual(setup_destination(retained), retained)

    def test_upgrade_refreshes_only_stock_restart_note(self):
        from src.config import CONFIG_RESTART_NOTE
        from src.updates import upgrade

        old = "After saving edits, choose Exit from the Quick Meaning Finder tray menu and relaunch the app."
        for note, expected in ((old, CONFIG_RESTART_NOTE), ("custom", "custom")):
            self.config.write_text(json.dumps({"_note": note, "custom": "keep"}))
            upgrade(self.source, self.root)
            updated = json.loads(self.config.read_text())
            self.assertEqual(updated["_note"], expected)
            self.assertEqual(updated["custom"], "keep")

    def test_cleanup_checks_shortcut_label_and_target(self):
        from src.install_location import remove_desktop_shortcuts

        names = ("Quick Meaning Finder (2).lnk", "TxtSense.lnk", "TxtSense (3).lnk", "My shortcut.lnk")
        links = [self.root / name for name in names]
        for link in links:
            link.touch()
        with patch("comtypes.client.CreateObject") as create:
            shell = create.return_value
            shell.SpecialFolders.Item.return_value = str(self.root)
            from unittest.mock import Mock
            shell.CreateShortcut.side_effect = lambda path: Mock(
                TargetPath=str(self.source if Path(path) == links[2] else self.app))
            remove_desktop_shortcuts(self.app)
        self.assertEqual([link.exists() for link in links], [False, False, True, True])

    def test_app_status_aliases(self):
        from src.llm_client import app_status_reply

        for alias in ("TxtSense", "TXTSENSE", "QMF", "Quick Meaning Finder"):
            self.assertEqual(app_status_reply(f"Will {alias} support Wikipedia?"),
                             "TxtSense currently offers local explanations. Wikipedia lookup is unavailable.")
        self.assertIsNone(app_status_reply("Will OtherTxtSense support Wikipedia?"))

    def test_keep_reinstall_and_full_remove(self):
        from src import __version__, first_run, uninstall
        from src.install_location import RETAINED_CONFIG, setup_destination
        from src.saved_terms import SavedTermsStore

        model = self.root / "models" / next(iter(uninstall.MODEL_PRESETS.values()))["filename"]
        model.parent.mkdir()
        model.write_bytes(b"GGUF-managed")
        external = self.root / "outside.gguf"
        external.write_bytes(b"GGUF-external")
        engine = self.root / "runtime" / "llama" / "cpu" / "test.dll"
        engine.parent.mkdir(parents=True)
        engine.touch()
        terms = SavedTermsStore(self.config.with_name("saved_terms.db"))
        terms.save("test", "definition", source="Dictionary")
        entries = terms.list()
        settings = {"installed_version": __version__, "model_path": str(external),
                    "custom": {"keep": True}, "explanation_language": "de"}
        self.config.write_text(json.dumps(settings))
        cache = self.config.with_name("cache.db")
        cache.touch()
        retained = self.root / RETAINED_CONFIG
        uninstall._remove_app_files(self.root, keep_settings=True)
        self.assertFalse(self.app.exists() or self.config.exists() or cache.exists())
        self.assertEqual(json.loads(retained.read_text()), settings)
        self.assertEqual(setup_destination(self.root), self.root)
        self.assertEqual(model.read_bytes(), b"GGUF-managed")
        self.assertTrue(engine.exists())
        self.assertEqual(terms.list(), entries)

        with patch.object(first_run, "remember_install_folder", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                first_run.restore_preferences(self.root)
        self.assertFalse(self.config.exists())
        self.assertEqual(json.loads(retained.read_text()), settings)
        with patch.object(first_run, "remember_install_folder") as remember:
            first_run.restore_preferences(self.root)
            remember.assert_called_once_with(self.root)
        self.assertEqual(json.loads(self.config.read_text()), settings)
        self.assertFalse(retained.exists())
        uninstall._remove_app_files(self.root, keep_settings=False)
        self.assertFalse(self.config.exists() or model.exists() or engine.exists())
        self.assertEqual(external.read_bytes(), b"GGUF-external")
        self.assertEqual(terms.list(), entries)

    def test_retained_settings_are_never_overwritten_or_downgraded(self):
        from src.first_run import restore_preferences
        from src.install_location import RETAINED_CONFIG, setup_destination
        from src.uninstall import _remove_app_files

        retained = self.root / RETAINED_CONFIG
        retained.write_text('{"installed_version":"99.0.0"}')
        with self.assertRaises(FileExistsError):
            _remove_app_files(self.root, keep_settings=True)
        self.assertTrue(self.app.exists() and self.config.exists())
        self.config.unlink()
        self.assertEqual(setup_destination(self.root), self.root)
        for contents in ('{"installed_version":"99.0.0"}', '[]', 'bad json'):
            retained.write_text(contents)
            with self.assertRaises(ValueError):
                restore_preferences(self.root)
            self.assertFalse(self.config.exists())
            self.assertEqual(retained.read_text(), contents)

    def test_cancel_keep_prompt_leaves_installation_running(self):
        from src import uninstall
        with patch.object(uninstall, "installed_folder", return_value=self.root), \
                patch.object(sys, "executable", str(self.uninstall)), \
                patch.object(uninstall, "_message", side_effect=[6, 2]), \
                patch.object(uninstall, "SingleInstanceLock") as lock:
            self.assertEqual(uninstall.main(), 0)
            lock.assert_not_called()
        self.assertTrue(self.app.exists() and self.config.exists())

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
