# PackSync architecture

## Layout

- Client runtime settings: `config.json` beside `main.py` or the frozen EXE.
- Server runtime settings: `server_config.json` beside `server_main.py`.
- Server pack storage: `server_data/packs/<any-folder-name>/`.
- Published snapshots: `server_data/manifests/<pack_id>/latest.json` and `releases/`.
- Client baseline: `<instance>/.packsync/state.json`.
- Client backups: `<instance>/restorepoints/<timestamp>_<version>/`.

## Pack passport and identity

Both server build folders and client launcher instances use the same root-level `pack-sync.json` passport:

```json
{
  "schema": 1,
  "pack_id": "komaru-neoforge-1211",
  "name": "Komaru",
  "version": "1.0.0",
  "channel": "stable",
  "minecraft": "1.21.1",
  "loader": "neoforge",
  "description": "NeoForge 1.21.1 server pack"
}
```

The passport's `pack_id` is the only identity key. The server scans each direct child directory of `packs_dir`, reads its passport, and remembers the real directory path separately from its ID. It does not derive IDs from folder names. The client scans the selected XMCL `instances` directory and reads each instance's passport; the launcher folder name is displayed only as a local label. Matching uses `pack_id` plus `channel`.

The server requires a valid passport and a safe ID (letters, digits, dot, underscore and hyphen). It ignores duplicate IDs because they would make file routing ambiguous. The passport itself is not included in the published file manifest. The legacy server-side filename `.packsync.json` remains readable during migration; new packs should use `pack-sync.json`.

## Publication modes

- watch: the server re-scans pack folders periodically and refreshes the published snapshot.
- manual: manifests are immutable snapshots until an administrator runs `python publish.py [pack_id]`.

## Manifest protocol

Each file entry contains a normalized relative POSIX path, byte size and SHA-256 digest. The client downloads only missing or changed files and verifies the digest before applying.

## Conflict model

The client stores the last server-provided SHA-256 for each path in `.packsync/state.json`.
- If the local file still matches the previous baseline, it is a clean update.
- If the local file differs from the baseline, the update is a conflict and is unchecked by default.
- If the file is absent, it is an install.

Extra local JARs in `mods/` that are not in the server manifest are selected for automatic renaming to `.jar.disabled`. Other files that are not in the server manifest are left untouched.

## Restore points and transaction flow

1. Download selected update files into `.packsync/staging/`.
2. Verify each downloaded byte stream with SHA-256.
3. Create a restore point containing every selected path before mutation.
4. Apply file replacements using temporary sibling files and atomic replacement.
5. Update the baseline state only for successfully applied server files.
6. On an application error, restore from the just-created restore point.

Minecraft must be closed before synchronization. A later milestone should add process detection and a stronger transaction journal for power-loss recovery.

## Security notes

- The API uses an optional bearer token. Set a long random token before exposing the server to the internet.
- Passport IDs are validated before they are used in manifest paths or API routing.
- Paths are normalized and checked to remain within their managed root.
- Server symlinks are skipped; client symlink targets are not overwritten.
- Personal content is excluded by default. Keep worlds and screenshots out of server pack roots.
