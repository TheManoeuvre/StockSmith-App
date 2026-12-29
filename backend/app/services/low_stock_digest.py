"""The weekly low stock digest: everything still low with nothing on order.

The per-material alerts fire once, when a material first goes low. This is the reminder for
whatever has not been dealt with since. Scheduled like the stock take reminder, and like it
says nothing when there is nothing to say.
"""

from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import (
    NotificationCategory,
    NotificationDeliveryMode,
    NotificationSettings,
    NotificationUrgency,
)
from app.services.forecasting import compute_material_forecasts
from app.services.notifications import dispatch_notification, resolve_alerts

# What a phone shows of a push -- see notifications._DIGEST_DETAIL_CHAR_BUDGET.
_BODY_CHAR_BUDGET = 250


def _is_due(now: datetime, settings: NotificationSettings) -> bool:
    """See notification_summary._is_due. Weekly only."""
    if not settings.low_stock_digest_enabled:
        return False
    if now.weekday() != settings.low_stock_digest_day_of_week or now.hour < settings.low_stock_digest_hour_local:
        return False
    last = settings.low_stock_digest_last_fired_at
    if last is None:
        return True
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)  # SQLite returns naive datetimes
    last_local = last.astimezone()
    return last_local.date() < now.date() or last_local.hour < settings.low_stock_digest_hour_local


def _body(lines: list[str]) -> str:
    """As many whole lines as fit, then how many more there are."""
    body = "\n".join(lines)
    if len(body) <= _BODY_CHAR_BUDGET:
        return body
    for shown in range(len(lines) - 1, 0, -1):
        body = "\n".join(lines[:shown] + [f"...and {len(lines) - shown} more"])
        if len(body) <= _BODY_CHAR_BUDGET:
            break
    return body


async def maybe_fire_low_stock_digest(session: AsyncSession, settings: NotificationSettings) -> None:
    if not _is_due(datetime.now(), settings):
        return

    low = [
        f
        for f in await compute_material_forecasts(session, include_all=True)
        if f.alert_status in ("critical", "warning") and f.on_order_qty <= 0
    ]
    fired_at = datetime.now(timezone.utc)
    # Last week's list is stale whether or not there is a new one.
    await resolve_alerts(session, category=NotificationCategory.low_stock_digest)
    if low:
        low.sort(key=lambda f: (f.alert_status != "critical", f.name.lower()))
        await dispatch_notification(
            session,
            category=NotificationCategory.low_stock_digest,
            # Immediate for the same reason as the order summary: it is scheduled, so quiet
            # hours should not swallow it.
            urgency=NotificationUrgency.immediate,
            title=f"Weekly low stock: {len(low)} item{'s' if len(low) != 1 else ''}",
            body=_body([f"- {f.name}{' (critical)' if f.alert_status == 'critical' else ''}" for f in low]),
            delivery_mode=NotificationDeliveryMode.immediate,
        )
    settings.low_stock_digest_last_fired_at = fired_at
    await session.commit()
