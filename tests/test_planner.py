import unittest

from glyph_linker.core.errors import UnsupportedText
from glyph_linker.core.planner import build_plan, find_unsupported, supported_scope_text


class PlannerTests(unittest.TestCase):
    def test_phrase_pinyin_keeps_phrase_reading(self):
        units = build_plan("银行")
        self.assertEqual([(unit.char, unit.pinyin) for unit in units], [("银", "yin"), ("行", "hang")])

    def test_mixed_text_units(self):
        units = build_plan("中aZ09 !~文")
        self.assertEqual([(unit.char, unit.pinyin, unit.kind) for unit in units], [
            ("中", "zhong", "cjk"),
            ("a", "", "ascii"),
            ("Z", "", "ascii"),
            ("0", "", "ascii"),
            ("9", "", "ascii"),
            (" ", "", "ascii"),
            ("!", "", "ascii"),
            ("~", "", "ascii"),
            ("文", "wen", "cjk"),
        ])

    def test_unsupported_characters_are_rejected(self):
        for text in ("abc😀", "中\t文", "a\rb"):
            with self.subTest(text=text):
                with self.assertRaises(UnsupportedText) as ctx:
                    build_plan(text)
                self.assertIn("可打印 ASCII", str(ctx.exception))

    def test_newline_and_chinese_punctuation_units(self):
        units = build_plan("A\n银行，。！")
        self.assertEqual(
            [(unit.char, unit.kind, unit.key) for unit in units],
            [
                ("A", "ascii", ""),
                ("\n", "newline", ""),
                ("银", "cjk", ""),
                ("行", "cjk", ""),
                ("，", "punct", ","),
                ("。", "punct", "."),
                ("！", "punct", "!"),
            ],
        )
        self.assertEqual(units[2].pinyin, "yin")
        self.assertEqual(units[3].pinyin, "hang")

    def test_printable_ascii_is_accepted(self):
        units = build_plan("".join(chr(code) for code in range(0x20, 0x7F)))
        self.assertEqual(len(units), 95)
        self.assertTrue(all(unit.kind == "ascii" for unit in units))

    def test_extended_chinese_punctuation_units(self):
        units = build_plan("……——“”‘’·")
        self.assertEqual(
            [(unit.char, unit.kind, unit.key) for unit in units],
            [
                ("…", "punct_trim", "^"),
                ("…", "punct_trim", "^"),
                ("—", "punct_trim", "_"),
                ("—", "punct_trim", "_"),
                ("“", "punct", '"'),
                ("”", "punct", '"'),
                ("‘", "punct", "'"),
                ("’", "punct", "'"),
                ("·", "punct", "`"),
            ],
        )

    def test_find_unsupported_and_scope_text(self):
        text = "a😀b\t"
        self.assertEqual(find_unsupported(text), [(1, "😀"), (3, "\t")])
        self.assertEqual(find_unsupported("……——“”‘’·"), [])
        scope = supported_scope_text()
        self.assertIn("可打印 ASCII", scope)
        self.assertIn("……——", scope)


if __name__ == "__main__":
    unittest.main()
