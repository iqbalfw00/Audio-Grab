import json
from pathlib import Path

CONFIG_DIR = Path.home() / ".audiograb"
CONFIG_FILE = CONFIG_DIR / "config.json"

DEFAULTS = {
    "output_dir": str(Path.home() / "Music" / "AudioGrab"),
    "port": 7478,
    "concurrent_downloads": 2,
    "show_notifications": True,
    "start_minimized": False,
    "theme_accent": "#00d4aa",
}

class Config:
    def __init__(self):
        self._data = DEFAULTS.copy()
        self.load()

    def load(self):
        if CONFIG_FILE.exists():
            try:
                saved = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                self._data.update(saved)
            except Exception:
                pass

    def save(self):
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(
            json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    def get(self, key, default=None):
        return self._data.get(key, default)

    def set(self, key, value):
        self._data[key] = value
        self.save()

    def __getattr__(self, key):
        if key.startswith("_"):
            raise AttributeError(key)
        if key in self._data:
            return self._data[key]
        raise AttributeError(f"Config has no key '{key}'")


config = Config()
