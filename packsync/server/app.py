from __future__ import annotations

import asyncio
import hmac
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse

from packsync.config import SERVER_DEFAULTS, load_json_config
from packsync.server.core import (
    build_manifest,
    discover_pack_sources,
    load_latest_manifest,
    resolve_pack_file,
    write_manifest,
)


def load_server_settings() -> tuple[dict[str, Any], Path]:
    settings, config_path = load_json_config("server_config.json", SERVER_DEFAULTS)
    base = config_path.parent
    for key in ("packs_dir", "manifests_dir"):
        value = Path(settings[key])
        settings[key] = value if value.is_absolute() else (base / value).resolve()
    settings["packs_dir"].mkdir(parents=True, exist_ok=True)
    settings["manifests_dir"].mkdir(parents=True, exist_ok=True)
    settings["excluded_paths"] = list(settings.get("excluded_paths", []))
    if settings.get("publish_mode") not in ("watch", "manual"):
        raise ValueError("server_config.json: publish_mode must be 'watch' or 'manual'")
    return settings, config_path


def create_app(settings: dict[str, Any] | None = None) -> FastAPI:
    if settings is None:
        settings, _ = load_server_settings()
    assert settings is not None
    packs_dir = Path(settings["packs_dir"])
    manifests_dir = Path(settings["manifests_dir"])
    excluded = list(settings.get("excluded_paths", []))
    token = str(settings.get("token", ""))

    async def authorize(authorization: str | None = Header(default=None)) -> None:
        if not token:
            return
        supplied = authorization or ""
        prefix = "Bearer "
        if not supplied.startswith(prefix) or not hmac.compare_digest(supplied[len(prefix):], token):
            raise HTTPException(status_code=401, detail="Invalid or missing bearer token")

    def refresh_one(pack: dict[str, Any]) -> None:
        try:
            previous = load_latest_manifest(manifests_dir, pack["pack_id"])
        except (OSError, ValueError):
            previous = None
        manifest = build_manifest(Path(pack["_directory"]), excluded, previous)
        write_manifest(manifest, manifests_dir)

    async def watch_loop() -> None:
        while True:
            for pack in discover_pack_sources(packs_dir):
                try:
                    await asyncio.to_thread(refresh_one, pack)
                except (OSError, ValueError):
                    continue
            await asyncio.sleep(max(5, int(settings.get("watch_interval_seconds", 60))))

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        task = None
        if settings.get("publish_mode") == "watch":
            for pack in discover_pack_sources(packs_dir):
                try:
                    await asyncio.to_thread(refresh_one, pack)
                except (OSError, ValueError):
                    continue
            task = asyncio.create_task(watch_loop())
        yield
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    app = FastAPI(title="PackSync API", version="0.2.0", lifespan=lifespan)

    @app.get("/api/v1/status")
    async def status(_: None = Depends(authorize)) -> dict[str, Any]:
        return {"ok": True, "service": "packsync", "publish_mode": settings.get("publish_mode")}

    @app.get("/api/v1/packs")
    async def packs(_: None = Depends(authorize)) -> dict[str, Any]:
        published: list[dict[str, Any]] = []
        for source in discover_pack_sources(packs_dir):
            if settings.get("publish_mode") == "watch":
                try:
                    await asyncio.to_thread(refresh_one, source)
                except (OSError, ValueError):
                    continue
            try:
                current = load_latest_manifest(manifests_dir, source["pack_id"])
            except (OSError, ValueError):
                # In manual mode, a pack is not available until it has been published.
                continue
            public_metadata = {
                key: value for key, value in source.items() if key != "_directory"
            }
            published.append({
                **public_metadata,
                "version": current.get("version", source["version"]),
                "revision": current.get("revision"),
                "file_count": len(current.get("files", [])),
            })
        return {"packs": published}

    @app.get("/api/v1/packs/{pack_id}/manifest")
    async def manifest(
        pack_id: str,
        channel: str = "stable",
        _: None = Depends(authorize),
    ) -> dict[str, Any]:
        known = {
            item["pack_id"]: item for item in discover_pack_sources(packs_dir)
        }
        if pack_id not in known:
            raise HTTPException(status_code=404, detail="Unknown pack")
        if known[pack_id]["channel"] != channel:
            raise HTTPException(status_code=404, detail="Pack channel not found")
        if settings.get("publish_mode") == "watch":
            try:
                await asyncio.to_thread(refresh_one, known[pack_id])
            except (OSError, ValueError) as exc:
                raise HTTPException(status_code=500, detail=f"Cannot refresh manifest: {exc}") from exc
        try:
            return load_latest_manifest(manifests_dir, pack_id)
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/v1/packs/{pack_id}/files/{relative_path:path}")
    async def file_content(
        pack_id: str,
        relative_path: str,
        _: None = Depends(authorize),
    ) -> FileResponse:
        known = {
            item["pack_id"]: item for item in discover_pack_sources(packs_dir)
        }
        pack = known.get(pack_id)
        if pack is None:
            raise HTTPException(status_code=404, detail="Unknown pack")
        try:
            manifest_data = load_latest_manifest(manifests_dir, pack_id)
            expected = next(
                (item for item in manifest_data["files"] if item["path"] == relative_path),
                None,
            )
            if expected is None:
                raise HTTPException(
                    status_code=404,
                    detail="File is not part of the published manifest",
                )
            target = resolve_pack_file(Path(pack["_directory"]), relative_path)
            stat = target.stat()
            if stat.st_size != expected["size"] or (
                expected.get("mtime_ns") is not None
                and stat.st_mtime_ns != expected["mtime_ns"]
            ):
                raise HTTPException(
                    status_code=409,
                    detail="File changed; refresh the manifest and retry",
                )
            return FileResponse(
                target,
                filename=target.name,
                media_type="application/octet-stream",
            )
        except HTTPException:
            raise
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    return app
