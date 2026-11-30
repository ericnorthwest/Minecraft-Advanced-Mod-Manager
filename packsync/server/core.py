from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from packsync.common import is_excluded, normalize_rel_path, safe_join, sha256_file


def pack_metadata(pack_dir: Path) -> dict[str, Any]:
    metadata_file = pack_dir / ".packsync.json"
    data: dict[str, Any] = {}
    if metadata_file.is_file():
        data = json.loads(metadata_file.read_text(encoding="utf-8"))
    pack_id = str(data.get("pack_id", pack_dir.name)).strip()
    if pack_id != pack_dir.name:
        raise ValueError(f"Pack ID {pack_id!r} must match folder name {pack_dir.name!r}")
    return {
        "pack_id": pack_id,
        "name": str(data.get("name", pack_id)),
        "version": str(data.get("version", "1.0.0")),
        "channel": str(data.get("channel", "stable")),
        "minecraft": data.get("minecraft", "1.21.1"),
        "loader": data.get("loader", "neoforge"),
        "description": str(data.get("description", "")),
    }


def discover_packs(packs_dir: Path) -> list[dict[str, Any]]:
    if not packs_dir.exists():
        return []
    packs = []
    for folder in sorted(packs_dir.iterdir(), key=lambda item: item.name.casefold()):
        if not folder.is_dir() or folder.is_symlink() or folder.name.startswith("."):
            continue
        try:
            packs.append(pack_metadata(folder))
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    return packs


def build_manifest(pack_dir: Path, excluded_paths: list[str]) -> dict[str, Any]:
    metadata = pack_metadata(pack_dir)
    entries: list[dict[str, Any]] = []
    for path in sorted(pack_dir.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        relative = path.relative_to(pack_dir).as_posix()
        try:
            relative = normalize_rel_path(relative)
        except ValueError:
            continue
        if is_excluded(relative, excluded_paths):
            continue
        entries.append({"path": relative, "size": path.stat().st_size, "sha256": sha256_file(path)})
    digest_source = json.dumps(
        {"metadata": metadata, "files": entries},
        sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    revision = hashlib.sha256(digest_source).hexdigest()
    return {
        **metadata,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "revision": revision,
        "files": entries,
    }


def write_manifest(manifest: dict[str, Any], manifests_dir: Path) -> Path:
    pack_dir = manifests_dir / manifest["pack_id"]
    releases_dir = pack_dir / "releases"
    releases_dir.mkdir(parents=True, exist_ok=True)
    latest = pack_dir / "latest.json"
    if latest.exists():
        try:
            old = json.loads(latest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            old = {}
        if old.get("revision") == manifest.get("revision"):
            return latest
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    release = releases_dir / f'{manifest["version"]}_{stamp}.json'
    payload = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    release.write_text(payload, encoding="utf-8")
    temporary = latest.with_suffix(".tmp")
    temporary.write_text(payload, encoding="utf-8")
    temporary.replace(latest)
    return latest


def load_latest_manifest(manifests_dir: Path, pack_id: str) -> dict[str, Any]:
    path = safe_join(manifests_dir, f"{pack_id}/latest.json")
    if not path.is_file():
        raise FileNotFoundError(f"No published manifest for pack {pack_id!r}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("pack_id") != pack_id:
        raise ValueError("Manifest pack ID does not match request")
    return data


def resolve_pack_file(pack_dir: Path, relative: str) -> Path:
    normalized = normalize_rel_path(relative)
    target = safe_join(pack_dir, normalized)
    if target.is_symlink() or not target.is_file():
        raise FileNotFoundError(normalized)
    return target
