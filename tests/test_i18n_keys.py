"""Every locale key used by the code exists (English base) and is translated to Spanish; the
port's own strings exist in every language."""
import glob
import os
import re
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

from typer_pc.core.i18n import Locale  # noqa: E402

CALL_RE = re.compile(r"""\b(?:t|self\.t|c\.t|self\.c\.t|controller\.t)\(\s*["']([A-Za-z_]+)["']""")
LITERAL_KEYS_RE = re.compile(r"""\(["']([a-zA-Z_]+)["'],\s*["']([a-zA-Z]+)["']\)""")


def used_keys():
    keys = set()
    for path in glob.glob(os.path.join(ROOT, "typer_pc", "**", "*.py"), recursive=True):
        with open(path, encoding="utf-8") as f:
            text = f.read()
        keys.update(CALL_RE.findall(text))
        # t(k) over tables like ("left", "editStyleAlignLeft")
        for _value, key in LITERAL_KEYS_RE.findall(text):
            if key[0].islower() and any(key.startswith(p) for p in ("editStyle", "settings", "error")):
                keys.add(key)
    return keys


class LocaleKeysTest(unittest.TestCase):
    def test_keys_exist(self):
        en = Locale("en_US").strings
        missing = sorted(k for k in used_keys() if k not in en)
        self.assertEqual(missing, [])

    def test_spanish(self):
        en = Locale("en_US").strings
        es = Locale("es_SP").strings
        same_in_spanish = {"editStyleManualKern", "errorTitle", "settingsTabGeneral"}
        untranslated = sorted(k for k in used_keys() - same_in_spanish
                              if k in en and es.get(k) == en[k] and len(en[k]) > 3)
        self.assertEqual(untranslated, [])

    def test_port_strings_in_every_language(self):
        """photocraft.properties: every language has every key, with the same placeholders."""
        base = os.path.join(ROOT, "typer_pc", "locale")
        en = Locale("en_US")._read("photocraft.properties")
        for code in sorted(os.listdir(base)):
            if not os.path.isdir(os.path.join(base, code)):
                continue
            strings = Locale("en_US")._read(code, "photocraft.properties")
            self.assertEqual(sorted(set(en) - set(strings)), [], code)
            for key, text in en.items():
                self.assertEqual(text.count("%s"), strings[key].count("%s"), (code, key))


if __name__ == "__main__":
    unittest.main()
