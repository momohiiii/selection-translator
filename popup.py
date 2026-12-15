"""Compact, non-activating translation window."""

import tkinter as tk
from tkinter import ttk

import deepseek_service as deepseek
import windows_desktop as win


FONT = "Microsoft YaHei UI"
INK = "#172033"
MUTED = "#647186"
ACCENT = "#2856c9"
PAPER = "#ffffff"
LINE = "#d6deea"


def configure_styles(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=PAPER, foreground=INK, font=(FONT, 10))
    style.configure("TButton", padding=(9, 4))
    style.configure(
        "Accent.TButton", background=ACCENT, foreground=PAPER, bordercolor=ACCENT,
        lightcolor=ACCENT, darkcolor=ACCENT, padding=(12, 5),
    )
    style.map("Accent.TButton", background=[("disabled", "#ecf0f6"), ("active", "#234bb3")],
              bordercolor=[("disabled", "#ecf0f6")], foreground=[("disabled", MUTED)])
    style.configure("Popup.Close.TButton", background=PAPER, foreground=MUTED, borderwidth=0,
                    padding=(5, 0), font=(FONT, 15))
    style.map("Popup.Close.TButton", background=[("active", "#edf2f8")])
    style.layout("Popup.Vertical.TScrollbar", [
        ("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Vertical.Scrollbar.thumb", {"sticky": "nswe", "expand": "1"}),
        ]}),
    ])
    style.configure("Popup.Vertical.TScrollbar", width=8, troughcolor=PAPER, background="#c8d2e0",
                    bordercolor=PAPER, lightcolor="#c8d2e0", darkcolor="#c8d2e0", gripcount=0)
    return style


