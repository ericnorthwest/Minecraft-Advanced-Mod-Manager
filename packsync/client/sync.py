from __future__ import annotations

import asyncio
import hashlib
import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from packsync.common import is_excluded, normalize_rel_path, safe_join, sha256_file
from packsync.client.discovery import game_directory


def _state_path(instance_root: Path) -> Path:
    return instance_root / ".packsync" / "state.json"


def load_state(instance_root: Path) -> dict[str, Any]:
    path = _state_path(instance_root)
    if not path.exists():
        return {"files": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"files": {}}
        if not isinstance(data.get("files"), dict):
            data["files"] = {}
        return data
    except (OSError, json.JSONDecodeError):
        return {"files": {}}


def save_state(instance_root: Path, state: dict[str, Any]) -> None:
    path = _state_path(instance_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def compare_instance(
    instance_root: Path,
    manifest: dict[str, Any],
    excluded_paths: list[str],
    auto_disable_extra_mods: bool = True,
) -> list[dict[str, Any]]:
    game_root = game_directory(instance_root)
    baseline = load_state(instance_root).get("files", {})
    remote_files: dict[str, dict[str, Any]] = {}
    actions: list[dict[str, Any]] = []
    for item in manifest.get("files", []):
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            raise ValueError("Server manifest contains an invalid file entry")
        relative = item["path"]
        try:
            normalized = normalize_rel_path(relative)
        except ValueError as exc:
            raise ValueError(f"Server manifest contains an unsafe path: {relative!r}") from exc
        if normalized != relative:
            raise ValueError(f"Server manifest path is not normalized: {relative!r}")
        digest = item.get("sha256")
        size = item.get("size")
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(char not in "0123456789abcdef" for char in digest.lower())
            or not isinstance(size, int)
            or isinstance(size, bool)
            or size < 0
        ):
            raise ValueError(f"Server manifest contains invalid metadata for {relative!r}")
        if relative in remote_files:
            raise ValueError(f"Server manifest contains duplicate path: {relative!r}")
        remote_files[relative] = item

    for relative, remote in sorted(remote_files.items()):
        if is_excluded(relative, excluded_paths):
            continue
        try:
            target = safe_join(game_root, relative)
        except ValueError:
            actions.append({
                "id": uuid.uuid4().hex[:10], "action": "conflict", "path": relative,
                "selected": False, "reason": "Path contains a symbolic link or unsafe component",
                "remote_hash": remote["sha256"], "size": remote.get("size", 0),
            })
            continue
        if target.is_symlink():
            actions.append({
                "id": uuid.uuid4().hex[:10], "action": "conflict", "path": relative,
                "selected": False, "reason": "Target is a symbolic link; manual review required",
                "remote_hash": remote["sha256"], "size": remote.get("size", 0),
            })
            continue
        disabled_target = target.with_name(target.name + ".disabled")
        source_disabled = False
        if not target.exists() and disabled_target.is_file() and not disabled_target.is_symlink():
            source_disabled = True
            local_hash = sha256_file(disabled_target)
        else:
            local_hash = sha256_file(target) if target.is_file() else None
        remote_hash = remote["sha256"]

        if local_hash == remote_hash:
            if source_disabled:
                action, selected, reason = "enable", True, "The server-managed mod is present but disabled"
            else:
                continue
        elif local_hash is None:
            action, selected, reason = "install", True, "File is missing locally"
        elif baseline.get(relative) == local_hash:
            action, selected, reason = "update", True, "Local file matches the last PackSync baseline"
        else:
            action, selected, reason = "conflict", False, "Local file was changed since the previous sync"

        actions.append({
            "id": uuid.uuid4().hex[:10], "action": action, "path": relative,
            "selected": selected, "reason": reason, "local_hash": local_hash,
            "remote_hash": remote_hash, "size": remote.get("size", 0),
            "source_disabled": source_disabled,
        })

    # Remove obsolete managed non-mod files only when their local content still
    # matches the last server baseline. Locally edited files become conflicts.
    for relative, old_hash in sorted(baseline.items()):
        if relative in remote_files or is_excluded(relative, excluded_paths):
            continue
        if relative.startswith("mods/") and relative.casefold().endswith(".jar"):
            continue  # Obsolete mods are handled by the automatic .jar.disabled rule.
        try:
            target = safe_join(game_root, relative)
        except ValueError:
            continue
        if not target.is_file() or target.is_symlink():
            continue
        local_hash = sha256_file(target)
        unchanged = local_hash == old_hash
        actions.append({
            "id": uuid.uuid4().hex[:10],
            "action": "remove" if unchanged else "conflict_keep",
            "path": relative,
            "selected": unchanged,
            "reason": (
                "File was removed from the server manifest"
                if unchanged else "Server removed this file; local copy was modified and will be kept"
            ),
            "local_hash": local_hash,
            "remote_hash": None,
            "size": target.stat().st_size,
        })

    if auto_disable_extra_mods:
        mods_dir = game_root / "mods"
        if mods_dir.is_dir() and not mods_dir.is_symlink():
            for local_path in sorted(mods_dir.rglob("*.jar")):
                if local_path.is_symlink() or not local_path.is_file():
                    continue
                relative = local_path.relative_to(game_root).as_posix()
                if is_excluded(relative, excluded_paths) or relative in remote_files:
                    continue
                disabled = local_path.with_name(local_path.name + ".disabled")
                if disabled.exists():
                    continue
                actions.append({
                    "id": uuid.uuid4().hex[:10], "action": "disable", "path": relative,
                    "selected": True, "reason": "Extra local mod is not present in the server manifest",
                    "local_hash": sha256_file(local_path), "remote_hash": None,
                    "size": local_path.stat().st_size,
                })
    return actions


