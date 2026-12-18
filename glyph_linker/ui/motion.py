"""Small helper that keeps UI animations optional and reduced-motion aware."""
import ctypes
import os

SPI_GETCLIENTAREAANIMATION = 0x1042
_enabled = None


def _system_animations_enabled():
    try:
        flag = ctypes.c_int(0)
        ok = ctypes.windll.user32.SystemParametersInfoW(
            SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(flag), 0
        )
        return bool(flag.value) if ok else True
    except Exception:
        return True


def animations_enabled():
    global _enabled
    if _enabled is None:
        value = os.environ.get("SMART_INPUT_REDUCED_MOTION", "").strip().lower()
        if value in ("1", "true", "yes", "on"):
            _enabled = False
        elif value in ("0", "false", "no", "off"):
            _enabled = True
        else:
            _enabled = _system_animations_enabled()
    return _enabled


def duration(ms):
    return ms if animations_enabled() else 0
