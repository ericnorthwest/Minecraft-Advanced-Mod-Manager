from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from packsync.common import (
    PASSPORT_FILENAMES,
    is_excluded,
    load_pack_passport,
    normalize_rel_path,
    safe_join,
    sha256_file,
    validate_pack_id,
)


def pack_metadata(pack_dir: Path) -> dict[str, Any]:
    """Read identity and metadata exclusively from the pack's JSON passport."""
    data, _ = load_pack_passport(pack_dir)
    pack_id = validate_pack_id(data.get("pack_id"))
    return {
        "pack_id": pack_id,
        "name": str(data.get("name") or pack_id).strip() or pack_id,
        "version": str(data.get("version") or "1.0.0").strip() or "1.0.0",
        "channel": str(data.get("channel") or "stable").strip() or "stable",
        "minecraft": data.get("minecraft", "1.21.1"),
        "loader": data.get("loader", "neoforge"),
        "description": str(data.get("description", "")),
    }


def discover_pack_sources(packs_dir: Path) -> list[dict[str, Any]]:
    """Find direct-child pack folders and retain their real paths internally.

    A folder name is storage only. A pack is registered only when it contains
    a valid passport. Duplicate IDs are omitted because routing them would be
    ambiguous.
    """
    if not packs_dir.is_dir():
        return []
    candidates: list[dict[str, Any]] = []
    for folder in sorted(packs_dir.iterdir(), key=lambda item: item.name.casefold()):
        if not folder.is_dir() or folder.is_symlink() or folder.name.startswith("."):
            continue
        try:
            metadata = pack_metadata(folder)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        candidates.append({**metadata, "_directory": folder.resolve()})

    counts = Counter(item["pack_id"] for item in candidates)
    return sorted(
        (item for item in candidates if counts[item["pack_id"]] == 1),
        key=lambda item: item["pack_id"].casefold(),
    )


def discover_packs(packs_dir: Path) -> list[dict[str, Any]]:
    """Public pack metadata; internal filesystem paths are never exposed."""
    return [
        {key: value for key, value in item.items() if key != "_directory"}
        for item in discover_pack_sources(packs_dir)
    ]


def build_manifest(
    pack_dir: Path,
    excluded_paths: list[str],
    previous_manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    metadata = pack_metadata(pack_dir)
    previous_files = {
        item["path"]: item for item in (previous_manifest or {}).get("files", [])
        if isinstance(item, dict) and isinstance(item.get("path"), str)
    }
    entries: list[dict[str, Any]] = []
    for path in sorted(pack_dir.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        relative = path.relative_to(pack_dir).as_posix()
        try:
            relative = normalize_rel_path(relative)
        except ValueError:
            continue
        # The passport is server-side registration data, never game content.
        if relative in PASSPORT_FILENAMES or is_excluded(relative, excluded_paths):
            continue
        try:
            safe_join(pack_dir, relative)
        except ValueError:
            continue
        stat = path.stat()
        previous = previous_files.get(relative, {})
        if previous.get("size") == stat.st_size and previous.get("mtime_ns") == stat.st_mtime_ns:
            digest = previous["sha256"]
        else:
            digest = sha256_file(path)
        entries.append({
            "path": relative,
            "size": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
            "sha256": digest,
        })
    content_entries = [
        {"path": item["path"], "size": item["size"], "sha256": item["sha256"]}
        for item in entries
    ]
    digest_source = json.dumps(
        {"metadata": metadata, "files": content_entries},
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
    pack_id = validate_pack_id(manifest.get("pack_id"))
    pack_dir = manifests_dir / pack_id
    releases_dir = pack_dir / "releases"
    releases_dir.mkdir(parents=True, exist_ok=True)
    latest = pack_dir / "latest.json"
    if latest.exists():
        try:
            old = json.loads(latest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            old = {}
        if old.get("revision") == manifest.get("revision"):
            # Refresh stat metadata for the watch-mode hash cache without making a new release.
            payload = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
            temporary = latest.with_suffix(".tmp")
            temporary.write_text(payload, encoding="utf-8")
            temporary.replace(latest)
            return latest
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    version_tag = "".join(
        char for char in str(manifest.get("version", "unknown"))
        if char.isalnum() or char in ".-_"
    )[:32] or "unknown"
    release = releases_dir / f"{version_tag}_{stamp}.json"
    payload = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    release.write_text(payload, encoding="utf-8")
    temporary = latest.with_suffix(".tmp")
    temporary.write_text(payload, encoding="utf-8")
    temporary.replace(latest)
    return latest


def load_latest_manifest(manifests_dir: Path, pack_id: str) -> dict[str, Any]:
    pack_id = validate_pack_id(pack_id)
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
