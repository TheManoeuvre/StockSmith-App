"""Whether other devices on the local network can reach this backend.

Off by default. The choice is a small marker file in the data directory, read once by
app/__main__.py before uvicorn binds — so changing it takes effect at the next start, the same
shape as switching to the sample workspace (see bootstrap.py).
"""

import ipaddress
import json
import logging
import os
import secrets
import socket

from app import bootstrap
from app.config import settings

MARKER = "network.json"
# Set by app/__main__.py to what the running process actually bound to. Absent in the
# `uv run uvicorn` dev loop, where nothing at start-up reads the marker.
ACTIVE_ENV = "STOCKSMITH_NETWORK_ACCESS"


def _marker_path():
    return bootstrap.data_dir() / MARKER


def is_enabled() -> bool:
    """The saved choice. Anything unreadable counts as off."""
    try:
        return json.loads(_marker_path().read_text(encoding="utf-8")).get("enabled") is True
    except (OSError, ValueError, AttributeError):
        return False


def set_enabled(enabled: bool) -> None:
    path = _marker_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"enabled": enabled}), encoding="utf-8")


def bind_host() -> str:
    """Called once at start-up: picks the address to listen on and records the outcome."""
    enabled = is_enabled()
    os.environ[ACTIVE_ENV] = "on" if enabled else "off"
    return "0.0.0.0" if enabled else "127.0.0.1"


def can_change() -> bool:
    return ACTIVE_ENV in os.environ


def is_active() -> bool:
    return os.environ.get(ACTIVE_ENV) == "on"


def lan_addresses() -> list[str]:
    """This computer's private IPv4 addresses, the most likely one first."""
    found: list[str] = []
    try:
        # Connecting a UDP socket sends nothing; it only asks the OS which interface it would use.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))
            found.append(probe.getsockname()[0])
    except OSError:
        pass
    try:
        found.extend(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        logging.getLogger("stocksmith").info("Could not list this computer's addresses")

    usable: list[str] = []
    for address in found:
        ip = ipaddress.ip_address(address)
        if ip.is_private and not ip.is_loopback and not ip.is_link_local and address not in usable:
            usable.append(address)
    return usable


def rotate_password() -> str:
    """Replace the shared password, so every device that has the old one is signed out."""
    from app.deps import reset_auth_cache
    from app.security import hash_password

    path = bootstrap.config_path()
    config = json.loads(path.read_text(encoding="utf-8"))
    password = secrets.token_urlsafe(18)
    config["shared_password"] = password
    config["shared_password_hash"] = hash_password(password)
    # Write-then-rename: a half-written config.json would stop the app from starting.
    staged = path.with_name(path.name + ".tmp")
    staged.write_text(json.dumps(config, indent=2), encoding="utf-8")
    os.replace(staged, path)
    settings.shared_password_hash = config["shared_password_hash"]
    reset_auth_cache()
    return password
