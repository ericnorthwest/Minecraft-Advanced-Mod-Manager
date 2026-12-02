from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

CLIENT_DEFAULTS: dict[str, Any] = {
    "server_url": "http://127.0.0.1:8765",
    "token": "",
    "instances_dir": "",
    "request_timeout_seconds": 30,
    "parallel_downloads": 4,
    "auto_disable_extra_mods": True,
    "excluded_paths": [
        "saves", "screenshots", "logs", "crash-reports",
        "options.txt", "optionsof.txt", "servers.dat", "servers.dat_old",
        "pack-sync.json", ".packsync.json", ".packsync", "restorepoints",
    ],
}

SERVER_DEFAULTS: dict[str, Any] = {
    "host": "0.0.0.0",
    "port": 8765,
    "server_url": "http://127.0.0.1:8765",
    "token": "CHANGE_ME",
    "packs_dir": "./server_data/packs",
    "manifests_dir": "./server_data/manifests",
    "publish_mode": "watch",
    "watch_interval_seconds": 60,
    "excluded_paths": [
        "pack-sync.json", ".packsync.json", ".git", ".DS_Store", "Thumbs.db",
        "saves", "screenshots", "logs", "crash-reports",
        "restorepoints", ".packsync",
    ],
}


def runtime_dir() -> Path:
    """Directory next to the executable, or next to main.py when run from source."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    argv0 = Path(sys.argv[0]).resolve() if sys.argv and sys.argv[0] not in ("-c", "-m") else None
    if argv0 and argv0.is_file():
        return argv0.parent
    return Path.cwd()


def load_json_config(filename: str, defaults: dict[str, Any]) -> tuple[dict[str, Any], Path]:
    path = runtime_dir() / filename
    if not path.exists():
        path.write_text(json.dumps(defaults, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return dict(defaults), path
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read {path}: {exc}") from exc
    if not isinstance(loaded, dict):
        raise ValueError(f"{path} must contain a JSON object")
    merged = dict(defaults)
    merged.update(loaded)
    return merged, path


def save_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)
