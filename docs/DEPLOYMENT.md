# Deployment guide

## 1. Prepare the server

Use Python 3.11+ and uv on the Linux host:

    uv sync
    uv run python server_main.py

The first launch creates server_config.json beside server_main.py and creates the configured data directories.

Before exposing the API publicly:
- replace the default token with a long random secret;
- copy the exact same token into each client's config.json;
- put the API behind HTTPS (for example, through an existing reverse proxy);
- expose only the PackSync API port through your firewall.

The server does not provide TLS termination itself.

## 2. Add a pack directory

By default, the server scans:

    server_data/packs/<pack_id>/

The contents of this folder should mirror the Minecraft game directory that will be synchronized. For a common layout:

    server_data/packs/komaru-neoforge-1211/
      .packsync.json
      mods/
      config/
      defaultconfigs/
      kubejs/
      resourcepacks/
      shaderpacks/

Copy templates/server/.packsync.json into the pack root and edit its pack ID, name, version and channel. The folder name must exactly match pack_id.

The server scans all files below each pack folder except paths listed in server_config.json. The default exclusions protect worlds, logs, screenshots and internal metadata. Change excluded_paths in server_config.json to customize the policy.

## 3. Choose publication mode

In server_config.json:

- watch: the server periodically compares file size and modification time, recalculating SHA-256 only for changed files. New file changes become available after the next watch interval.
- manual: the server serves the last published snapshot. After editing a pack, publish it explicitly:

      uv run python publish.py komaru-neoforge-1211

Omit the pack ID to publish every pack directory.

Pack metadata version should be increased when you want a human-readable release number. The content revision is generated automatically from metadata and file hashes.

## 4. Register client instances

Copy templates/client/pack-sync.json into the root of each XMCL instance (not inside its .minecraft folder). Set pack_id to the matching server directory name. Set channel to the server pack's channel.

The client config.json is created beside main.py or the packaged EXE on first launch. Set:

    {
      "server_url": "https://packs.example.net",
      "token": "the-same-secret-as-server_config",
      "instances_dir": "",
      "request_timeout_seconds": 30,
      "parallel_downloads": 4,
      "auto_disable_extra_mods": true,
      "excluded_paths": ["saves", "screenshots", "logs", "crash-reports", "options.txt", "servers.dat", "pack-sync.json", ".packsync", "restorepoints"]
    }

If instances_dir is empty, the Textual client tries common XMCL locations and asks for confirmation. A path can also be entered manually.

## 5. Synchronize safely

Close Minecraft before applying changes. PackSync downloads selected content to a staging directory, checks SHA-256, creates a restore point under the selected instance's restorepoints folder, then applies file operations.

Extra JAR files in mods that are absent from the server manifest are automatically renamed to .jar.disabled and shown in the completion report. They are not deleted.

To restore a prior state, choose the instance and select Restore point in the Textual interface.

## 6. Build a Windows client executable

Install the build dependency and run:

    uv sync --extra build
    uv run python build_client.py

The one-file EXE is written to dist/PackSync.exe. Keep config.json beside the EXE; PackSync creates it automatically when it is missing.
