from __future__ import annotations

import argparse
from pathlib import Path

from packsync.server.app import load_server_settings
from packsync.server.core import (
    build_manifest,
    discover_pack_sources,
    load_latest_manifest,
    write_manifest,
)


def publish(pack_id: str | None = None) -> list[Path]:
    settings, _ = load_server_settings()
    packs_dir = Path(settings["packs_dir"])
    manifests_dir = Path(settings["manifests_dir"])
    excluded = list(settings.get("excluded_paths", []))
    available = discover_pack_sources(packs_dir)
    if pack_id:
        available = [item for item in available if item["pack_id"] == pack_id]
    if not available:
        raise SystemExit(f"No matching pack found: {pack_id or '(none)'}")
    written = []
    for item in available:
        try:
            previous = load_latest_manifest(manifests_dir, item["pack_id"])
        except (OSError, ValueError):
            previous = None
        manifest = build_manifest(Path(item["_directory"]), excluded, previous)
        written.append(write_manifest(manifest, manifests_dir))
        print(f"Published {item['pack_id']} {manifest['version']} ({len(manifest['files'])} files)")
        print(f"  source folder: {Path(item['_directory']).name}")
        print(f"  revision: {manifest['revision']}")
        print(f"  manifest: {written[-1]}")
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description="Publish PackSync pack manifest(s)")
    parser.add_argument("pack_id", nargs="?", help="Pack ID from pack-sync.json; omit to publish every pack")
    args = parser.parse_args()
    publish(args.pack_id)


if __name__ == "__main__":
    main()
