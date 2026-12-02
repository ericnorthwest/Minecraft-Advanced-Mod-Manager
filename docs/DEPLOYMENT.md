# Deployment guide

## 1. Prepare the server

Use Python 3.11+ and uv on the Linux host:

```bash
uv sync
uv run python server_main.py
```

The first launch creates `server_config.json` beside `server_main.py` and creates the configured data directories.

Before exposing the API publicly:
- replace the default token with a long random secret;
- copy the exact same token into each client's `config.json`;
- put the API behind HTTPS (for example, through an existing reverse proxy);
- expose only the PackSync API port through your firewall.

The server does not provide TLS termination itself.

## 2. Add a build

By default, the server scans every direct child directory of:

```text
server_data/packs/
```

A build folder can have any name. Put the distributable Minecraft game files and a root-level `pack-sync.json` passport inside it:

```text
server_data/packs/
  my-custom-folder-name/
    pack-sync.json
    mods/
    config/
    defaultconfigs/
    kubejs/
    resourcepacks/
    shaderpacks/
```

Example passport:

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

The server uses `pack_id` from this JSON as the public ID and stores the actual folder path separately. Do not rename `pack_id` to match the folder name. The passport is not sent to clients. Old server folders containing `.packsync.json` are still recognized.

The server scans all files below each build folder except paths listed in `server_config.json`. The passport is always excluded, even if the exclusion list is customized. The default exclusions protect worlds, logs, screenshots and internal metadata.

## 3. Choose publication mode

In `server_config.json`:

- `watch`: the server periodically compares file size and modification time, recalculating SHA-256 only for changed files. New file changes become available after the next watch interval.
- `manual`: the server serves the last published snapshot. After editing a build, publish it explicitly using its passport ID:

```bash
uv run python publish.py komaru-neoforge-1211
```

Omit the pack ID to publish every uniquely identified build. If two folders use the same ID, neither is published until the duplicate is resolved.

Increase the passport's `version` when you want a human-readable release number. The content revision is generated automatically from metadata and file hashes.

## 4. Register client instances

Copy the same `pack-sync.json` passport into the root of each XMCL instance (next to that instance's launcher files, not inside `.minecraft` by default). Keep the same `pack_id` and `channel` as the server build. The XMCL instance folder may have any name; the client uses the JSON passport for matching.

The client config.json is created beside `main.py` or the packaged EXE on first launch. Set:

```json
{
  "server_url": "https://packs.example.net",
  "token": "the-same-secret-as-server_config",
  "instances_dir": "",
  "request_timeout_seconds": 30,
  "parallel_downloads": 4,
  "auto_disable_extra_mods": true,
  "excluded_paths": ["saves", "screenshots", "logs", "crash-reports", "options.txt", "servers.dat", "pack-sync.json", ".packsync.json", ".packsync", "restorepoints"]
}
```

If `instances_dir` is empty, the Textual client tries common XMCL locations and asks for confirmation. A path can also be entered manually.

## 5. Synchronize safely

Close Minecraft before applying changes. PackSync downloads selected content to a staging directory, checks SHA-256, creates a restore point under the selected instance's `restorepoints` folder, then applies file operations.

Extra JAR files in `mods` that are absent from the server manifest are automatically renamed to `.jar.disabled` and shown in the completion report. They are not deleted.

To restore a prior state, choose the instance and select Restore point in the Textual interface.

## 6. Build a Windows client executable

Install the build dependency and run:

```bash
uv sync --extra build
uv run python build_client.py
```

The one-file EXE is written to `dist/PackSync.exe`. Keep `config.json` beside the EXE; PackSync creates it automatically when it is missing.