class TranslationPopup:
    MAX_LINES = 8

    def __init__(self, app):
        self.app = app
        self.anchor = None
        self.reflow_job = None
        self.width = 0
        self.window = tk.Toplevel(app.root, background=LINE, padx=1, pady=1)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.bind("<Escape>", lambda event: app.dismiss())
        self.window.bind("<Control-c>", self.copy_shortcut)

        card = tk.Frame(self.window, background=PAPER, padx=16, pady=10)
        card.pack(fill="both", expand=True)
        card.columnconfigure(0, weight=1)
        card.rowconfigure(2, weight=1)
        self.title = tk.Label(card, text="译文", font=(FONT, 10, "bold"),
                              foreground=MUTED, background=PAPER, padx=0, pady=0)
        self.title.grid(row=0, column=0, sticky="w")
        self.close = ttk.Button(card, text="×", width=3, command=app.dismiss, style="Popup.Close.TButton")
        self.close.grid(row=0, column=1, sticky="e")
        tk.Frame(card, height=1, background="#edf1f6").grid(row=1, columnspan=2, sticky="ew", pady=(6, 9))

        content = tk.Frame(card, background=PAPER)
        content.grid(row=2, columnspan=2, sticky="nsew")
        content.columnconfigure(0, weight=1)
        content.rowconfigure(0, weight=1)
        self.body = tk.Text(
            content, background=PAPER, foreground=INK, relief="flat", borderwidth=0,
            font=(FONT, 11), wrap="word", width=1, height=1, state="disabled", undo=False,
            spacing1=1, spacing3=3, highlightthickness=0, padx=0, pady=0,
            selectbackground="#dbe7ff", selectforeground=INK,
        )
        self.body.grid(row=0, column=0, sticky="nsew")
        self.scroll = ttk.Scrollbar(content, orient="vertical", command=self.body.yview,
                                    style="Popup.Vertical.TScrollbar")
        self.scroll.grid(row=0, column=1, sticky="ns", padx=(9, 0))
        self.scroll.grid_remove()
        self.body.configure(yscrollcommand=self.scroll.set)

        self.status = tk.Label(card, anchor="w", foreground=MUTED, background=PAPER,
                               font=(FONT, 9), padx=0, pady=0)
        self.status.grid(row=3, column=0, sticky="ew", padx=(0, 9), pady=(10, 0))
        self.copy = ttk.Button(card, text="复制译文", command=self.copy_result, style="Accent.TButton")
        self.copy.grid(row=3, column=1, sticky="e", pady=(10, 0))
        self.has_text = False

    def show(self, point, status):
        self.hide()
        self.status.configure(text=status)
        self.copy.state(["disabled"])
        self.has_text = False
        self.anchor = point
        self.work = win.work_area(point)
        scale = float(self.window.tk.call("tk", "scaling")) * 0.75
        self.width = min(round(408 * scale), self.work.right - self.work.left)
        self.radius = max(6, round(12 * scale))
        self.body.configure(height=1)
        self.scroll.grid_remove()
        self.window.geometry(f"{self.width}x{round(140 * scale)}")
        self.window.update_idletasks()
        hwnd = win.get_ancestor(self.window.winfo_id(), 2) or self.window.winfo_id()
        old_style = win.get_style(hwnd, -20)
        win.set_style(hwnd, -20, old_style | 0x08000000)  # WS_EX_NOACTIVATE
        self.window.deiconify()
        self.reflow()
        self.window.after_idle(win.set_style, hwnd, -20, old_style)

    def reflow(self):
        self.reflow_job = None
        if self.anchor is None:
            return
        self.window.update_idletasks()
        counted = self.body.count("1.0", "end-1c", "update", "displaylines")
        lines = 1 + ((counted[0] if isinstance(counted, tuple) else counted) or 0)
        if lines > self.MAX_LINES:
            self.scroll.grid()
        else:
            self.scroll.grid_remove()
        self.body.configure(height=min(lines, self.MAX_LINES))
        self.window.update_idletasks()

        height = min(self.window.winfo_reqheight(), self.work.bottom - self.work.top)
        px, py = self.anchor
        x = max(self.work.left, min(px + 14, self.work.right - self.width))
        below, above = py + 18, py - height - 12
        y = below if below + height <= self.work.bottom else above
        y = max(self.work.top, min(y, self.work.bottom - height))
        hwnd = win.get_ancestor(self.window.winfo_id(), 2) or self.window.winfo_id()
        win.set_position(hwnd, -1, x, y, self.width, height, 0x0010 | 0x0040)
        win.round_window(hwnd, self.width, height, self.radius)

    def contains(self, point):
        if not self.window.winfo_viewable():
            return False
        x, y = self.window.winfo_rootx(), self.window.winfo_rooty()
        return x <= point[0] < x + self.window.winfo_width() and y <= point[1] < y + self.window.winfo_height()

    def update_text(self, text, replace=False):
        self.body.configure(state="normal")
        if replace:
            self.body.replace("1.0", "end-1c", text)
        else:
            self.body.insert("end", text)
        self.body.configure(state="disabled")
        if self.anchor is not None and self.reflow_job is None:
            self.reflow_job = self.window.after_idle(self.reflow)

    def append(self, fragment):
        self.has_text = True
        self.update_text(fragment)

    def finish(self, error=None, target=None):
        if self.has_text:
            if not error and target == "简体中文":
                text = self.body.get("1.0", "end-1c")
                localized = deepseek.localize_clock_times(text)
                if localized != text:
                    self.update_text(localized, replace=True)
            self.status.configure(text=error or "")
            self.copy.state(["!disabled"])
        elif error:
            self.status.configure(text="")
            self.update_text(error, replace=True)

    def copy_shortcut(self, event):
        if not self.body.tag_ranges("sel") and not self.copy.instate(["disabled"]):
            self.copy_result()
            return "break"

    def copy_result(self):
        text = self.body.get("1.0", "end-1c")
        copied = win.copy_text(self.app.desktop.window, text)
        self.status.configure(text="已复制" if copied else "剪贴板忙，请重试")

    def hide(self):
        self.anchor = None
        if self.reflow_job is not None:
            self.window.after_cancel(self.reflow_job)
            self.reflow_job = None
        self.window.withdraw()
        self.body.configure(state="normal")
        self.body.delete("1.0", "end")
        self.body.configure(state="disabled")
