# PackSync

Git-like Minecraft modpack synchronizer for XMCL instances.

PackSync consists of:
- a Windows-friendly Textual client that discovers XMCL instances, compares files by SHA-256, previews a change plan, creates restore points, and applies selected updates;
- a FastAPI server that publishes one or more pack directories as manifests and serves verified file content;
- an administrator publisher command for manual releases, with an optional server-side watch mode.

The client reads its runtime configuration from `config.json` next to `main.py` or the packaged executable. The server reads `server_config.json` next to `server_main.py`.

## Status

First implementation is in place: the Textual client, FastAPI server, SHA-256 manifests, selected update plans, local mod disabling, conflict protection and restore points. It is an early development build, so test it on a copy of an instance before using it with an active modpack. See [the architecture](docs/ARCHITECTURE.md) and [deployment guide](docs/DEPLOYMENT.md).

## Quick start

### Client

```bash
uv sync
uv run python main.py
```

On first launch, PackSync writes `config.json` beside the entry point. Edit `server_url` and optionally `instances_dir`.

Each managed XMCL instance needs a `pack-sync.json` file in its instance root:

```json
{
  "schema": 1,
  "pack_id": "komaru-neoforge-1211",
  "channel": "stable"
}
```

### Server

```bash
uv sync
uv run python server_main.py
```

On first launch, `server_config.json` is created. The default pack root is `./server_data/packs` beside the server entry point. Create a folder for each pack ID and place the distributable instance files inside it. Add a `.packsync.json` metadata file to each pack folder.

For example:

```text
server_data/
  packs/
    komaru-neoforge-1211/
      .packsync.json
      mods/
      config/
      defaultconfigs/
      kubejs/
```

For automatic publication, keep publish_mode set to watch in server_config.json. To publish manually, set publish_mode to manual and use:

```bash
uv run python publish.py komaru-neoforge-1211
```

## Safety

- Client updates are planned before being applied.
- Replaced files are copied to an instance-local `restorepoints/` directory.
- Downloads are staged and SHA-256 verified before installation.
- Unmanaged local files are left untouched. Previously managed files removed from the server manifest are deleted only when their local hash still matches the previous baseline; locally modified files are preserved as conflicts. Extra `.jar` files in `mods/` are renamed to `.jar.disabled` and reported.
- Personal folders such as `saves/`, `screenshots/`, `logs/` and launcher options are excluded by default.
- Stop Minecraft before synchronizing an instance.

## Build a Windows EXE

On Windows:

```bash
uv sync --extra build
uv run python build_client.py
```

The executable is written to dist/PackSync.exe. Keep config.json beside it; the client creates that file on first launch.

## Development

Python 3.11+ and uv are recommended.

```bash
uv sync --extra dev
uv run python -m compileall -q packsync
uv run pytest -q
```
