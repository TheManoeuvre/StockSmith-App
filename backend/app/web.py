"""Serves the built web UI, so a phone or tablet on the network can open StockSmith in a browser.

The desktop window does not use this: it loads its own copy of the UI from inside the app.
"""

import os
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse


def web_dir() -> Path | None:
    """The bundled build in a packaged app; STOCKSMITH_WEB_DIR when running from source."""
    if override := os.environ.get("STOCKSMITH_WEB_DIR"):
        candidate = Path(override)
    elif getattr(sys, "frozen", False):
        candidate = Path(sys._MEIPASS) / "web"  # type: ignore[attr-defined]
    else:
        return None
    return candidate if (candidate / "index.html").is_file() else None


def mount_web_ui(app: FastAPI, directory: Path) -> None:
    """Must be called after every API route is registered: this one matches anything."""
    root = directory.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    async def web_ui(path: str) -> FileResponse:
        # A mistyped API address should say so, not answer with a web page.
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        target = (root / path).resolve()
        if target.is_relative_to(root) and target.is_file() and target.name != "index.html":
            return FileResponse(target)
        # Every other address is a page inside the app. Never cached, so a phone picks up a new
        # version after the PC updates.
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})
