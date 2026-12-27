"""Keeps StockSmith Dev from touching anything real.

A restored copy of real data carries store connections, auto-sync switches, a phone notification
key and a second backup folder. Any of them, left in place, lets a test copy change live
listings, buzz a phone or delete real backups. Two independent defences:

1. `scrub_database` removes them at every start, after a restore has been applied.
2. `block_outbound_hosts` refuses to send anything to a marketplace or to Pushover, whatever is
   in the database.
"""

import sqlite3
from pathlib import Path

import httpx

# Matched as the host itself or any subdomain of it.
BLOCKED_DOMAINS = (
    "etsy.com",
    "ebay.com",
    "squareup.com",
    "squareupsandbox.com",
    "pushover.net",
)

# Plain SQL on purpose: these columns are encrypted with the real app's key, which this copy does
# not have, so loading the rows through the models would raise.
_SCRUB = (
    "DELETE FROM platform_connections",
    "DELETE FROM platform_app_credentials",
    "UPDATE notification_settings SET pushover_enabled = 0, pushover_user_key = NULL",
    "UPDATE backup_settings SET scheduled_enabled = 0, secondary_dir = NULL, "
    "secondary_dir_last_ok_at = NULL, secondary_dir_last_error = NULL",
)


def scrub_database(db_path: Path) -> None:
    """Raises if anything cannot be removed: better not to start than to start connected."""
    connection = sqlite3.connect(db_path)
    try:
        with connection:
            for statement in _SCRUB:
                connection.execute(statement)
    finally:
        connection.close()


class BlockedInDevEdition(httpx.ConnectError):
    pass


def is_blocked(host: str) -> bool:
    host = host.lower().rstrip(".")
    return any(host == domain or host.endswith(f".{domain}") for domain in BLOCKED_DOMAINS)


def _refuse(request: httpx.Request) -> None:
    if is_blocked(request.url.host):
        raise BlockedInDevEdition(
            f"StockSmith Dev does not contact {request.url.host}.", request=request
        )


_installed = False


def block_outbound_hosts() -> None:
    """Patches httpx's network transports, which every outbound client in the app goes through."""
    global _installed
    if _installed:
        return
    send_async = httpx.AsyncHTTPTransport.handle_async_request
    send = httpx.HTTPTransport.handle_request

    async def guarded_async(self, request):
        _refuse(request)
        return await send_async(self, request)

    def guarded(self, request):
        _refuse(request)
        return send(self, request)

    httpx.AsyncHTTPTransport.handle_async_request = guarded_async  # type: ignore[method-assign]
    httpx.HTTPTransport.handle_request = guarded  # type: ignore[method-assign]
    _installed = True
