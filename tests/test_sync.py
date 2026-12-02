from __future__ import annotations

import json
from pathlib import Path

from packsync.common import normalize_rel_path, safe_join
from packsync.client.discovery import load_instances
from packsync.client.sync import (
    _make_restorepoint, compare_instance, load_state, restore_point, save_state,
)
from packsync.server.core import build_manifest, discover_pack_sources, discover_packs


def test_rejects_path_traversal(tmp_path: Path) -> None:
    for value in ("../outside", "/etc/passwd", "C:/Windows/win.ini", "mods/../../outside"):
        try:
            safe_join(tmp_path, value)
        except ValueError:
            pass
        else:
            raise AssertionError(f"path traversal should be rejected: {value}")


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


def test_disabled_server_mod_is_offered_for_reenable(tmp_path: Path) -> None:
    instance = tmp_path / "instance"
    mods = instance / "mods"
    mods.mkdir(parents=True)
    (mods / "managed.jar.disabled").write_bytes(b"same bytes")
    manifest = {
        "files": [{
            "path": "mods/managed.jar",
            "size": len(b"same bytes"),
            "sha256": __import__("hashlib").sha256(b"same bytes").hexdigest(),
        }]
    }
    actions = compare_instance(instance, manifest, [], auto_disable_extra_mods=False)
    assert len(actions) == 1
    assert actions[0]["action"] == "enable"
    assert actions[0]["selected"] is True


def test_restorepoint_restores_disabled_name_and_baseline(tmp_path: Path) -> None:
    instance = tmp_path / "instance"
    mods = instance / "mods"
    mods.mkdir(parents=True)
    disabled = mods / "local.jar.disabled"
    disabled.write_bytes(b"old local mod")
    old_state = {"pack_id": "example", "files": {"mods/local.jar": "old-hash"}}
    save_state(instance, old_state)

    point = _make_restorepoint(instance, ["mods/local.jar"], "1.0.0")
    disabled.rename(mods / "local.jar")
    save_state(instance, {"pack_id": "example", "files": {"mods/local.jar": "new-hash"}})

    restored = restore_point(instance, point)
    assert restored == ["mods/local.jar"]
    assert disabled.read_bytes() == b"old local mod"
    assert not (mods / "local.jar").exists()
    assert load_state(instance) == old_state


def test_manifest_revision_includes_metadata(tmp_path: Path) -> None:
    pack = tmp_path / "example"
    pack.mkdir()
    metadata = pack / ".packsync.json"
    metadata.write_text(json.dumps({"pack_id": "example", "version": "1.0.0"}), encoding="utf-8")
    first = build_manifest(pack, [".packsync.json"])
    metadata.write_text(json.dumps({"pack_id": "example", "version": "1.1.0"}), encoding="utf-8")
    second = build_manifest(pack, [".packsync.json"], first)
    assert first["revision"] != second["revision"]


def test_normalized_path() -> None:
    assert normalize_rel_path("mods\\foo.jar") == "mods/foo.jar"


def test_removed_unchanged_managed_file_is_planned_for_removal(tmp_path: Path) -> None:
    instance = tmp_path / "instance"
    config = instance / "config"
    config.mkdir(parents=True)
    old_file = config / "old-client.toml"
    old_file.write_text("managed value", encoding="utf-8")
    old_hash = __import__("hashlib").sha256(b"managed value").hexdigest()
    save_state(instance, {"files": {"config/old-client.toml": old_hash}})
    actions = compare_instance(
        instance, {"files": []}, ["saves", "restorepoints", ".packsync"],
        auto_disable_extra_mods=False,
    )
    assert len(actions) == 1
    assert actions[0]["action"] == "remove"
    assert actions[0]["selected"] is True


def test_modified_file_removed_from_server_is_preserved(tmp_path: Path) -> None:
    instance = tmp_path / "instance"
    config = instance / "config"
    config.mkdir(parents=True)
    local_file = config / "custom.toml"
    local_file.write_text("my local value", encoding="utf-8")
    save_state(instance, {"files": {"config/custom.toml": "not-the-local-hash"}})
    actions = compare_instance(
        instance, {"files": []}, ["saves", "restorepoints", ".packsync"],
        auto_disable_extra_mods=False,
    )
    assert len(actions) == 1
    assert actions[0]["action"] == "conflict_keep"
    assert actions[0]["selected"] is False


def test_server_discovers_pack_by_passport_not_folder_name(tmp_path: Path) -> None:
    packs_dir = tmp_path / "packs"
    source = packs_dir / "folder-name-is-irrelevant"
    (source / "mods").mkdir(parents=True)
    passport = {
        "schema": 1,
        "pack_id": "public-pack-id",
        "name": "Example pack",
        "channel": " stable ",
        "version": "2.0.0",
    }
    (source / "pack-sync.json").write_text(json.dumps(passport), encoding="utf-8")
    (source / "mods" / "example.jar").write_bytes(b"mod")

    packs = discover_packs(packs_dir)
    assert len(packs) == 1
    assert packs[0]["pack_id"] == "public-pack-id"
    assert packs[0]["channel"] == "stable"
    sources = discover_pack_sources(packs_dir)
    assert sources[0]["_directory"] == source.resolve()

    manifest = build_manifest(source, [])
    assert manifest["pack_id"] == "public-pack-id"
    assert [item["path"] for item in manifest["files"]] == ["mods/example.jar"]
    assert all(item["path"] != "pack-sync.json" for item in manifest["files"])


def test_client_matches_instance_using_passport_not_folder_name(tmp_path: Path) -> None:
    instances_dir = tmp_path / "instances"
    instance = instances_dir / "Totally-Renamed-Launcher-Folder"
    instance.mkdir(parents=True)
    (instance / "pack-sync.json").write_text(json.dumps({
        "schema": 1,
        "pack_id": "server-defined-id",
        "channel": "beta",
    }), encoding="utf-8")

    found = load_instances(instances_dir)
    assert len(found) == 1
    assert found[0].name == "Totally-Renamed-Launcher-Folder"
    assert found[0].pack_id == "server-defined-id"
    assert found[0].channel == "beta"


def test_duplicate_server_pack_ids_are_not_published(tmp_path: Path) -> None:
    packs_dir = tmp_path / "packs"
    for folder_name in ("first-folder", "second-folder"):
        folder = packs_dir / folder_name
        folder.mkdir(parents=True)
        (folder / "pack-sync.json").write_text(json.dumps({
            "pack_id": "duplicate-id",
        }), encoding="utf-8")
    assert discover_packs(packs_dir) == []
