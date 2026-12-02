from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from packsync.server.app import create_app


def test_server_serves_files_from_passport_folder(tmp_path: Path) -> None:
    packs_dir = tmp_path / "packs"
    source_dir = packs_dir / "folder-name-is-not-the-pack-id"
    mods_dir = source_dir / "mods"
    mods_dir.mkdir(parents=True)
    manifests_dir = tmp_path / "manifests"
    manifests_dir.mkdir()

    passport = {
        "schema": 1,
        "pack_id": "id-defined-in-json",
        "name": "Example",
        "version": "1.0.0",
        "channel": "stable",
    }
    (source_dir / "pack-sync.json").write_text(
        json.dumps(passport), encoding="utf-8"
    )
    (mods_dir / "required.jar").write_bytes(b"served from discovered folder")

    app = create_app({
        "packs_dir": packs_dir,
        "manifests_dir": manifests_dir,
        "excluded_paths": [],
        "token": "",
        "publish_mode": "watch",
        "watch_interval_seconds": 60,
    })

    with TestClient(app) as client:
        listing = client.get("/api/v1/packs")
        assert listing.status_code == 200
        assert [pack["pack_id"] for pack in listing.json()["packs"]] == [
            "id-defined-in-json"
        ]

        downloaded = client.get(
            "/api/v1/packs/id-defined-in-json/files/mods/required.jar"
        )
        assert downloaded.status_code == 200
        assert downloaded.content == b"served from discovered folder"
