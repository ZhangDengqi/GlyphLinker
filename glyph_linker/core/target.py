import ctypes
import os
import time
from ctypes import wintypes

import uiautomation as auto

from .errors import TargetError, FocusLost, UIAUnavailable

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

user32.GetForegroundWindow.restype = wintypes.HWND
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]

_BROWSER_EXES = {"msedge.exe", "chrome.exe"}
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass


def _process_basename(hwnd):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return ""
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return ""
        return os.path.basename(buf.value).lower()
    finally:
        kernel32.CloseHandle(handle)


def _find_root_doc(ctrl):
    node = ctrl
    for _ in range(30):
        try:
            if node.ControlTypeName == "DocumentControl" and node.AutomationId == "RootWebArea":
                return node
            node = node.GetParentControl()
        except Exception:
            return None
        if not node:
            return None
    return None


def _rects_to_tuples(rects):
    result = []
    for rect in rects:
        try:
            result.append((int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)))
        except Exception:
            try:
                result.append((int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3])))
            except Exception:
                pass
    return result


def _normalize_text(text):
    return (
        text.replace("\uFFFC", "")
        .replace("\u200b", "")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )


class TargetSession:
    def __init__(self, hwnd, focus_runtime_id, edit_control, root_doc):
        self.hwnd = hwnd
        self._focus_runtime_id = focus_runtime_id
        self.edit_control = edit_control
        self.root_doc = root_doc
        self.read_ctrl = edit_control if edit_control is not None else root_doc
        self.sel_ctrl = self.read_ctrl

    @classmethod
    def capture(cls):
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            raise TargetError("未找到前台窗口")
        if _process_basename(hwnd) not in _BROWSER_EXES:
            raise TargetError("请先在 Edge 或 Chrome 的网页输入框中定位光标")
        if user32.GetKeyState(0x14) & 1:
            raise TargetError("Caps Lock 已开启，请关闭后重试")

        try:
            focused = auto.GetFocusedControl()
        except Exception as exc:
            raise UIAUnavailable("无法读取当前焦点控件") from exc
        if focused is None:
            raise UIAUnavailable("无法读取当前焦点控件")

        ctype = focused.ControlTypeName
        root_doc = _find_root_doc(focused)
        if root_doc is None:
            raise UIAUnavailable("当前焦点不在网页输入区域内")

        if ctype == "EditControl":
            try:
                if focused.IsPassword:
                    raise TargetError("不支持密码输入框")
            except TargetError:
                raise
            except Exception:
                pass
            try:
                if focused.GetValuePattern().IsReadOnly:
                    raise TargetError("输入框为只读")
            except TargetError:
                raise
            except Exception:
                pass
            edit_control = focused
        elif ctype == "GroupControl":
            edit_control = None
        else:
            raise UIAUnavailable("请将光标放在网页的输入框或可编辑区域内")

        read_ctrl = edit_control if edit_control is not None else root_doc
        try:
            sels = read_ctrl.GetTextPattern().GetSelection()
        except Exception as exc:
            raise UIAUnavailable("当前输入区域不支持 UIA 文本读取或定位") from exc
        try:
            selected = "".join(r.GetText(-1) for r in sels)
        except Exception:
            selected = ""
        if selected:
            raise TargetError("请先取消文本选择，只保留光标")

        try:
            focus_runtime_id = tuple(focused.GetRuntimeId())
        except Exception as exc:
            raise UIAUnavailable("无法获取焦点元素标识") from exc
        return cls(hwnd, focus_runtime_id, edit_control, root_doc)

    def _is_focused(self):
        try:
            focused = auto.GetFocusedControl()
            return focused is not None and tuple(focused.GetRuntimeId()) == self._focus_runtime_id
        except Exception:
            return False

    def assert_target(self):
        if user32.GetForegroundWindow() != self.hwnd:
            raise FocusLost("目标浏览器已不在前台，已停止输入")
        if not self._is_focused():
            raise FocusLost("浏览器输入焦点已变化，已停止输入")

    def read_text(self):
        try:
            text = self.read_ctrl.GetTextPattern().DocumentRange.GetText(-1)
        except Exception as exc:
            raise TargetError("读取输入框文本失败") from exc
        return _normalize_text(text)

    def caret_offset(self):
        try:
            sels = self.sel_ctrl.GetTextPattern().GetSelection()
            if len(sels) != 1:
                return None
            selection = sels[0]
            if selection.GetText(-1):
                return None
            prefix = self.sel_ctrl.GetTextPattern().DocumentRange.Clone()
            if not prefix.MoveEndpointByRange(
                auto.TextPatternRangeEndpoint.End,
                selection,
                auto.TextPatternRangeEndpoint.Start,
            ):
                return None
            return len(_normalize_text(prefix.GetText(-1)))
        except Exception:
            return None

    def stable_text(self, timeout=0.8):
        last = self.read_text()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            time.sleep(0.05)
            current = self.read_text()
            if current == last:
                return current
            last = current
        return self.read_text()

    def selection_text(self):
        try:
            sels = self.sel_ctrl.GetTextPattern().GetSelection()
            return "".join(r.GetText(-1) for r in sels)
        except Exception as exc:
            raise TargetError("读取选区失败") from exc

    def caret_rects(self):
        try:
            sels = self.sel_ctrl.GetTextPattern().GetSelection()
        except Exception as exc:
            raise TargetError("读取光标位置失败") from exc
        if not sels:
            return []
        try:
            return _rects_to_tuples(sels[0].GetBoundingRectangles())
        except Exception:
            return []
