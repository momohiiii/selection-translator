"""Windows desktop entry point for DeepSeek selection translation."""

import base64
import json
import os
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

import deepseek_service as deepseek
import login_startup
import ui_automation
from popup import ACCENT, FONT, MUTED, PAPER, TranslationPopup, configure_styles
import windows_desktop as win


APP_NAME = "划词即译"
LOCAL_SETTINGS = Path(os.environ["LOCALAPPDATA"]) / "DeepSeekSelectionTranslator" / "settings.json"
AUTOMATIC_DIRECTION = deepseek.AUTOMATIC_DIRECTION
MAX_SELECTION_LENGTH = ui_automation.MAX_TEXT_LENGTH


class SelectionReader:
    def __init__(self):
        self.lock = threading.Lock()

    def read(self, pid, start, end, automatic):
        if not self.lock.acquire(blocking=False):
            return None
        result = queue.Queue(maxsize=1)

        def read_on_mta():
            try:
                result.put(ui_automation.read_selection(pid, start, end, automatic))
            except OSError:
                result.put(None)
            finally:
                self.lock.release()

        threading.Thread(target=read_on_mta, daemon=True).start()
        try:
            return result.get(timeout=1.1 if automatic else 0.45)
        except queue.Empty:
            return None


def read_preferences():
    default = {"auto": True, "target": AUTOMATIC_DIRECTION, "key": ""}
    try:
        data = json.loads(LOCAL_SETTINGS.read_text(encoding="utf-8"))
        default["target"] = data["target"] if data.get("target") in deepseek.TARGETS else AUTOMATIC_DIRECTION
        default["auto"] = bool(data.get("auto", True))
        if data.get("encrypted_key"):
            encrypted = base64.b64decode(data["encrypted_key"], validate=True)
            default["key"] = win.secure_key(encrypted, encrypt=False).decode("utf-8")
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        pass
    return default


def save_preferences(preferences):
    key = preferences["key"]
    data = {"auto": preferences["auto"], "target": preferences["target"]}
    if key:
        data["encrypted_key"] = base64.b64encode(win.secure_key(key.encode("utf-8"), encrypt=True)).decode("ascii")
    LOCAL_SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    temporary = LOCAL_SETTINGS.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, LOCAL_SETTINGS)


def environment_key():
    return os.environ.get("DEEPSEEK_API_KEY", "").strip()


