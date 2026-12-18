import re
from dataclasses import dataclass

from pypinyin import Style, pinyin

from .errors import UnsupportedText


@dataclass(frozen=True)
class Unit:
    char: str
    pinyin: str
    kind: str = "cjk"
    key: str = ""


CN_PUNCT_KEYS = {
    "，": ",",
    "。": ".",
    "？": "?",
    "！": "!",
    "：": ":",
    "；": ";",
    "、": "\\",
    "￥": "$",
    "（": "(",
    "）": ")",
    "【": "[",
    "】": "]",
    "《": "<",
    "》": ">",
    "…": "^",
    "—": "_",
    "·": "`",
    "“": '"',
    "”": '"',
    "‘": "'",
    "’": "'",
}

CN_PUNCT_TRIM = {"…", "—"}

SUPPORTED_SCOPE_TEXT = (
    "常用汉字、可打印 ASCII（英文大小写、数字、空格、英文标点与符号）、换行，以及中文标点："
    "，。？！：；、￥（）【】《》“”‘’……——·"
)


def supported_scope_text():
    return SUPPORTED_SCOPE_TEXT


def _is_common_cjk(ch):
    return "\u4e00" <= ch <= "\u9fff"


def _is_printable_ascii(ch):
    return " " <= ch <= "~"


def _is_supported_base(ch):
    return (
        ch == "\n"
        or ch in CN_PUNCT_KEYS
        or _is_printable_ascii(ch)
        or _is_common_cjk(ch)
    )


def find_unsupported(text):
    """Return (index, char) pairs for characters outside the planned keyboard set."""
    return [(index, ch) for index, ch in enumerate(text) if not _is_supported_base(ch)]


def build_plan(text):
    if not text:
        raise UnsupportedText("待输入文本为空")
    units = []
    bad = []
    index = 0
    while index < len(text):
        ch = text[index]
        if ch == "\n":
            units.append(Unit(char=ch, pinyin="", kind="newline"))
            index += 1
            continue
        if ch in CN_PUNCT_KEYS:
            units.append(
                Unit(
                    char=ch,
                    pinyin="",
                    kind="punct_trim" if ch in CN_PUNCT_TRIM else "punct",
                    key=CN_PUNCT_KEYS[ch],
                )
            )
            index += 1
            continue
        if _is_printable_ascii(ch):
            units.append(Unit(char=ch, pinyin="", kind="ascii"))
            index += 1
            continue
        if not _is_common_cjk(ch):
            bad.append(f"第 {index + 1} 个字符 {ch!r}")
            index += 1
            continue
        end = index
        while end < len(text) and _is_common_cjk(text[end]):
            end += 1
        run = text[index:end]
        readings = pinyin(run, style=Style.NORMAL, heteronym=False, errors="strict")
        if len(readings) != len(run):
            raise UnsupportedText("无法为所有汉字生成拼音")
        for run_index, (run_char, choices) in enumerate(zip(run, readings)):
            reading = (choices[0] if choices else "").lower()
            if not re.fullmatch(r"[a-z]+", reading):
                raise UnsupportedText(
                    f"第 {index + run_index + 1} 个字符 {run_char!r} 的拼音无法安全输入：{reading!r}"
                )
            units.append(Unit(char=run_char, pinyin=reading, kind="cjk"))
        index = end
    if bad:
        raise UnsupportedText(
            "当前版本支持：" + SUPPORTED_SCOPE_TEXT + "。暂不支持："
            + "、".join(bad[:5])
        )
    return units
