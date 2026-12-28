"""Which edition of StockSmith this is: the real app, or "StockSmith Dev".

StockSmith Dev installs beside the real app, keeps its own data, and is cut off from the outside
world so that a copy of real data can be experimented on (see app/services/isolation.py).

Deliberately free of app imports: bootstrap.py needs it before app.config may be loaded.
"""

import os
import sys
from pathlib import Path

# Set by the Dev shell when it starts the backend, and by developers running from source.
EDITION_ENV = "STOCKSMITH_EDITION"
# Bundled into a Dev build of the backend by stocksmith-backend.spec, so the exe knows what it is
# even if it is started without the shell.
MARKER = "dev-edition"


def is_dev() -> bool:
    if os.environ.get(EDITION_ENV) == "dev":
        return True
    return bool(getattr(sys, "frozen", False)) and (Path(sys._MEIPASS) / MARKER).exists()  # type: ignore[attr-defined]