def _make_restorepoint(instance_root: Path, touched: list[str], version: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    version_tag = "".join(char for char in version if char.isalnum() or char in ".-_")[:32] or "unknown"
    restorepoint = instance_root / "restorepoints" / f"{stamp}_{version_tag}"
    backup_root = restorepoint / "files"
    backup_root.mkdir(parents=True, exist_ok=True)
    records: dict[str, Any] = {}
    root = game_directory(instance_root)
    for relative in touched:
        source = safe_join(root, relative)
        restore_to = relative
        if not source.is_file():
            disabled_relative = relative + ".disabled"
            disabled_source = safe_join(root, disabled_relative)
            if disabled_source.is_file() and not disabled_source.is_symlink():
                source = disabled_source
                restore_to = disabled_relative
        existed = source.is_file() and not source.is_symlink()
        backup_relative = restore_to if existed else None
        if existed:
            destination = safe_join(backup_root, backup_relative)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
        records[relative] = {
            "existed": existed,
            "backup": backup_relative,
            "restore_to": restore_to if existed else None,
        }
    state_file = _state_path(instance_root)
    state_existed = state_file.is_file()
    if state_existed:
        shutil.copy2(state_file, restorepoint / "state.json")
    (restorepoint / "restore.json").write_text(
        json.dumps({
            "version": version,
            "files": records,
            "state_existed": state_existed,
        }, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return restorepoint


def restore_point(instance_root: Path, restorepoint: Path) -> list[str]:
    restore_root = (instance_root / "restorepoints").resolve()
    selected_point = restorepoint.resolve()
    try:
        selected_point.relative_to(restore_root)
    except ValueError as exc:
        raise ValueError("Restore point must be inside this instance's restorepoints directory") from exc
    if selected_point == restore_root or not selected_point.is_dir():
        raise ValueError("Invalid restore point directory")
    data = json.loads((selected_point / "restore.json").read_text(encoding="utf-8"))
    root = game_directory(instance_root)
    restored: list[str] = []
    for relative, info in data.get("files", {}).items():
        target = safe_join(root, relative)
        disabled = target.with_name(target.name + ".disabled")
        temporary = target.with_name(target.name + ".packsync-tmp")
        for candidate in (target, disabled, temporary):
            if candidate.exists() and candidate.is_file() and not candidate.is_symlink():
                candidate.unlink()
        if info.get("existed"):
            backup_relative = info["backup"]
            backup = safe_join(selected_point / "files", backup_relative)
            destination = safe_join(root, info.get("restore_to") or relative)
            if not backup.is_file():
                raise FileNotFoundError(f"Restorepoint backup is missing: {backup}")
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(backup, destination)
        restored.append(relative)
    state_file = _state_path(instance_root)
    saved_state = selected_point / "state.json"
    if data.get("state_existed") and saved_state.is_file():
        state_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(saved_state, state_file)
    elif not data.get("state_existed"):
        state_file.unlink(missing_ok=True)
    return restored


async def apply_actions(
    client: httpx.AsyncClient,
    server_url: str,
    token: str,
    instance_root: Path,
    pack_id: str,
    manifest: dict[str, Any],
    actions: list[dict[str, Any]],
    timeout: float = 30,
    parallel_downloads: int = 4,
) -> tuple[Path | None, list[str]]:
    selected = [
        item for item in actions
        if item.get("selected") and item["action"] != "conflict_keep"
    ]
    selected_downloads = [item for item in selected if item["action"] in ("install", "update", "conflict")]
    touched = [item["path"] for item in selected]
    if not touched:
        return None, []
    root = game_directory(instance_root)
    staging = instance_root / ".packsync" / "staging" / uuid.uuid4().hex
    staging.mkdir(parents=True, exist_ok=True)
    staged: dict[str, Path] = {}
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        semaphore = asyncio.Semaphore(max(1, parallel_downloads))

        async def download_one(item: dict[str, Any]) -> None:
            relative = item["path"]
            url_path = quote(relative, safe="/")
            url = f"{server_url.rstrip('/')}/api/v1/packs/{quote(pack_id, safe='')}/files/{url_path}"
            destination = safe_join(staging, relative)
            destination.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            async with semaphore:
                async with client.stream("GET", url, headers=headers, timeout=timeout) as response:
                    response.raise_for_status()
                    with destination.open("wb") as stream:
                        async for chunk in response.aiter_bytes(1024 * 1024):
                            digest.update(chunk)
                            stream.write(chunk)
            if digest.hexdigest() != item["remote_hash"]:
                raise ValueError(f"SHA-256 mismatch for {relative}")
            staged[relative] = destination

        await asyncio.gather(*(download_one(item) for item in selected_downloads))
        restorepoint = _make_restorepoint(instance_root, touched, str(manifest.get("version", "unknown")))
        try:
            for item in selected:
                relative = item["path"]
                target = safe_join(root, relative)
                if item["action"] == "disable":
                    disabled = target.with_name(target.name + ".disabled")
                    if target.is_file() and not target.is_symlink() and not disabled.exists():
                        target.rename(disabled)
                    continue
                if item["action"] == "enable":
                    disabled = target.with_name(target.name + ".disabled")
                    if disabled.is_file() and not disabled.is_symlink():
                        disabled.rename(target)
                    continue
                if item["action"] == "remove":
                    if target.is_file() and not target.is_symlink():
                        target.unlink()
                    continue
                if item["action"] not in ("install", "update", "conflict"):
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.is_symlink():
                    raise ValueError(f"Refusing to overwrite symbolic link: {relative}")
                if item.get("source_disabled"):
                    disabled = target.with_name(target.name + ".disabled")
                    if disabled.is_file() and not disabled.is_symlink():
                        disabled.unlink()
                temporary_target = target.with_name(target.name + ".packsync-tmp")
                shutil.copy2(staged[relative], temporary_target)
                temporary_target.replace(target)
            state = load_state(instance_root)
            file_state = state.setdefault("files", {})
            for item in selected:
                if item["action"] in ("install", "update", "conflict", "enable") and item.get("remote_hash"):
                    file_state[item["path"]] = item["remote_hash"]
                elif item["action"] == "remove":
                    file_state.pop(item["path"], None)
            state["pack_id"] = pack_id
            state["version"] = manifest.get("version")
            state["revision"] = manifest.get("revision")
            save_state(instance_root, state)
        except Exception:
            restore_point(instance_root, restorepoint)
            raise
        return restorepoint, [item["path"] for item in selected]
    finally:
        shutil.rmtree(staging, ignore_errors=True)


async def fetch_packs(client: httpx.AsyncClient, server_url: str, token: str, timeout: float) -> list[dict[str, Any]]:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    response = await client.get(f"{server_url.rstrip('/')}/api/v1/packs", headers=headers, timeout=timeout)
    response.raise_for_status()
    return response.json().get("packs", [])


async def fetch_manifest(
    client: httpx.AsyncClient, server_url: str, token: str,
    pack_id: str, channel: str, timeout: float,
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    response = await client.get(
        f"{server_url.rstrip('/')}/api/v1/packs/{quote(pack_id, safe='')}/manifest",
        params={"channel": channel}, headers=headers, timeout=timeout,
    )
    response.raise_for_status()
    return response.json()
