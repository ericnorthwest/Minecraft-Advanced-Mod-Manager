from __future__ import annotations

import hashlib
from pathlib import Path, PurePosixPath
from typing import Iterable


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
