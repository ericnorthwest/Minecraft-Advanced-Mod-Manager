from __future__ import annotations

import json
from pathlib import Path

from packsync.common import normalize_rel_path, safe_join
from packsync.client.sync import compare_instance
from packsync.server.core import build_manifest


def test_rejects_path_traversal(tmp_path: Path) -> None:
    try:
        safe_join(tmp_path, "../outside")
    except ValueError:
        pass
    else:
        raise AssertionError("path traversal should be rejected")


def test_manifest_and_extra_mod_plan(tmp_path: Path) -> None:
    server_pack = tmp_path / "server_pack"
    client_instance = tmp_path / "client_instance"
    (server_pack / "mods").mkdir(parents=True)
    (client_instance / "mods").mkdir(parents=True)
    (server_pack / ".packsync.json").write_text(json.dumps({
        "pack_id": "example", "name": "Example", "version": "1.0.0",
    }), encoding="utf-8")
    (server_pack / "mods" / "required.jar").write_bytes(b"required")
    (client_instance / "mods" / "extra.jar").write_bytes(b"extra")
    manifest = build_manifest(server_pack, [".packsync.json"])
    actions = compare_instance(
        client_instance, manifest, ["saves", "restorepoints", ".packsync"],
        auto_disable_extra_mods=True,
    )
    assert any(item["action"] == "install" and item["path"] == "mods/required.jar" for item in actions)
    assert any(item["action"] == "disable" and item["path"] == "mods/extra.jar" for item in actions)


def test_normalized_path() -> None:
    assert normalize_rel_path("mods\\foo.jar") == "mods/foo.jar"
