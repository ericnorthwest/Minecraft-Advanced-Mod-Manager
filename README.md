# PackSync

Git-like Minecraft modpack synchronizer for XMCL instances.

PackSync consists of:
- a Windows-friendly Textual client that discovers XMCL instances, compares files by SHA-256, previews a change plan, creates restore points, and applies selected updates;
- a FastAPI server that automatically discovers pack directories by their JSON passports, publishes manifests, and serves verified file content;
- an administrator publisher command for manual releases, with an optional server-side watch mode.

The client reads its runtime configuration from `config.json` next to `main.py` or the packaged executable. The server reads `server_config.json` next to `server_main.py`.

## Status

The current implementation uses the same `pack-sync.json` passport format on the server and in each XMCL instance. Pack directory names and launcher instance folder names are labels/storage locations only; they are never used as pack IDs. See [the architecture](docs/ARCHITECTURE.md) and [deployment guide](docs/DEPLOYMENT.md).

## Quick start

### Client

```bash
uv sync
uv run python main.py
```

On first launch, PackSync writes `config.json` beside the entry point. Edit `server_url` and optionally `instances_dir`.

Each managed XMCL instance needs a `pack-sync.json` passport in its instance root (next to the launcher's instance files, not necessarily inside `.minecraft`):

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

The client matches instances to server packs using only `pack_id` and `channel` from this file. You can rename the XMCL instance folder freely.

### Server

```bash
uv sync
uv run python server_main.py
```

On first launch, `server_config.json` is created. The default pack root is `./server_data/packs` beside the server entry point. Create any folder for each build, put the distributable game files inside it, and place a `pack-sync.json` passport at its root.

For example, the folder name deliberately does not match the passport ID:

```text
server_data/
  packs/
    production-build-december/
      pack-sync.json
      mods/
      config/
      defaultconfigs/
      kubejs/
```

The server discovers the build using `pack_id` inside the passport, then hosts files from the actual folder it discovered. A passport is required; the server no longer infers an ID from a directory name. Existing `.packsync.json` passports are still accepted for migration, but new builds should use `pack-sync.json`.

For automatic publication, keep `publish_mode` set to `watch` in `server_config.json`. To publish manually, set it to `manual` and use the ID from the passport:

```bash
uv run python publish.py komaru-neoforge-1211
```

Omit the ID to publish every uniquely identified build. If multiple folders contain the same `pack_id`, the server ignores that ID rather than serving an ambiguous build.

## Safety

- Client updates are planned before being applied.
- Replaced files are copied to an instance-local `restorepoints/` directory.
- Downloads are staged and SHA-256 verified before installation.
- Unmanaged local files are left untouched. Previously managed files removed from the server manifest are deleted only when their local hash still matches the previous baseline; locally modified files are preserved as conflicts. Extra `.jar` files in `mods/` are renamed to `.jar.disabled` and reported.
- Personal folders such as `saves/`, `screenshots/`, `logs/` and launcher options are excluded by default.
- The root passport is registration metadata and is never sent as a game file.
- Stop Minecraft before synchronizing an instance.

## Build a Windows EXE

On Windows:

```bash
uv sync --extra build
uv run python build_client.py
```

The executable is written to `dist/PackSync.exe`. Keep `config.json` beside it; the client creates that file on first launch.

## Development

Python 3.11+ and uv are recommended.

```bash
uv sync --extra dev
uv run python -m compileall -q packsync
uv run pytest -q
```
