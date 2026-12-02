from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from packsync.common import load_pack_passport, validate_pack_id


@dataclass(frozen=True)
class Instance:
    # name is only a launcher-folder label for display; it is never used for matching.
    name: str
    path: Path
    pack_id: str
    channel: str


def _candidate_roots() -> list[Path]:
    candidates: list[Path] = []
    appdata = os.environ.get("APPDATA")
    local = os.environ.get("LOCALAPPDATA")
    home = Path.home()
    if appdata:
        candidates.extend([Path(appdata) / "xmcl", Path(appdata) / "XMCL"])
    if local:
        local_path = Path(local)
        candidates.extend([local_path / "xmcl", local_path / "XMCL"])
        packages = local_path / "Packages"
        if packages.exists():
            candidates.extend(packages.glob("XMCL*/LocalCache/Roaming/xmcl"))
    candidates.extend([home / ".xmcl", home / "xmcl", home / "AppData/Roaming/xmcl"])
    return list(dict.fromkeys(candidates))


def discover_instances_dirs() -> list[Path]:
    found: list[Path] = []
    for root in _candidate_roots():
        for candidate in (root / "instances", root / "data" / "instances"):
            if candidate.is_dir():
                found.append(candidate.resolve())
        if root.name.casefold() == "instances" and root.is_dir():
            found.append(root.resolve())
    return list(dict.fromkeys(found))


def _read_instance_passport(folder: Path) -> tuple[str, str] | None:
    # XMCL normally stores the passport at the instance root. Also accept it
    # inside the actual game directory for packs laid out that way.
    roots = [folder]
    for child_name in (".minecraft", "minecraft"):
        child = folder / child_name
        if child.is_dir() and not child.is_symlink():
            roots.append(child)
    for root in roots:
        try:
            data, _ = load_pack_passport(root)
            pack_id = validate_pack_id(data.get("pack_id"))
            channel = str(data.get("channel") or "stable").strip() or "stable"
            return pack_id, channel
        except (OSError, ValueError, TypeError):
            continue
    return None


def load_instances(instances_dir: Path) -> list[Instance]:
    result: list[Instance] = []
    if not instances_dir.is_dir():
        return result
    for folder in sorted(instances_dir.iterdir(), key=lambda item: item.name.casefold()):
        if not folder.is_dir() or folder.is_symlink():
            continue
        passport = _read_instance_passport(folder)
        if passport is None:
            continue
        pack_id, channel = passport
        result.append(Instance(folder.name, folder.resolve(), pack_id, channel))
    return result


def game_directory(instance_root: Path) -> Path:
    """XMCL layouts may keep the actual game directory in .minecraft or minecraft."""
    for name in (".minecraft", "minecraft"):
        candidate = instance_root / name
        if candidate.is_dir():
            return candidate
    return instance_root
