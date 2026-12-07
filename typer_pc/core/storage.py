"""JSON storage in ~/.config/typer-photocraft/ (same keys as TypeR's CEP "storage" file)."""
import json
import os
import tempfile


def config_dir():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "typer-photocraft")


class Storage:
    def __init__(self, path=None):
        self.path = path or os.path.join(config_dir(), "storage.json")

    def read(self, key=None):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f) or {}
        except FileNotFoundError:
            data = {}
        except (OSError, ValueError):
            # Keep an unreadable file for inspection instead of overwriting it.
            try:
                os.replace(self.path, self.path + ".corrupt")
            except OSError:
                pass
            data = {}
        return data.get(key) if key else data

    def write(self, data, rewrite=False):
        if not rewrite:
            merged = self.read()
            merged.update(data)
            data = merged
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(self.path), prefix=".storage-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, self.path)

    def delete(self):
        try:
            os.remove(self.path)
            return True
        except FileNotFoundError:
            return True
        except OSError:
            return False
