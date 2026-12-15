"""Win32 integration for the tray, input triggers, clipboard, and local key storage."""

import ctypes as C
from ctypes import wintypes as W
import time


user32 = C.WinDLL("user32", use_last_error=True)
kernel32 = C.WinDLL("kernel32", use_last_error=True)
shell32 = C.WinDLL("shell32", use_last_error=True)
gdi32 = C.WinDLL("gdi32", use_last_error=True)
ole32 = C.OleDLL("ole32")
crypt32 = C.WinDLL("crypt32", use_last_error=True)
LRESULT = C.c_ssize_t
WNDPROC = C.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
HOOKPROC = C.WINFUNCTYPE(LRESULT, C.c_int, W.WPARAM, W.LPARAM)
LLMHF_LOWER_IL_INJECTED = 0x02


def bind(dll, name, result, *arguments):
    function = getattr(dll, name)
    function.restype = result
    function.argtypes = arguments
    return function


class WindowClass(C.Structure):
    _fields_ = [
        ("style", W.UINT), ("procedure", WNDPROC), ("class_extra", C.c_int),
        ("window_extra", C.c_int), ("instance", W.HINSTANCE), ("icon", W.HICON),
        ("cursor", W.HANDLE), ("background", W.HBRUSH), ("menu", W.LPCWSTR),
        ("name", W.LPCWSTR),
    ]


class TrayData(C.Structure):
    _fields_ = [
        ("size", W.DWORD), ("window", W.HWND), ("id", W.UINT), ("flags", W.UINT),
        ("callback", W.UINT), ("icon", W.HICON), ("tip", W.WCHAR * 128),
        ("state", W.DWORD), ("state_mask", W.DWORD), ("info", W.WCHAR * 256),
        ("version", W.UINT), ("title", W.WCHAR * 64), ("info_flags", W.DWORD),
        ("guid", C.c_byte * 16), ("balloon_icon", W.HICON),
    ]


class MouseEvent(C.Structure):
    _fields_ = [
        ("point", W.POINT), ("data", W.DWORD), ("flags", W.DWORD),
        ("time", W.DWORD), ("extra", W.WPARAM),
    ]


class KeyInput(C.Structure):
    _fields_ = [
        ("key", W.WORD), ("scan", W.WORD), ("flags", W.DWORD),
        ("time", W.DWORD), ("extra", W.WPARAM),
    ]


class MouseInput(C.Structure):
    _fields_ = [
        ("x", W.LONG), ("y", W.LONG), ("data", W.DWORD),
        ("flags", W.DWORD), ("time", W.DWORD), ("extra", W.WPARAM),
    ]


class InputData(C.Union):
    _fields_ = [("key", KeyInput), ("mouse", MouseInput)]


class Input(C.Structure):
    _fields_ = [("type", W.DWORD), ("data", InputData)]


class MonitorInfo(C.Structure):
    _fields_ = [("size", W.DWORD), ("monitor", W.RECT), ("work", W.RECT), ("flags", W.DWORD)]


class Blob(C.Structure):
    _fields_ = [("size", W.DWORD), ("data", C.c_void_p)]


foreground_window = bind(user32, "GetForegroundWindow", W.HWND)
find_window = bind(user32, "FindWindowW", W.HWND, W.LPCWSTR, W.LPCWSTR)
set_foreground = bind(user32, "SetForegroundWindow", W.BOOL, W.HWND)
get_pid = bind(user32, "GetWindowThreadProcessId", W.DWORD, W.HWND, C.POINTER(W.DWORD))
get_cursor = bind(user32, "GetCursorPos", W.BOOL, C.POINTER(W.POINT))
get_ancestor = bind(user32, "GetAncestor", W.HWND, W.HWND, W.UINT)
get_style = bind(user32, "GetWindowLongW", W.LONG, W.HWND, C.c_int)
set_style = bind(user32, "SetWindowLongW", W.LONG, W.HWND, C.c_int, W.LONG)
set_position = bind(user32, "SetWindowPos", W.BOOL, W.HWND, W.HWND, C.c_int, C.c_int, C.c_int, C.c_int, W.UINT)
set_region = bind(user32, "SetWindowRgn", C.c_int, W.HWND, W.HANDLE, W.BOOL)
make_rounded_region = bind(gdi32, "CreateRoundRectRgn", W.HANDLE, *([C.c_int] * 6))
delete_gdi_object = bind(gdi32, "DeleteObject", W.BOOL, W.HANDLE)
get_monitor = bind(user32, "MonitorFromPoint", W.HANDLE, W.POINT, W.DWORD)
get_monitor_info = bind(user32, "GetMonitorInfoW", W.BOOL, W.HANDLE, C.POINTER(MonitorInfo))
get_module = bind(kernel32, "GetModuleHandleW", W.HMODULE, W.LPCWSTR)
register_class = bind(user32, "RegisterClassW", W.ATOM, C.POINTER(WindowClass))
create_window = bind(user32, "CreateWindowExW", W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD,
                     C.c_int, C.c_int, C.c_int, C.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID)
