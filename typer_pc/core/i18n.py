"""UI strings.

TypeR's own translations (locale/<lang>/messages.properties, copied unchanged from TypeR 2.5.0)
plus photocraft.properties for the strings this port adds. Port of parseLocaleFile and
initLocale (app_src/utils.js).
"""
import os

LOCALE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "locale")

LANGUAGES = {
    "auto": "Auto",
    "en_US": "English",
    "fr_FR": "Français",
    "de_DE": "Deutsch",
    "es_SP": "Español",
    "pt_BR": "Português (Brasil)",
    "ru_RU": "Русский",
    "tr_TR": "Türkçe",
    "uk_UA": "Українська",
    "vi_VN": "Tiếng Việt",
}


def parse_locale_file(text):
    result = {}
    if not text:
        return result
    key = None
    val = ""
    for line in text.replace("\r", "").split("\n"):
        if line.startswith("#"):
            continue
        if key:
            val += line
            if val.endswith("\\"):
                val = val[:-1] + "\n"
                continue
            result[key] = val
            key, val = None, ""
            continue
        i = line.find("=")
        if i == -1:
            continue
        key = line[:i].strip()
        val = line[i + 1:]
        if val.endswith("\\"):
            val = val[:-1] + "\n"
            continue
        result[key] = val
        key, val = None, ""
    return result


def detect_language(env=None):
    """Map $LANGUAGE/$LC_ALL/$LANG to one of TypeR's locale folders."""
    env = env if env is not None else os.environ
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = (env.get(var) or "").split(":")[0].split(".")[0]
        if not value or value in ("C", "POSIX"):
            continue
        prefix = value.split("_")[0].lower()
        if prefix == "en":
            return "en_US"
        for code in LANGUAGES:
            if code != "auto" and code.split("_")[0].lower() == prefix:
                return code
    return "en_US"


class Locale:
    def __init__(self, language="auto", locale_dir=LOCALE_DIR):
        self.locale_dir = locale_dir
        self.strings = {}
        self.load(language)

    def _read(self, *parts):
        path = os.path.join(self.locale_dir, *parts)
        try:
            with open(path, "r", encoding="utf-8") as f:
                return parse_locale_file(f.read())
        except OSError:
            return {}

    def load(self, language="auto"):
        code = detect_language() if not language or language == "auto" else language
        self.language = code
        strings = {}
        strings.update(self._read("messages.properties"))
        strings.update(self._read("photocraft.properties"))
        if code != "en_US":
            strings.update(self._read(code, "messages.properties"))
            strings.update(self._read(code, "photocraft.properties"))
        self.strings = strings

    def __getitem__(self, key):
        return self.strings.get(key, key)

    def get(self, key, default=None):
        return self.strings.get(key, default if default is not None else key)
