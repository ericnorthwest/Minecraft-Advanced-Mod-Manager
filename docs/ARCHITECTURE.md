# PackSync architecture

## Layout

- Client runtime settings: config.json beside main.py or the frozen EXE.
- Server runtime settings: server_config.json beside server_main.py.
- Server packs: server_data/packs/<pack_id>/.
- Published snapshots: server_data/manifests/<pack_id>/latest.json and releases/.
- Client baseline: <instance>/.packsync/state.json.
- Client backups: <instance>/restorepoints/<timestamp>_<version>/.

## Pack registration

Client instance root contains pack-sync.json:

    {
      "schema": 1,
      "pack_id": "komaru-neoforge-1211",
      "channel": "stable"
    }

Server pack root contains .packsync.json:

    {
      "pack_id": "komaru-neoforge-1211",
      "name": "Komaru",
      "version": "1.0.0",
      "channel": "stable",
      "minecraft": "1.21.1",
      "loader": "neoforge"
    }

The server-side folder name must exactly match pack_id. The content under that folder mirrors the distributable game-directory layout. The metadata file is not sent to clients.

## Publication modes

- watch: the server re-scans pack folders periodically and refreshes the published snapshot.
- manual: manifests are immutable snapshots until an administrator runs python publish.py [pack_id].

## Manifest protocol

Each file entry contains a normalized relative POSIX path, byte size and SHA-256 digest. The client downloads only missing or changed files and verifies the digest before applying.

## Conflict model

The client stores the last server-provided SHA-256 for each path in .packsync/state.json.
- If the local file still matches the previous baseline, it is a clean update.
- If the local file differs from the baseline, the update is a conflict and is unchecked by default.
- If the file is absent, it is an install.

Extra local JARs in mods/ that are not in the server manifest are selected for automatic renaming to .jar.disabled. Other files that are not in the server manifest are left untouched.

## Restore points and transaction flow

1. Download selected update files into .packsync/staging/.
2. Verify each downloaded byte stream with SHA-256.
3. Create a restore point containing every selected path before mutation.
4. Apply file replacements using temporary sibling files and atomic replacement.
5. Update the baseline state only for successfully applied server files.
6. On an application error, restore from the just-created restore point.

Minecraft must be closed before synchronization. A later milestone should add process detection and a stronger transaction journal for power-loss recovery.

## Security notes

- The API uses an optional bearer token. Set a long random token before exposing the server to the internet.
- Paths are normalized and checked to remain within their managed root.
- Server symlinks are skipped; client symlink targets are not overwritten.
- Personal content is excluded by default. Keep worlds and screenshots out of server pack roots.