destroy_window = bind(user32, "DestroyWindow", W.BOOL, W.HWND)
default_proc = bind(user32, "DefWindowProcW", LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
register_hotkey = bind(user32, "RegisterHotKey", W.BOOL, W.HWND, C.c_int, W.UINT, W.UINT)
unregister_hotkey = bind(user32, "UnregisterHotKey", W.BOOL, W.HWND, C.c_int)
register_message = bind(user32, "RegisterWindowMessageW", W.UINT, W.LPCWSTR)
set_hook = bind(user32, "SetWindowsHookExW", W.HANDLE, C.c_int, HOOKPROC, W.HINSTANCE, W.DWORD)
next_hook = bind(user32, "CallNextHookEx", LRESULT, W.HANDLE, C.c_int, W.WPARAM, W.LPARAM)
unhook = bind(user32, "UnhookWindowsHookEx", W.BOOL, W.HANDLE)
get_double_click_time = bind(user32, "GetDoubleClickTime", W.UINT)
load_icon = bind(user32, "LoadIconW", W.HICON, W.HINSTANCE, C.c_void_p)
notify_icon = bind(shell32, "Shell_NotifyIconW", W.BOOL, W.DWORD, C.POINTER(TrayData))
create_menu = bind(user32, "CreatePopupMenu", W.HMENU)
append_menu = bind(user32, "AppendMenuW", W.BOOL, W.HMENU, W.UINT, W.WPARAM, W.LPCWSTR)
track_menu = bind(user32, "TrackPopupMenu", W.BOOL, W.HMENU, W.UINT, C.c_int, C.c_int, C.c_int, W.HWND, W.LPVOID)
destroy_menu = bind(user32, "DestroyMenu", W.BOOL, W.HMENU)
post_message = bind(user32, "PostMessageW", W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
async_key = bind(user32, "GetAsyncKeyState", W.SHORT, C.c_int)
send_input = bind(user32, "SendInput", W.UINT, W.UINT, C.POINTER(Input), C.c_int)
clipboard_sequence = bind(user32, "GetClipboardSequenceNumber", W.DWORD)
clipboard_owner = bind(user32, "GetClipboardOwner", W.HWND)
clipboard_format_count = bind(user32, "CountClipboardFormats", C.c_int)
open_clipboard = bind(user32, "OpenClipboard", W.BOOL, W.HWND)
close_clipboard = bind(user32, "CloseClipboard", W.BOOL)
empty_clipboard = bind(user32, "EmptyClipboard", W.BOOL)
get_clipboard = bind(user32, "GetClipboardData", W.HANDLE, W.UINT)
set_clipboard = bind(user32, "SetClipboardData", W.HANDLE, W.UINT, W.HANDLE)
global_alloc = bind(kernel32, "GlobalAlloc", W.HANDLE, W.UINT, C.c_size_t)
global_size = bind(kernel32, "GlobalSize", C.c_size_t, W.HANDLE)
global_lock = bind(kernel32, "GlobalLock", C.c_void_p, W.HANDLE)
global_unlock = bind(kernel32, "GlobalUnlock", W.BOOL, W.HANDLE)
global_free = bind(kernel32, "GlobalFree", W.HANDLE, W.HANDLE)
local_free = bind(kernel32, "LocalFree", W.HANDLE, W.HANDLE)
create_mutex = bind(kernel32, "CreateMutexW", W.HANDLE, W.LPVOID, W.BOOL, W.LPCWSTR)
close_handle = bind(kernel32, "CloseHandle", W.BOOL, W.HANDLE)
protect_data = bind(crypt32, "CryptProtectData", W.BOOL, C.POINTER(Blob), W.LPCWSTR,
                    C.POINTER(Blob), W.LPVOID, W.LPVOID, W.DWORD, C.POINTER(Blob))
unprotect_data = bind(crypt32, "CryptUnprotectData", W.BOOL, C.POINTER(Blob), W.LPVOID,
                      C.POINTER(Blob), W.LPVOID, W.LPVOID, W.DWORD, C.POINTER(Blob))


def process_id(window):
    if not window:
        return 0
    result = W.DWORD()
    get_pid(window, C.byref(result))
    return result.value


def cursor_position():
    point = W.POINT()
    get_cursor(C.byref(point))
    return point.x, point.y


def work_area(point):
    info = MonitorInfo(size=C.sizeof(MonitorInfo))
    monitor = get_monitor(W.POINT(*point), 2)
    get_monitor_info(monitor, C.byref(info))
    return info.work


def set_dpi_awareness():
    if hasattr(user32, "SetProcessDpiAwarenessContext"):
        set_context = bind(user32, "SetProcessDpiAwarenessContext", W.BOOL, W.HANDLE)
        set_context(C.c_void_p(-4))


def round_window(window, width, height, radius):
    region = make_rounded_region(0, 0, width + 1, height + 1, radius * 2, radius * 2)
    if region and not set_region(window, region, True):
        delete_gdi_object(region)


def secure_key(value, encrypt):
    buffer = C.create_string_buffer(value)
    source = Blob(len(value), C.cast(buffer, C.c_void_p))
    result = Blob()
    operation = protect_data if encrypt else unprotect_data
    if not operation(C.byref(source), None, None, None, None, 1, C.byref(result)):
        raise C.WinError(C.get_last_error())
    try:
        return C.string_at(result.data, result.size)
    finally:
        local_free(result.data)


class DesktopInput:
    TRAY_MESSAGE = 0x8001
    SHOW_SETTINGS_MESSAGE = 0x8002
    CLASS_NAME = "DeepSeekSelectionTranslator"

    def __init__(self, events, app_name):
        self.events = events
        self.auto = True
        self.down = None
        self.last_click = None
        self.hook = None
        self.window_proc = WNDPROC(self.on_window_message)
        self.mouse_proc = HOOKPROC(self.on_mouse)
        instance = get_module(None)
        name = self.CLASS_NAME
        window_class = WindowClass(procedure=self.window_proc, instance=instance, name=name)
        if not register_class(C.byref(window_class)):
            raise C.WinError(C.get_last_error())
        self.taskbar_message = register_message("TaskbarCreated")
        self.window = create_window(0, name, name, 0, 0, 0, 0, 0, None, None, instance, None)
        if not self.window:
            raise C.WinError(C.get_last_error())
        self.tray_data = TrayData(
            size=C.sizeof(TrayData), window=self.window, id=1, flags=7,
            callback=self.TRAY_MESSAGE, icon=load_icon(None, 32516), tip=app_name,
        )
        self.tray_ready = bool(notify_icon(0, C.byref(self.tray_data)))
        self.hotkey = bool(register_hotkey(self.window, 1, 0x4000 | 0x0001 | 0x0004, ord("T")))
        self.hook = set_hook(14, self.mouse_proc, instance, 0)

    def on_window_message(self, window, message, key, value):
        if message == 0x0312 and key == 1:
            point = cursor_position()
            self.events.put(("capture", foreground_window(), point, point, False))
            return 0
        if message == self.TRAY_MESSAGE:
            if value == 0x0203:
                self.events.put(("settings",))
            elif value == 0x0205:
                self.events.put(("tray",))
            return 0
        if message == self.SHOW_SETTINGS_MESSAGE:
            self.events.put(("settings",))
            return 0
        if message == self.taskbar_message and hasattr(self, "tray_data"):
            self.tray_ready = bool(notify_icon(0, C.byref(self.tray_data)))
        return default_proc(window, message, key, value)

    def on_mouse(self, code, message, data):
        if code >= 0 and message in (0x0201, 0x0202):
            event = C.cast(data, C.POINTER(MouseEvent)).contents
            # Accept simulated drags from accessibility tools in the same Windows session.
            if event.flags & LLMHF_LOWER_IL_INJECTED:
                return next_hook(self.hook, code, message, data)
            point = event.point.x, event.point.y
            if message == 0x0201:
                self.down = point
                self.events.put(("click", point))
            elif self.down is not None:
                start, self.down = self.down, None
                dragged = distance(start, point) >= 5
                double_click = False
                if not dragged and self.last_click is not None:
                    old_point, old_time = self.last_click
                    double_click = distance(old_point, point) <= 4 and (
                        (event.time - old_time) & 0xFFFFFFFF
                    ) <= get_double_click_time()
                self.last_click = None if dragged or double_click else (point, event.time)
                if self.auto and (dragged or double_click):
                    self.events.put(("capture", foreground_window(), start, point, True))
        return next_hook(self.hook, code, message, data)

    def menu(self):
        x, y = cursor_position()
        menu = create_menu()
        if not menu:
            return
        try:
            append_menu(menu, 0, 1, "设置…")
            auto_flags = (8 if self.auto else 0) | (0 if self.hook else 1)
            append_menu(menu, auto_flags, 2, "选中后自动翻译")
            append_menu(menu, 0x800, 0, None)
            append_menu(menu, 0, 3, "退出")
            set_foreground(self.window)
            chosen = track_menu(menu, 0x0102, x, y, 0, self.window, None)
            post_message(self.window, 0, 0, 0)
        finally:
            destroy_menu(menu)
        action = {1: "settings", 2: "toggle", 3: "exit"}.get(chosen)
        if action:
            self.events.put((action,))

    def close(self):
        if self.hook:
            unhook(self.hook)
        if self.hotkey:
            unregister_hotkey(self.window, 1)
        notify_icon(2, C.byref(self.tray_data))
        destroy_window(self.window)


def distance(left, right):
    return max(abs(left[0] - right[0]), abs(left[1] - right[1]))


def send_copy():
    keys = (Input * 4)()
    for item, (key, flags) in zip(keys, ((0x11, 0), (0x43, 0), (0x43, 2), (0x11, 2))):
        item.type = 1
        item.data.key = KeyInput(key=key, flags=flags)
    return send_input(len(keys), keys, C.sizeof(Input)) == len(keys)


def clipboard_text(window):
    if not open_clipboard(window):
        return None, None
    try:
        memory = get_clipboard(13)  # CF_UNICODETEXT
        if not memory:
            return None, clipboard_sequence()
        size = min(global_size(memory), 2 * 6002)
        pointer = global_lock(memory)
        if not pointer:
            return None, clipboard_sequence()
        try:
            value = C.string_at(pointer, size).decode("utf-16-le", errors="replace").split("\0", 1)[0]
            return value, clipboard_sequence()
        finally:
            global_unlock(memory)
    finally:
        close_clipboard()


def copy_text(window, text):
    data = (text + "\0").encode("utf-16-le")
    memory = global_alloc(2, len(data))  # GMEM_MOVEABLE
    if not memory:
        return False
    try:
        pointer = global_lock(memory)
        if not pointer:
            return False
        C.memmove(pointer, data, len(data))
        global_unlock(memory)
        if not open_clipboard(window):
            return False
        try:
            if not empty_clipboard() or not set_clipboard(13, memory):
                return False
            memory = None  # The clipboard now owns the allocation.
            return True
        finally:
            close_clipboard()
    finally:
        if memory:
            global_free(memory)


def release_unknown(pointer):
    if pointer:
        table = C.cast(pointer, C.POINTER(C.POINTER(C.c_void_p)))[0]
        C.WINFUNCTYPE(W.ULONG, C.c_void_p)(table[2])(pointer)  # IUnknown::Release


def copy_selection(source, receiver):
    """Use Ctrl+C only for the explicit hotkey and restore the prior OLE data object."""
    ole32.OleInitialize(None)
    previous = C.c_void_p()
    modified = None
    try:
        until = time.monotonic() + 0.8
        while any(async_key(key) & 0x8000 for key in (0x10, 0x11, 0x12, 0x54, 0x5B, 0x5C)):
            if foreground_window() != source or time.monotonic() >= until:
                return None
            time.sleep(0.015)
        if foreground_window() != source:
            return None
        before = clipboard_sequence()
        try:
            ole32.OleGetClipboard(C.byref(previous))
        except OSError:
            if clipboard_format_count():
                return None
        if clipboard_sequence() != before or not send_copy():
            return None
        until = time.monotonic() + 0.55
        while foreground_window() == source and time.monotonic() < until:
            sequence = clipboard_sequence()
            if sequence != before:
                owner = process_id(clipboard_owner())
                if owner and owner != process_id(source):
                    return None
                text, read_sequence = clipboard_text(receiver)
                if read_sequence is not None:
                    modified = read_sequence
                if text and text.strip():
                    return text
            time.sleep(0.02)
        return None
    finally:
        try:
            if modified is not None and clipboard_sequence() == modified:
                ole32.OleSetClipboard(previous)
                if previous:
                    ole32.OleFlushClipboard()
        finally:
            release_unknown(previous)
            ole32.OleUninitialize()
