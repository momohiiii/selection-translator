"""Verify startup behavior, settings persistence, and the translation window."""

import importlib.util
from importlib.machinery import SourceFileLoader
from pathlib import Path
import tempfile
import threading
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


entry = Path(__file__).resolve().parents[1] / "translator.pyw"
loader = SourceFileLoader("selection_translator_test", str(entry))
module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(module)


class PreferencesTests(unittest.TestCase):
    def test_saved_key_is_encrypted_and_preferences_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Path(directory) / "settings.json"
            with patch.object(module, "LOCAL_SETTINGS", settings):
                before = {"auto": False, "target": "日本語", "key": "only-a-fake-test-key"}
                module.save_preferences(before)
                self.assertNotIn(before["key"], settings.read_text(encoding="utf-8"))
                self.assertEqual(module.read_preferences(), before)
                after = {"auto": True, "target": "English", "key": ""}
                module.save_preferences(after)
                self.assertEqual(module.read_preferences(), after)

    def test_corrupt_settings_fall_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Path(directory) / "settings.json"
            settings.write_text("[broken config", encoding="utf-8")
            with patch.object(module, "LOCAL_SETTINGS", settings):
                self.assertEqual(module.read_preferences(), {
                    "auto": True, "target": module.AUTOMATIC_DIRECTION, "key": "",
                })


