"""Periodic listing-push reconciliation — the drift backstop for the last_pushed_qty
watermark, and the retry the event-driven push path never had.

listing_push now skips a push outright when the marketplace already holds the resolved
quantity (services/listing_push._push_now). That is safe only if something else notices
when the two drift apart — a seller editing the listing by hand, a push that failed and
was never retried, or a listing whose stock simply never changes. This loop is that
something: a slow, bounded sweep that re-resolves each listing's target quantity and
pushes only on a real difference (the adapter GET-then-maybe-PUT does the comparison).

What it deliberately does NOT retry is a push the marketplace can never accept as the
seller has the listing configured — see _BLOCKED_RECHECK_AFTER. Re-queueing those every
hour is a standing drain on the daily API budget with no possible outcome.

Modelled on sync_scheduler / backup_scheduler: one asyncio task, module-level state,
started and stopped from main.py's lifespan (and restart across a restore). It also
drives services/platform_api_usage.flush() and drains listing_push's budget-deferred
queue, so the API-budget accounting has a heartbeat.
"""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app import edition
from app.db import async_session_factory
from app.models.listing import Listing, ListingPlatform
from app.models.platform_connection import PlatformConnection
from app.models.platform_listing_push import ListingPushStatus, PlatformListingPush
from app.services import listing_push, platform_api_usage
from app.services.listing_units import current_unit_filter

logger = logging.getLogger("stocksmith.listing_reconcile")

_PLATFORMS = (ListingPlatform.etsy, ListingPlatform.ebay)

_TICK_SECONDS = 3600  # hourly — see _MAX_PER_RUN for why this cadence is affordable

# Wait this long after startup before the first sweep. sync_scheduler kicks off an order
# sync for both platforms the instant the app boots; letting that finish first keeps the
# sweep from racing it for API budget on a fresh install where every listing looks stale.
_STARTUP_DELAY_SECONDS = 300

# A listing whose last confirmed push is older than this is re-asserted on the next
# sweep. 12h means every listing is revisited roughly twice a day; with _MAX_PER_RUN
# below that keeps the sweep's own API-call cost to a few hundred a day, well inside the
# reserve platform_api_usage keeps back from the automatic-push soft limit.
_STALE_AFTER = timedelta(hours=12)

# Per platform, per tick. Bounds the sweep's budget spend and its wall-clock time. A
# truncated run is fine — it processed the most-stale listings first and the next tick
# continues.
_MAX_PER_RUN = 25

# How long a listing whose last attempt was recorded `blocked` is left alone before the
# sweep tries it once more.
#
# A blocked listing is one the marketplace cannot accept a push for as the seller has it
# configured (services/platforms/errors.PlatformPushBlockedError) — on Etsy, a listing
# whose quantity isn't attached to a variation, which rejects every per-SKU write with the
# same 400. Those never advance last_pushed_at, so they are permanently stale and, without
# this, would be re-picked by every hourly sweep forever: a fixed cost of ~24 GETs a day
# per blocked listing against the daily API budget, for a call that cannot succeed. Seven
# days turns that into one call a week while still noticing, unprompted, when the seller
# has fixed the listing. A user who fixes it and wants the push now doesn't wait: "Push
# corrections" (listing_push.push_units_now) always attempts, blocked or not.
_BLOCKED_RECHECK_AFTER = timedelta(days=7)

_task: asyncio.Task | None = None


async def _latest_attempt_status(
    session, platform: ListingPlatform
) -> dict[tuple[int | None, int | None, int | None], tuple[ListingPushStatus, datetime | None]]:
    """The most recent push attempt's (status, attempted_at) per (product_id, variant_id,
    listing_id) — per listing, because a unit can have several listings sharing its SKU and
    one failing must not be masked by a sibling succeeding. listing_id is None only on
    attempts logged before listings were tracked individually.

    Only the latest attempt matters: an error followed by a success is a listing that is
    fine now, and a blocked listing that later succeeded is one the seller has fixed. The
    two non-success statuses lead to opposite behaviour in _listings_to_check — `error` is
    assumed transient and retried on the next sweep, `blocked` is structural and backed
    off to _BLOCKED_RECHECK_AFTER — which is the whole reason this returns the status
    rather than just a set of failures."""
    latest_id = (
        select(func.max(PlatformListingPush.id))
        .where(PlatformListingPush.platform == platform)
        .group_by(
            PlatformListingPush.product_id, PlatformListingPush.variant_id, PlatformListingPush.listing_id
        )
        .scalar_subquery()
    )
    result = await session.execute(
        select(
            PlatformListingPush.product_id,
            PlatformListingPush.variant_id,
            PlatformListingPush.listing_id,
            PlatformListingPush.status,
            PlatformListingPush.attempted_at,
        ).where(PlatformListingPush.id.in_(latest_id))
    )
    return {(row.product_id, row.variant_id, row.listing_id): (row.status, row.attempted_at) for row in result}


