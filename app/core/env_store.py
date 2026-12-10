"""Read and update the user's .env file (API keys and preferences) while the server runs."""
import os
import re
import threading

from app.core.config import ENV_PATH, get_settings

_lock = threading.Lock()
_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,60}$")


def get(key: str, default: str = "") -> str:
    return (os.environ.get(key) or default).strip()


def set_many(values: dict[str, str | None]) -> None:
    """Persist values to .env. An empty value or None removes the key."""
    for key, value in values.items():
        if not _KEY_RE.match(key):
            raise ValueError(f"Invalid setting name: {key}")
        if value and re.search(r"[\r\n\x00]", value):
            raise ValueError("Values cannot contain line breaks")

    with _lock:
        lines = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
        lines = [l for l in lines if l.split("=", 1)[0].strip() not in values]
        for key, value in values.items():
            value = (value or "").strip()
            if value:
                # Single quotes keep '#', spaces and '$' literal for both dotenv readers.
                if re.search(r"[\s#'\"$\\]", value):
                    value_out = "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"
                else:
                    value_out = value
                lines.append(f"{key}={value_out}")
                os.environ[key] = value
            else:
                os.environ.pop(key, None)
        ENV_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = ENV_PATH.with_name(".env.tmp")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        if os.name != "nt":
            os.chmod(tmp, 0o600)
        os.replace(tmp, ENV_PATH)
    get_settings.cache_clear()


def mask(value: str) -> str:
    if not value:
        return ""
    return "••••" + value[-4:] if len(value) > 8 else "••••"
