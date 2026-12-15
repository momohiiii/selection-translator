"""Read Windows UI Automation text ranges, without touching the clipboard."""

from contextlib import contextmanager
import ctypes as C
from ctypes import wintypes as W
from uuid import UUID


ole32 = C.OleDLL("ole32")
oleaut32 = C.OleDLL("oleaut32")
Pointer = C.c_void_p
Guid = C.c_ubyte * 16
UI_AUTOMATION_CLASS = Guid.from_buffer_copy(UUID("ff48dba4-60ef-4201-aa87-54103eef594e").bytes_le)
UI_AUTOMATION = Guid.from_buffer_copy(UUID("30cbe57d-d9d0-452a-ab13-7ac5ac4825ee").bytes_le)
TEXT_PATTERN = Guid.from_buffer_copy(UUID("32eba289-3583-42c9-9c59-3b6d9a1e9b6a").bytes_le)
UIA_TEXT_PATTERN_ID = 10014
MAX_TEXT_LENGTH = 6000

# These vtable slots are defined by the Windows SDK's UIAutomationClient.h.
AUTOMATION_FROM_POINT, AUTOMATION_FOCUSED, AUTOMATION_RAW_WALKER = 7, 8, 16
WALKER_PARENT = 3
ELEMENT_PATTERN_AS, ELEMENT_PID, ELEMENT_IS_PASSWORD = 14, 20, 35
PATTERN_SELECTION = 5
ARRAY_LENGTH, ARRAY_ITEM = 3, 4
RANGE_RECTANGLES, RANGE_TEXT = 10, 12

ole32.CoInitializeEx.argtypes = [Pointer, W.DWORD]
ole32.CoCreateInstance.argtypes = [C.POINTER(Guid), Pointer, W.DWORD, C.POINTER(Guid), C.POINTER(Pointer)]
ole32.CoUninitialize.restype = None
oleaut32.SafeArrayGetLBound.argtypes = [Pointer, W.UINT, C.POINTER(W.LONG)]
oleaut32.SafeArrayGetUBound.argtypes = oleaut32.SafeArrayGetLBound.argtypes
oleaut32.SafeArrayAccessData.argtypes = [Pointer, C.POINTER(Pointer)]
oleaut32.SafeArrayUnaccessData.argtypes = [Pointer]
oleaut32.SafeArrayDestroy.argtypes = [Pointer]
oleaut32.SysStringLen.argtypes = [Pointer]
oleaut32.SysStringLen.restype = W.UINT
oleaut32.SysFreeString.argtypes = [Pointer]
oleaut32.SysFreeString.restype = None


def method(instance, index, returns, *types):
    vtable = C.cast(instance, C.POINTER(C.POINTER(Pointer)))[0]
    return C.WINFUNCTYPE(returns, Pointer, *types)(vtable[index])


def query(instance, index, result_type, *arguments):
    result = result_type()
    types = [type(value) for value in arguments]
    call = method(instance, index, W.LONG, *types, C.POINTER(result_type))
    if call(instance, *arguments, C.byref(result)) < 0:
        raise OSError("Windows UI Automation provider returned an error")
    return result


@contextmanager
def release_after(pointer):
    try:
        yield pointer
    finally:
        if pointer:
            method(pointer, 2, W.ULONG)(pointer)


def text_from_range(text_range):
    value = query(text_range, RANGE_TEXT, Pointer, C.c_int(MAX_TEXT_LENGTH + 1))
    try:
        return C.wstring_at(value, oleaut32.SysStringLen(value)) if value else ""
    finally:
        oleaut32.SysFreeString(value)


def near_range(text_range, start, end):
    array = query(text_range, RANGE_RECTANGLES, Pointer)
    if not array:
        return False
    try:
        low, high, data = W.LONG(), W.LONG(), Pointer()
        oleaut32.SafeArrayGetLBound(array, 1, C.byref(low))
        oleaut32.SafeArrayGetUBound(array, 1, C.byref(high))
        count = high.value - low.value + 1
        if count < 4:
            return False
        oleaut32.SafeArrayAccessData(array, C.byref(data))
        try:
            coordinates = C.cast(data, C.POINTER(C.c_double))
            for index in range(0, min(count - 3, 40000), 4):
                x, y, width, height = coordinates[index:index + 4]
                for px, py in (start, end):
                    if x - 16 <= px <= x + width + 16 and y - 16 <= py <= y + height + 16:
                        return True
        finally:
            oleaut32.SafeArrayUnaccessData(array)
        return False
    finally:
        oleaut32.SafeArrayDestroy(array)


def password(element):
    return query(element, ELEMENT_IS_PASSWORD, W.BOOL).value if element else False


def selection_on_element(element, start, end, automatic):
    try:
        pattern = query(element, ELEMENT_PATTERN_AS, Pointer, C.c_int(UIA_TEXT_PATTERN_ID), C.pointer(TEXT_PATTERN))
    except OSError:
        return None
    with release_after(pattern):
        if not pattern:
            return None
        ranges = query(pattern, PATTERN_SELECTION, Pointer)
        with release_after(ranges):
            if not ranges:
                return None
            count = query(ranges, ARRAY_LENGTH, C.c_int).value
            parts, size = [], 0
            near = not automatic
            for index in range(min(count, 64)):
                with release_after(query(ranges, ARRAY_ITEM, Pointer, C.c_int(index))) as text_range:
                    if not text_range:
                        continue
                    text = text_from_range(text_range)
                    if not text.strip():
                        continue
                    near = near or near_range(text_range, start, end)
                    parts.append(text)
                    size += len(text) + 1
                    if size > MAX_TEXT_LENGTH + 1:
                        break
            return "\n".join(parts) if near and parts else None


def selection_in_ancestors(walker, first, pid, start, end, check_position):
    # Own exactly one reference to each element as the raw-view traversal advances.
    element = first
    for depth in range(16):
        if not element:
            return None
        with release_after(element):
            if query(element, ELEMENT_PID, C.c_int).value != pid:
                return None
            if password(element):
                return ""
            selection = selection_on_element(element, start, end, check_position)
            if selection is not None:
                return selection
            if depth < 15:
                element = query(walker, WALKER_PARENT, Pointer, element)
    return None


def read_selection(pid, start, end, automatic):
    """Return the selection, None if unavailable, or an empty string for password inputs."""
    ole32.CoInitializeEx(None, 0)  # MTA, on a separate thread from the app UI.
    try:
        automation = Pointer()
        ole32.CoCreateInstance(C.byref(UI_AUTOMATION_CLASS), None, 1, C.byref(UI_AUTOMATION), C.byref(automation))
        with release_after(automation):
            with release_after(query(automation, AUTOMATION_RAW_WALKER, Pointer)) as walker:
                if not walker:
                    return None
                with release_after(query(automation, AUTOMATION_FOCUSED, Pointer)) as focused:
                    if password(focused):
                        return ""
                searches = ("pointer", "focus") if automatic else ("focus", "pointer")
                for search in searches:
                    try:
                        if search == "pointer":
                            element = query(automation, AUTOMATION_FROM_POINT, Pointer, W.POINT(*end))
                        else:
                            element = query(automation, AUTOMATION_FOCUSED, Pointer)
                        text = selection_in_ancestors(walker, element, pid, start, end, automatic or search == "pointer")
                        if text is not None:
                            return text
                    except OSError:
                        continue
                return None
    finally:
        ole32.CoUninitialize()
