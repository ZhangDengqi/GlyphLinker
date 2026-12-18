import unittest

from glyph_linker.core.keyboard import (
    KEYEVENTF_EXTENDEDKEY,
    KEYEVENTF_KEYUP,
    KEYEVENTF_SCANCODE,
    VK_DELETE,
    VK_END,
    VK_HOME,
    VK_NEXT,
    VK_RIGHT,
    _key_flags,
)


class KeyboardFlagsTest(unittest.TestCase):
    def test_navigation_keys_are_extended(self):
        for vk in (VK_NEXT, VK_END, VK_HOME, VK_RIGHT, VK_DELETE):
            with self.subTest(vk=hex(vk)):
                self.assertEqual(
                    _key_flags(vk, True),
                    KEYEVENTF_SCANCODE | KEYEVENTF_EXTENDEDKEY,
                )
                self.assertEqual(
                    _key_flags(vk, False),
                    KEYEVENTF_SCANCODE | KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP,
                )

    def test_letter_key_is_not_extended(self):
        self.assertEqual(_key_flags(0x41, True), KEYEVENTF_SCANCODE)


if __name__ == "__main__":
    unittest.main()
