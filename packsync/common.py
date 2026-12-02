from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

# pack-sync.json is the canonical passport. The dotted name remains readable
# for packs created by older PackSync versions.
PASSPORT_FILENAMES = ("pack-sync.json", ".packsync.json")
_PACK_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")


def validate_pack_id(value: object) -> str:
    """Return a safe, stable pack identifier read from a passport."""
    if not isinstance(value, str):
        raise ValueError("Pack passport must contain a string pack_id")
    pack_id = value.strip()
    if not _PACK_ID_PATTERN.fullmatch(pack_id) or pack_id in {".", ".."}:
        raise ValueError(f"Invalid pack_id in passport: {value!r}")
    return pack_id


def load_pack_passport(pack_dir: Path) -> tuple[dict[str, Any], Path]:
    """Load the passport from a pack root without inferring identity from its folder."""
    for filename in PASSPORT_FILENAMES:
        marker = pack_dir / filename
        if marker.is_symlink() or not marker.is_file():
            continue
        data = json.loads(marker.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"{marker} must contain a JSON object")
        return data, marker
    names = " or ".join(PASSPORT_FILENAMES)
    raise FileNotFoundError(f"No pack passport found in {pack_dir} (expected {names})")


def normalize_rel_path(value: str) -> str:
    normalized = value.replace("\\", "/")
    path = PurePosixPath(normalized)
    if (
        not normalized
        or normalized.startswith("/")
        or normalized.endswith("/")
        or path.is_absolute()
        or any(part in ("", ".", "..") or ":" in part or "\x00" in part for part in path.parts)
    ):
        raise ValueError(f"Unsafe relative path: {value!r}")
    return path.as_posix()


def safe_join(root: Path, relative: str) -> Path:
    rel = normalize_rel_path(relative)
    base = root.resolve()
    current = base
    for part in PurePosixPath(rel).parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"Refusing to follow symbolic link in managed path: {relative!r}")
    target = current.resolve(strict=False)
    try:
        target.relative_to(base)
    except ValueError as exc:
        raise ValueError(f"Path escapes managed directory: {relative!r}") from exc
    return target


def is_excluded(relative: str, excluded: Iterable[str]) -> bool:
    rel = normalize_rel_path(relative).casefold()
    segments = rel.split("/")
    for raw in excluded:
        item = str(raw).replace("\\", "/").strip("/").casefold()
        if item and (rel == item or rel.startswith(item + "/") or item in segments):
            return True
    return False


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()
