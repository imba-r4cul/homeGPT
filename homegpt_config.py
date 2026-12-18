"""Read HomeGPT settings without exporting file secrets to child processes."""
import os
from pathlib import Path


def read_settings(path):
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeError):
        raise SystemExit("Cannot read .env. Check permissions and save it as UTF-8.") from None

    settings = {}
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, sep, value = line.partition("=")
        name, value = name.strip(), value.strip()
        if not sep or not name.isidentifier():
            raise SystemExit(f"Invalid .env line {number}. Expected NAME=value.")
        if value.startswith(("'", '"')):
            if len(value) < 2 or value[-1] != value[0]:
                raise SystemExit(f"Unclosed quote on .env line {number}.")
            value = value[1:-1]
        if value:
            settings[name] = value
    return settings


_settings = read_settings(Path(__file__).with_name(".env"))


def setting(name, default=None):
    return os.environ.get(name, _settings.get(name, default))
