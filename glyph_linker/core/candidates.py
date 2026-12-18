import ctypes
import time
from ctypes import wintypes

import uiautomation as auto


user32 = ctypes.windll.user32
user32.WindowFromPoint.restype = wintypes.HWND
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetDesktopWindow.restype = wintypes.HWND
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int

_ENUM_CHILD_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumChildWindows.argtypes = [wintypes.HWND, _ENUM_CHILD_PROC, wintypes.LPARAM]
user32.EnumChildWindows.restype = wintypes.BOOL


def _walk(node, max_depth, budget):
    result = []

    def visit(current, depth):
        if depth > max_depth or len(result) >= budget:
            return
        try:
            children = current.GetChildren()
        except Exception:
            return
        for child in children:
            if len(result) >= budget:
                return
            result.append(child)
            visit(child, depth + 1)

    visit(node, 1)
    return result


def _find_menu(root):
    for node in _walk(root, 9, 250):
        try:
            if node.ControlTypeName == "MenuControl" and "Microsoft" in node.Name:
                return node
        except Exception:
            pass
    return None


def _menu_items(menu):
    items = []
    for node in _walk(menu, 6, 120):
        try:
            if node.ControlTypeName == "ListItemControl" and node.Name and node.Name != "候选项面板":
                items.append(node.Name)
        except Exception:
            pass
    return items


def _items_at_point(x, y, target_hwnd):
    point = wintypes.POINT(int(x), int(y))
    hwnd = user32.WindowFromPoint(point)
    if not hwnd:
        return []
    root = user32.GetAncestor(hwnd, 2) or hwnd
    if hwnd == target_hwnd or root == target_hwnd:
        return []

    seen = set()
    for handle in (hwnd, root):
        if handle in seen:
            continue
        seen.add(handle)
        try:
            ctrl = auto.ControlFromHandle(handle)
            if ctrl is None:
                continue
            menu = _find_menu(ctrl)
        except Exception:
            continue
        if menu is not None:
            items = _menu_items(menu)
            if items:
                return items
    return []


def _candidate_windows():
    """Find visible Windows 11 TextInputHost CoreWindow children on the desktop."""
    found = []

    @_ENUM_CHILD_PROC
    def visit(hwnd, _):
        try:
            if not user32.IsWindowVisible(hwnd):
                return True
            class_buf = ctypes.create_unicode_buffer(256)
            if not user32.GetClassNameW(hwnd, class_buf, 256):
                return True
            if class_buf.value != "Windows.UI.Core.CoreWindow":
                return True
            title_buf = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, title_buf, 512)
            if title_buf.value in ("Windows 输入体验", "Windows Input Experience"):
                found.append(hwnd)
        except Exception:
            pass
        return True

    desktop = user32.GetDesktopWindow()
    if desktop:
        user32.EnumChildWindows(desktop, visit, 0)
    return found


def _items_from_window(hwnd):
    try:
        ctrl = auto.ControlFromHandle(hwnd)
        if ctrl is None:
            return []
        menu = _find_menu(ctrl)
        if menu is None:
            return []
        return _menu_items(menu)
    except Exception:
        return []


def read_candidate_items(caret_rects, target_hwnd):
    for left, top, right, bottom in reversed(caret_rects):
        points = [
            (right + 20, bottom + 20),
            (left + 20, bottom + 30),
            (left + 40, bottom + 50),
            (left + 60, top + 5),
            (right + 60, bottom + 10),
            (right + 8, bottom + 8),
        ]
        for x, y in points:
            items = _items_at_point(x, y, target_hwnd)
            if items:
                return items
    for hwnd in _candidate_windows():
        items = _items_from_window(hwnd)
        if items:
            return items
    return []
