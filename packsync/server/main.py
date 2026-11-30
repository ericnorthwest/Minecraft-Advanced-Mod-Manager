from __future__ import annotations

import uvicorn

from packsync.server.app import load_server_settings


def run() -> None:
    settings, _ = load_server_settings()
    uvicorn.run(
        "packsync.server.app:app",
        host=str(settings.get("host", "0.0.0.0")),
        port=int(settings.get("port", 8765)),
        reload=False,
    )
