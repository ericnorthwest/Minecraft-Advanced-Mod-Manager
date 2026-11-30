from __future__ import annotations

import uvicorn

from packsync.server.app import create_app, load_server_settings


def run() -> None:
    settings, _ = load_server_settings()
    application = create_app(settings)
    uvicorn.run(
        application,
        host=str(settings.get("host", "0.0.0.0")),
        port=int(settings.get("port", 8765)),
        reload=False,
    )
