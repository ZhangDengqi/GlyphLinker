import ctypes
import time
from ctypes import wintypes

from .errors import InputError, UnsupportedText

user32 = ctypes.WinDLL("user32", use_last_error=True)

KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_SCANCODE = 0x0008
INPUT_KEYBOARD = 1
VK_BACK = 0x08
VK_RETURN = 0x0D
VK_ESCAPE = 0x1B
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_NEXT = 0x22
VK_END = 0x23
VK_HOME = 0x24
VK_LEFT = 0x25
VK_RIGHT = 0x27
VK_DELETE = 0x2E

_EXTENDED_VKS = {VK_NEXT, VK_END, VK_HOME, VK_LEFT, VK_RIGHT, VK_DELETE}


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class INPUT_UNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", INPUT_UNION)]


def _key_flags(vk, down):
    flags = KEYEVENTF_SCANCODE | (0 if down else KEYEVENTF_KEYUP)
    if vk in _EXTENDED_VKS:
        flags |= KEYEVENTF_EXTENDEDKEY
    return flags


def _send_key(vk, down):
    scan = user32.MapVirtualKeyW(vk, 0)
    flags = _key_flags(vk, down)
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.u.ki = KEYBDINPUT(wVk=0, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
    if user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) != 1:
        raise InputError(f"SendInput 调用失败（错误码 {ctypes.get_last_error()}）")


def _key_info(ch):
    res = user32.VkKeyScanW(ord(ch))
    if res == -1:
        raise UnsupportedText(f"无法生成字符 {ch!r} 的按键")
    mods = (res >> 8) & 0xFF
    if mods & ~1:
        raise UnsupportedText(f"字符 {ch!r} 需要不支持的组合键修饰符")
    return res & 0xFF, bool(mods & 1)


def _vk_for_char(ch):
    vk, shifted = _key_info(ch)
    if shifted:
        raise UnsupportedText(f"字符 {ch!r} 需要 Shift，当前版本不支持")
    return vk


class Keyboard:
    def __init__(self, guard=None, hold=0.02, gap=0.055):
        self.guard = guard
        self.hold = hold
        self.gap = gap

    def _press(self, vk, shifted=False):
        if self.guard is not None:
            self.guard()
        if shifted:
            _send_key(VK_SHIFT, True)
            time.sleep(0.02)
        try:
            _send_key(vk, True)
            try:
                time.sleep(self.hold)
            finally:
                _send_key(vk, False)
        finally:
            if shifted:
                _send_key(VK_SHIFT, False)
        time.sleep(self.gap)

    def _chord(self, modifier, vk):
        if self.guard is not None:
            self.guard()
        _send_key(modifier, True)
        time.sleep(0.02)
        try:
            _send_key(vk, True)
            try:
                time.sleep(self.hold)
            finally:
                _send_key(vk, False)
        finally:
            _send_key(modifier, False)
        time.sleep(self.gap)

    def type_ascii(self, text):
        for ch in text:
            if not ("a" <= ch <= "z"):
                raise UnsupportedText(f"拼音中只允许小写字母，收到 {ch!r}")
            self._press(_vk_for_char(ch))

    def type_literal(self, ch):
        if not (" " <= ch <= "~"):
            raise UnsupportedText(f"只能直接输入可打印 ASCII 字符，收到 {ch!r}")
        vk, shifted = _key_info(ch)
        self._press(vk, shifted=shifted)

    def toggle_ime_mode(self):
        self._press(VK_SHIFT)

    def press_digit(self, digit):
        if not 1 <= digit <= 9:
            raise InputError("候选序号必须在 1–9 之间")
        self._press(0x30 + digit)

    def press_enter(self):
        self._press(VK_RETURN)

    def press_soft_enter(self):
        self._press(VK_RETURN, shifted=True)

    def press_right(self):
        self._press(VK_RIGHT)

    def press_left(self):
        self._press(VK_LEFT)

    def press_delete(self, count=1):
        for _ in range(count):
            self._press(VK_DELETE)

    def press_ctrl_home(self):
        self._chord(VK_CONTROL, VK_HOME)

    def press_ctrl_end(self):
        self._chord(VK_CONTROL, VK_END)

    def select_all(self):
        self._chord(VK_CONTROL, 0x41)

    def copy(self):
        self._chord(VK_CONTROL, 0x43)

    def backspace(self, count=1):
        for _ in range(count):
            self._press(VK_BACK)

    def esc(self):
        self._press(VK_ESCAPE)

    def page_down(self):
        self._press(VK_NEXT)