class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.desktop = SimpleNamespace(tray_ready=True, window=1, hook=1, hotkey=True, close=Mock())
        self.root = tk.Tk()
        self.root.withdraw()
        module.configure_styles(self.root)
        self.addCleanup(self.destroy_root)
        self.start_patch(module.win, "DesktopInput", return_value=self.desktop)
        self.start_patch(module, "environment_key", return_value="")
        self.start_patch(module.login_startup, "is_enabled", return_value=False)
        self.preferences = {"auto": True, "target": module.AUTOMATIC_DIRECTION, "key": ""}
        self.start_patch(module, "read_preferences", return_value=self.preferences)

    def start_patch(self, owner, field, **options):
        replacement = patch.object(owner, field, **options)
        self.addCleanup(replacement.stop)
        return replacement.start()

    def destroy_root(self):
        try:
            for callback in self.root.tk.splitlist(self.root.tk.call("after", "info")):
                self.root.after_cancel(callback)
            self.root.destroy()
        except tk.TclError:
            pass

    def test_logon_is_silent_even_if_tray_or_key_is_unavailable(self):
        self.desktop.tray_ready = False
        app = module.TranslatorApp(self.root, startup=True)
        self.root.update()
        self.assertIsNone(app.settings)
        self.assertFalse(app.popup.window.winfo_viewable())

    def test_manual_first_run_opens_settings(self):
        app = module.TranslatorApp(self.root)
        self.root.update()
        self.assertTrue(app.settings.winfo_viewable())
        key_entry = next(widget for widget in app.settings.winfo_children()[0].winfo_children()
                         if widget.winfo_class() == "TEntry")
        self.assertEqual(key_entry.get(), "")

    def test_logon_keeps_saved_auto_translation_enabled(self):
        self.preferences["key"] = "fake-key"
        app = module.TranslatorApp(self.root, startup=True)
        self.root.update()
        self.assertTrue(self.desktop.auto)
        self.assertIsNone(app.settings)
        self.assertFalse(app.popup.window.winfo_viewable())

    def test_duplicate_logon_does_not_send_open_settings_message(self):
        self.start_patch(module.tk, "Tk", return_value=self.root)
        self.start_patch(module.win, "create_mutex", return_value=1)
        self.start_patch(module.win.C, "get_last_error", return_value=183)
        self.start_patch(module.win, "close_handle")
        self.start_patch(module.win, "find_window", return_value=123)
        post = self.start_patch(module.win, "post_message")
        module.main(startup=True)
        post.assert_not_called()

    def test_popup_displays_result_and_copy_sends_only_the_translation(self):
        self.preferences["key"] = "fake-key"
        app = module.TranslatorApp(self.root)
        copy = self.start_patch(module.win, "copy_text", return_value=True)
        app.popup.show(module.win.cursor_position(), "正在连接")
        for text in ("示例", "译文。"):
            app.popup.append(text)
        app.popup.finish()
        self.assertEqual(app.popup.body.get("1.0", "end-1c"), "示例译文。")
        self.assertFalse(app.popup.copy.instate(["disabled"]))
        app.popup.copy.invoke()
        copy.assert_called_once_with(1, "示例译文。")
        self.assertEqual(app.popup.status.cget("text"), "已复制")

    def test_popup_uses_neutral_title_and_grows_only_for_long_translations(self):
        self.preferences["key"] = "fake-key"
        app = module.TranslatorApp(self.root)
        point = module.win.cursor_position()
        app.popup.show(point, "正在翻译…")
        app.popup.append("一行简短译文。")
        app.popup.finish()
        self.root.update()
        short_height = app.popup.window.winfo_height()
        self.assertEqual(app.popup.title.cget("text"), "译文")
        self.assertEqual(app.popup.status.cget("text"), "")
        self.assertFalse(app.popup.scroll.winfo_ismapped())

        app.popup.show(point, "正在翻译…")
        app.popup.append("\n".join(f"第 {line} 行" for line in range(16)))
        app.popup.finish()
        self.root.update()
        self.assertGreater(app.popup.window.winfo_height(), short_height)
        self.assertTrue(app.popup.scroll.winfo_ismapped())
        self.assertEqual(app.popup.body.cget("height"), app.popup.MAX_LINES)

    def test_save_settings_updates_windows_logon_when_requested(self):
        self.preferences["key"] = "fake-key"
        app = module.TranslatorApp(self.root)
        save = self.start_patch(module, "save_preferences")
        logon = self.start_patch(module.login_startup, "set_enabled")
        app.open_settings()
        self.root.update()
        content = app.settings.winfo_children()[0]
        next(widget for widget in content.winfo_children()
             if widget.winfo_class() == "TCheckbutton" and "Windows" in widget.cget("text")).invoke()
        next(button for button in content.winfo_children()[-1].winfo_children()
             if button.cget("text") == "保存").invoke()
        save.assert_called_once_with(self.preferences)
        logon.assert_called_once_with(True, module.__file__)

    def test_saving_preferences_does_not_retarget_an_enabled_logon_task(self):
        self.preferences["key"] = "fake-key"
        module.login_startup.is_enabled.return_value = True
        app = module.TranslatorApp(self.root)
        save = self.start_patch(module, "save_preferences")
        logon = self.start_patch(module.login_startup, "set_enabled")
        app.open_settings()
        self.root.update()
        content = app.settings.winfo_children()[0]
        buttons = content.winfo_children()[-1].winfo_children()
        next(button for button in buttons if button.cget("text") == "保存").invoke()
        save.assert_called_once_with(self.preferences)
        logon.assert_not_called()

    def test_chinese_popup_finishes_english_clock_times_before_enabling_copy(self):
        self.preferences["key"] = "fake-key"
        app = module.TranslatorApp(self.root)
        for source, pieces in (
            ("The train leaves at nine on Monday.", ("火车周一 ", "nine", " 点出发。")),
            ("The train leaves at nine o’clock on Monday.", ("火车周一 ", "nine o'", "clock 出发。")),
        ):
            with self.subTest(source=source):
                app.popup.show(module.win.cursor_position(), "正在连接")
                with patch.object(module.deepseek, "translate", return_value=iter(pieces)):
                    app.request_translation(app.generation, "fake-key", module.AUTOMATIC_DIRECTION,
                                            source, threading.Event())
                app.drain_events()
                self.assertEqual(app.popup.body.get("1.0", "end-1c"), "火车周一九点出发。")
                self.assertFalse(app.popup.copy.instate(["disabled"]))

    def test_popup_leaves_non_chinese_targets_and_quoted_labels_alone(self):
        self.preferences["key"] = "fake-key"
        app = module.TranslatorApp(self.root)
        for target, text in (
            ("English", "The train leaves at nine o'clock."),
            ("简体中文", "请保留标签 `nine o'clock`。"),
        ):
            with self.subTest(target=target):
                app.popup.show(module.win.cursor_position(), "正在连接")
                with patch.object(module.deepseek, "translate", return_value=iter((text,))):
                    app.request_translation(app.generation, "fake-key", target, text, threading.Event())
                app.drain_events()
                self.assertEqual(app.popup.body.get("1.0", "end-1c"), text)

    def test_manual_no_selection_explains_how_to_retry(self):
        self.preferences["key"] = "fake-key"
        app = module.TranslatorApp(self.root)
        self.start_patch(module.win, "foreground_window", return_value=11)
        app.selected(app.generation, 11, module.win.cursor_position(), False, None)
        self.assertIn("没有读取到选中的文字", app.popup.body.get("1.0", "end-1c"))
        self.assertTrue(app.popup.copy.instate(["disabled"]))

    def test_auto_capture_drops_stale_selection_and_guards_length(self):
        self.preferences["key"] = "fake-key"
        app = module.TranslatorApp(self.root)
        translate = self.start_patch(app, "request_translation")
        self.start_patch(module.win, "foreground_window", return_value=11)
        app.selected(app.generation - 1, 11, module.win.cursor_position(), True, "stale")
        self.assertFalse(app.popup.window.winfo_viewable())
        app.selected(app.generation, 11, module.win.cursor_position(), True, "文" * 6001)
        self.assertIn("超", app.popup.body.get("1.0", "end-1c"))
        translate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