class TranslatorApp:
    def __init__(self, root, startup=False):
        self.root = root
        self.events = queue.SimpleQueue()
        self.desktop = win.DesktopInput(self.events, APP_NAME)
        self.reader = SelectionReader()
        self.copy_lock = threading.Lock()
        self.preferences = read_preferences()
        self.desktop.auto = self.preferences["auto"] and bool(self.key())
        self.settings = None
        self.popup = TranslationPopup(self)
        self.generation = 0
        self.cancelled = threading.Event()
        self.pending = None
        self.alive = True
        self.root.after(18, self.drain_events)
        if not startup and (not self.key() or not self.desktop.tray_ready):
            self.root.after_idle(self.open_settings)

    def key(self):
        return self.preferences["key"] or environment_key()

    def drain_events(self):
        if not self.alive:
            return
        for _ in range(150):
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            kind, *args = event
            if kind == "click":
                if not self.popup.contains(args[0]):
                    self.dismiss()
            elif kind == "capture":
                self.capture(*args)
            elif kind == "selected":
                self.selected(*args)
            elif kind in ("chunk", "finish"):
                if args[0] == self.generation:
                    if kind == "chunk":
                        self.popup.append(args[1])
                    else:
                        self.popup.finish(args[1], args[2])
            elif kind == "settings":
                self.open_settings()
            elif kind == "tray":
                self.desktop.menu()
            elif kind == "toggle":
                self.toggle_auto()
            elif kind == "exit":
                self.exit()
                return
        self.root.after(18, self.drain_events)

    def dismiss(self):
        self.generation += 1
        self.cancelled.set()
        if self.pending is not None:
            self.root.after_cancel(self.pending)
            self.pending = None
        if self.popup.window.winfo_viewable():
            self.popup.hide()

    def capture(self, window, start, end, automatic):
        pid = win.process_id(window)
        if self.settings or not pid or pid == os.getpid() or self.popup.contains(start):
            return
        if automatic and not self.desktop.auto:
            return
        if not self.key():
            self.open_settings()
            return
        self.dismiss()
        generation = self.generation

        def read():
            self.pending = None
            if generation != self.generation or win.foreground_window() != window:
                return
            threading.Thread(
                target=self.read_selection, args=(generation, window, pid, start, end, automatic), daemon=True,
            ).start()

        self.pending = self.root.after(115 if automatic else 1, read)

    def read_selection(self, generation, window, pid, start, end, automatic):
        text = self.reader.read(pid, start, end, automatic)
        if text is None and not automatic and generation == self.generation:
            if self.copy_lock.acquire(blocking=False):
                try:
                    text = win.copy_selection(window, self.desktop.window)
                except OSError:
                    pass
                finally:
                    self.copy_lock.release()
        self.events.put(("selected", generation, window, end, automatic, text))

    def selected(self, generation, window, point, automatic, text):
        if self.settings or generation != self.generation or win.foreground_window() != window:
            return
        if not text or not text.strip():
            if not automatic:
                self.popup.show(point, "")
                self.popup.finish("没有读取到选中的文字。请重新选中文本，再按 Alt + Shift + T。")
            return
        if len(text.encode("utf-16-le", errors="surrogatepass")) // 2 > MAX_SELECTION_LENGTH:
            self.popup.show(point, "")
            self.popup.finish("选中的文字超过 6000 字符，请分段翻译。")
            return

        self.cancelled = threading.Event()
        self.popup.show(point, "正在翻译…")
        threading.Thread(
            target=self.request_translation,
            args=(generation, self.key(), self.preferences["target"], text.strip(), self.cancelled),
            daemon=True,
        ).start()

    def request_translation(self, generation, key, target, text, cancelled):
        target = deepseek.resolve_target(target, text)
        error = None
        try:
            for fragment in deepseek.translate(key, target, text, cancelled):
                self.events.put(("chunk", generation, fragment))
        except deepseek.TranslationError as problem:
            error = str(problem)
        except Exception:
            error = "翻译失败，请稍后再试。"
        if not cancelled.is_set():
            self.events.put(("finish", generation, error, target))

    def open_settings(self):
        if self.settings is not None:
            self.settings.deiconify()
            self.settings.lift()
            self.settings.focus_force()
            return
        self.dismiss()
        form = self.settings = tk.Toplevel(self.root, background=PAPER)
        form.title(APP_NAME)
        form.resizable(False, False)
        form.protocol("WM_DELETE_WINDOW", self.close_settings)
        form.bind("<Escape>", lambda event: self.close_settings())
        content = ttk.Frame(form, padding=(23, 17, 23, 16))
        content.grid(sticky="nsew")
        content.columnconfigure(0, weight=1)

        ttk.Label(content, text=APP_NAME, font=(FONT, 17, "bold")).grid(row=0, columnspan=2, sticky="w")
        trigger = "快捷键  Alt + Shift + T" if self.desktop.hotkey else "快捷键 Alt + Shift + T 被占用"
        ttk.Label(content, text=trigger, foreground=MUTED).grid(row=1, columnspan=2, sticky="w", pady=(5, 18))
        ttk.Label(content, text="DeepSeek API Key").grid(row=2, columnspan=2, sticky="w", pady=(0, 4))
        key = tk.StringVar(master=form, value=self.preferences["key"])
        entry = ttk.Entry(content, textvariable=key, show="•", width=38)
        entry.grid(row=3, column=0, sticky="ew", padx=(0, 8))
        reveal = ttk.Button(content, text="显示", width=5)
        reveal.configure(command=lambda: self.reveal_key(entry, reveal))
        reveal.grid(row=3, column=1)

        ttk.Label(content, text="目标语言").grid(row=4, columnspan=2, sticky="w", pady=(13, 4))
        target = tk.StringVar(master=form, value=self.preferences["target"])
        ttk.Combobox(content, values=list(deepseek.TARGETS), textvariable=target, state="readonly").grid(
            row=5, columnspan=2, sticky="ew",
        )
        auto = tk.BooleanVar(master=form, value=self.preferences["auto"] and bool(self.desktop.hook))
        auto_text = "鼠标划选或双击单词后自动翻译" if self.desktop.hook else "鼠标自动翻译不可用"
        checkbox = ttk.Checkbutton(content, text=auto_text, variable=auto)
        checkbox.grid(row=6, columnspan=2, sticky="w", pady=(13, 7))
        if not self.desktop.hook:
            checkbox.state(["disabled"])
        try:
            initial_logon = login_startup.is_enabled()
        except OSError:
            initial_logon = None
        logon = tk.BooleanVar(master=form, value=bool(initial_logon))
        logon_toggle = ttk.Checkbutton(content, text="登录 Windows 后自动启动", variable=logon)
        logon_toggle.grid(row=7, columnspan=2, sticky="w", pady=(0, 8))
        if initial_logon is None:
            logon_toggle.state(["disabled"])
        note = "触发翻译时，选中文字会发送给 DeepSeek。"
        if environment_key():
            note += " 已检测到环境变量中的 Key。"
        if initial_logon is None:
            note += " 当前无法读取登录自启状态。"
        feedback = ttk.Label(content, text=note, foreground=MUTED, wraplength=375)
        feedback.grid(row=8, columnspan=2, sticky="w", pady=(1, 10))

        actions = ttk.Frame(content)
        actions.grid(row=9, columnspan=2, sticky="ew")
        ttk.Button(actions, text="退出程序", command=self.exit).pack(side="left")

        def save():
            desired_logon = logon.get()
            changed = initial_logon is not None and desired_logon != initial_logon
            self.save_settings(key.get(), target.get(), auto.get(),
                               desired_logon if changed else None, entry, feedback)

        ttk.Button(actions, text="保存", command=save, style="Accent.TButton").pack(side="right")
        ttk.Button(actions, text="取消", command=self.close_settings).pack(side="right", padx=(0, 8))
        form.bind("<Return>", lambda event: save())
        form.update_idletasks()
        work = win.work_area(win.cursor_position())
        x = work.left + (work.right - work.left - form.winfo_reqwidth()) // 2
        y = work.top + (work.bottom - work.top - form.winfo_reqheight()) // 2
        hwnd = win.get_ancestor(form.winfo_id(), 2) or form.winfo_id()
        win.set_position(hwnd, 0, x, y, 0, 0, 0x0001 | 0x0004)
        form.lift()
        entry.focus_set()

    @staticmethod
    def reveal_key(entry, button):
        hidden = bool(entry.cget("show"))
        entry.configure(show="" if hidden else "•")
        button.configure(text="隐藏" if hidden else "显示")

    def save_settings(self, key, target, automatic, start_on_logon, entry, feedback):
        key = key.strip()
        if not key and not environment_key():
            feedback.configure(text="请输入你的 DeepSeek API Key。", foreground=ACCENT)
            entry.focus_set()
            return
        if any(not 33 <= ord(char) <= 126 for char in key) or len(key) > 512:
            feedback.configure(text="API Key 含有无效字符，请重新粘贴。", foreground=ACCENT)
            entry.focus_set()
            return
        updated = {"key": key, "target": target, "auto": automatic}
        try:
            save_preferences(updated)
        except OSError:
            feedback.configure(text="无法保存本地设置，请检查账户权限后重试。", foreground=ACCENT)
            return
        self.preferences = updated
        self.desktop.auto = automatic
        if start_on_logon is not None:
            try:
                login_startup.set_enabled(start_on_logon, __file__)
            except OSError:
                feedback.configure(text="翻译设置已保存。Windows 登录自启设置更新失败。", foreground=ACCENT)
                return
        self.close_settings()

    def close_settings(self):
        if self.settings is not None:
            self.settings.destroy()
            self.settings = None
        if not self.desktop.tray_ready and not self.desktop.hotkey and not self.desktop.hook:
            self.exit()

    def toggle_auto(self):
        if not self.key():
            self.open_settings()
            return
        updated = dict(self.preferences, auto=not self.desktop.auto)
        try:
            save_preferences(updated)
        except OSError:
            messagebox.showerror(APP_NAME, "无法保存本地设置。", parent=self.root)
            return
        self.preferences = updated
        self.desktop.auto = updated["auto"]

    def exit(self):
        self.alive = False
        self.cancelled.set()
        self.desktop.close()
        self.root.destroy()


def main(startup=False):
    win.set_dpi_awareness()
    root = tk.Tk()
    root.withdraw()
    mutex = win.create_mutex(None, False, "Local\\DeepSeekSelectionTranslator")
    existing = win.C.get_last_error() == 183
    try:
        if existing:
            if not startup:
                window = win.find_window(win.DesktopInput.CLASS_NAME, None)
                if window:
                    win.post_message(window, win.DesktopInput.SHOW_SETTINGS_MESSAGE, 0, 0)
                else:
                    messagebox.showinfo(APP_NAME, "划词翻译正在启动，可从通知区域打开设置。", parent=root)
            root.destroy()
            return
        configure_styles(root)
        TranslatorApp(root, startup=startup)
        root.mainloop()
    finally:
        if mutex:
            win.close_handle(mutex)


if __name__ == "__main__":
    main(startup="--startup" in sys.argv[1:])