async def _listings_to_check(session, platform: ListingPlatform, now: datetime) -> list[Listing]:
    """Listings worth re-checking now: never pushed, pushed long enough ago to re-assert,
    or whose most recent push attempt errored. Most-stale first, capped at _MAX_PER_RUN.

    A listing whose last attempt was `blocked` is excluded — even though it is stale, and
    even though it "failed" — until _BLOCKED_RECHECK_AFTER has passed. Nothing else here
    would ever stop picking it, because a blocked push never advances last_pushed_at."""
    latest = await _latest_attempt_status(session, platform)
    stale_cutoff = now - _STALE_AFTER
    blocked_cutoff = now - _BLOCKED_RECHECK_AFTER

    result = await session.execute(
        select(Listing)
        .where(
            Listing.platform == platform,
            Listing.external_listing_id.is_not(None),
            # A row for a unit the product no longer sells as (services/listing_units)
            # is not a listing StockSmith should be talking to. Without this, one such
            # row costs a guaranteed-failing GET every single sweep, forever.
            current_unit_filter(),
        )
        .order_by(Listing.last_pushed_at.is_(None).desc(), Listing.last_pushed_at.asc(), Listing.id.asc())
    )
    picked: list[Listing] = []
    for listing in result.scalars():
        status, attempted_at = latest.get(
            (listing.product_id, listing.variant_id, listing.id),
            latest.get((listing.product_id, listing.variant_id, None), (None, None)),
        )

        if status == ListingPushStatus.blocked:
            # Due for its occasional re-check, or skipped outright — never merely stale.
            if attempted_at is not None and _as_utc(attempted_at) > blocked_cutoff:
                continue
            picked.append(listing)
        else:
            is_stale = listing.last_pushed_at is None or _as_utc(listing.last_pushed_at) < stale_cutoff
            if is_stale or status == ListingPushStatus.error:
                picked.append(listing)

        if len(picked) >= _MAX_PER_RUN:
            break
    return picked


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


async def _reconcile_platform(platform: ListingPlatform) -> None:
    async with async_session_factory() as session:
        connection = (
            await session.execute(
                select(PlatformConnection).where(PlatformConnection.platform == platform)
            )
        ).scalar_one_or_none()
        if connection is None or not connection.is_connected:
            return
        if await platform_api_usage.over_hard_limit(session, platform):
            logger.warning(
                "Skipping %s reconcile sweep — daily API usage %d is past the reserve floor",
                platform.value,
                await platform_api_usage.usage_today(session, platform),
            )
            return

        listings = await _listings_to_check(session, platform, datetime.now(timezone.utc))
        if not listings:
            return

        checked = 0
        for listing in listings:
            if await platform_api_usage.over_hard_limit(session, platform):
                logger.warning("%s reconcile sweep stopped early — hit the API reserve floor", platform.value)
                break
            try:
                await listing_push.reconcile_listing(session, listing)
                checked += 1
            except Exception:
                logger.exception(
                    "Reconcile failed for %s listing product_id=%s variant_id=%s",
                    platform.value,
                    listing.product_id,
                    listing.variant_id,
                )
        logger.info("%s reconcile sweep checked %d listing(s)", platform.value, checked)


async def _tick() -> None:
    await platform_api_usage.flush()
    # Give budget-deferred pushes a chance to go out again. _push_now re-checks the soft
    # limit per listing, so anything still over budget simply bounces back into the queue
    # without an API call.
    drained = await listing_push.drain_deferred()
    if drained:
        logger.info("Re-enqueued %d listing push(es) that were deferred over API budget", drained)

    for platform in _PLATFORMS:
        await _reconcile_platform(platform)


async def _loop() -> None:
    """Runs until cancelled at shutdown. Mirrors sync_scheduler._loop: every failure that
    is not cancellation is logged and costs one cycle, never the loop."""
    await asyncio.sleep(_STARTUP_DELAY_SECONDS)
    while True:
        try:
            await _tick()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Unexpected error in the listing-reconcile loop — retrying next cycle")
        await asyncio.sleep(_TICK_SECONDS)


def _log_if_loop_ended(task: asyncio.Task) -> None:
    if task.cancelled():
        return
    error = task.exception()
    if error is not None:
        logger.error("Listing-reconcile loop died — no drift correction until restart", exc_info=error)
    else:
        logger.error("Listing-reconcile loop returned unexpectedly — no drift correction until restart")


def start() -> None:
    if edition.is_dev():
        return
    global _task
    if _task is None:
        _task = asyncio.create_task(_loop())
        _task.add_done_callback(_log_if_loop_ended)


def stop() -> None:
    global _task
    if _task is not None:
        _task.cancel()
        _task = None
