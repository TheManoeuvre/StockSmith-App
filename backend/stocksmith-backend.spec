# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the packaged StockSmith backend.

Onefile, not onedir: onedir requires its companion `_internal/` folder to sit as a true
filesystem sibling of the exe, which Tauri's sidecar mechanism can't guarantee — the
`externalBin` convention copies only the one named file, and dev-mode testing confirmed
`resources` lands it in a different directory (`target/debug/binaries/_internal/`) than
the sidecar exe (`target/debug/stocksmith-backend.exe`), which breaks PyInstaller's
bootloader. Onefile self-extracts everything (DLLs, alembic.ini, alembic/versions/*.py)
into a per-run temp dir at startup, so there's no companion folder to keep adjacent at
all — `app.bootstrap._backend_root()` already resolves `sys._MEIPASS` uniformly, which
PyInstaller sets for onefile's temp-extraction dir the same way it does for onedir.

Build with:
    uv run pyinstaller stocksmith-backend.spec
Output lands at dist/stocksmith-backend.exe (single file).
"""

import os

from PyInstaller.utils.hooks import collect_data_files

datas = [
    ("alembic.ini", "."),
    ("alembic/env.py", "alembic"),
    ("alembic/script.py.mako", "alembic"),
    ("alembic/versions", "alembic/versions"),
    # text_unidecode's transliteration table (data.bin) is read at import time via
    # pkgutil.get_data — being pure data, not a .py file, it's invisible to PyInstaller's
    # hiddenimports and must be collected explicitly or every slugify() call crashes.
    *collect_data_files("text_unidecode"),
]

# release.yml writes this from the PUSHOVER_APP_API_TOKEN repo secret immediately before
# this build, so it only exists in CI — an ordinary local `build.ps1` run has no such
# file, and the packaged exe it produces simply has Pushover delivery unavailable, same
# as an unconfigured dev .env. See app.bootstrap._load_packaged_pushover_token, which
# reads this back out of the frozen bundle at startup.
# A "StockSmith Dev" build: mark the exe so it uses its own data and contacts no stores
# (app/edition.py), and leave out the notification token.
dev_edition = os.environ.get("STOCKSMITH_EDITION") == "dev"
if dev_edition:
    os.makedirs("build", exist_ok=True)
    with open("build/dev-edition", "w") as marker:
        marker.write("dev")
    datas.append(("build/dev-edition", "."))

if os.path.exists(".env.packaging") and not dev_edition:
    datas.append((".env.packaging", "."))

# The web UI that phones and tablets load from this backend (app/web.py). build.ps1 builds it
# first; without it the packaged app would offer network access that shows nothing.
if not os.path.exists("../frontend/dist/index.html"):
    raise SystemExit("frontend/dist is missing: run `npm run build` in frontend/ first (build.ps1 does).")
datas.append(("../frontend/dist", "web"))

a = Analysis(
    ["app/__main__.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=[
        # Uvicorn resolves these by string name at runtime — PyInstaller's static
        # import scan can't see them.
        "uvicorn.logging",
        "uvicorn.loops.auto",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan.on",
        # DB driver + dialect used only via the DATABASE_URL string, never a direct
        # `import aiosqlite` anywhere in app code.
        "aiosqlite",
        "sqlalchemy.dialects.sqlite",
        # python-slugify (used for product/material folder names) resolves its
        # transliteration backend with importlib.import_module('unidecode' /
        # 'text_unidecode') at call time, not a static import — PyInstaller's scan
        # misses it, which crashed asset-from-URL import with ModuleNotFoundError.
        "text_unidecode",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="stocksmith-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)
