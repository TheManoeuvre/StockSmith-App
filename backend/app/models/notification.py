import enum
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import CheckConstraint, DateTime, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, portable_enum
from app.services.crypto import EncryptedString


class NotificationCategory(str, enum.Enum):
    """One value per alert type the app can raise, plus `daily_summary` for the periodic
    order-summary notification (which isn't user-configurable per-type the way the other
    ten are — see NotificationSettings.daily_summary_* instead)."""

    marketplace_sync_failure = "marketplace_sync_failure"
    material_forecast_critical = "material_forecast_critical"
    material_forecast_warning = "material_forecast_warning"
    # Fires for an order line that's short on finished-goods stock but has a BOM (or is a
    # bundle) it could still be built/assembled from — the common, expected case for a
    # maker. Kept lower-urgency than order_blocked below; see check_order_unfulfillable_alerts.
    order_unfulfillable = "order_unfulfillable"
    # Fires for an order line that's short on stock AND has no BOM/kitting BOM at all to
    # ever close that shortfall by building more — a real blocker, not just a wait for
    # materials. Distinct from order_unfulfillable so the two can carry different default
    # urgency/delivery without one drowning out the other.
    order_blocked = "order_blocked"
    # Fires when a marketplace connection's auto-sync disables itself after repeated
    # authentication failures (see sync_scheduler._MAX_CONSECUTIVE_AUTH_FAILURES) — the
    # connection's refresh token has been revoked/expired and reconnecting is the only fix.
    # Distinct from marketplace_sync_failure, which fires on every failed sync tick
    # (including transient rate limits); this one fires exactly once, when the connection
    # actually goes dark.
    platform_reconnect_required = "platform_reconnect_required"
    pending_order_threshold = "pending_order_threshold"
    backup_failed = "backup_failed"
    secondary_backup_unreachable = "secondary_backup_unreachable"
    marketplace_api_soft_limit = "marketplace_api_soft_limit"
    marketplace_api_hard_limit = "marketplace_api_hard_limit"
    # The scheduled shipping-price refresh (services/shipping_price_sync.refresh) rewrote
    # one or more linked shipping profiles' buyer price to what the marketplace now
    # charges. Margin counts that price as revenue, so a move is worth knowing about —
    # but it is information, not a fault: digest by default.
    shipping_price_changed = "shipping_price_changed"
    # A linked shipping profile no longer exists on the marketplace (deleted on Etsy, or
    # gone from eBay's policy list). Its last price is kept, but drafts pushed with that
    # id will fail and margin is running on an unverifiable number — immediate by
    # default, once per profile until it reappears or is re-linked.
    shipping_profile_missing = "shipping_profile_missing"
    # A marketplace sync found a second (or later) shipping label bought against an order
    # that had already shipped and auto-created a replacement parcel for it — with the
    # label's cost, but no items and no reason. Fires once per detected label, straight
    # from order_parcels.apply_postage_charges, and auto-resolves when the user completes
    # or deletes the parcel. Immediate by default: the user just sent that parcel, so
    # what went in it is freshest now.
    replacement_parcel_review = "replacement_parcel_review"
    # Fires the moment a sync first sets Order.pending_marketplace_cancellation — a
    # marketplace reports an order cancelled (or its payment reversed), but nothing local
    # changes automatically: the stock reservation stays in place until a human picks a
    # scrap/return-to-stock disposition (see services/returns.process_cancellation). Without
    # this, a cancelled-on-the-marketplace order looks identical to any other pending order
    # everywhere except the order detail page, including to the low-stock forecast, which
    # keeps counting its reservation. Resolved when that disposition is made, or self-resolved
    # if a later sync finds the flag no longer applies.
    order_cancellation_pending = "order_cancellation_pending"
    daily_summary = "daily_summary"
    # The scheduled "N items are due for counting" reminder. Like daily_summary it is not a
    # per-type alert: it is configured by the stock_take_reminder_* columns and never fires
    # when nothing is due.
    stock_take_due = "stock_take_due"
    # The weekly "still low, nothing on order" round-up, configured by the low_stock_digest_*
    # columns (see services/low_stock_digest.py).
    low_stock_digest = "low_stock_digest"
    # At most one a day: "N items need topping up" (see services/top_ups.check_reminder).
    top_ups_due = "top_ups_due"


# The user-configurable alert types — every NotificationCategory except daily_summary,
# which always fires (see services/notification_summary.py).
ALERT_TYPES: tuple[NotificationCategory, ...] = (
    NotificationCategory.marketplace_sync_failure,
    NotificationCategory.material_forecast_critical,
    NotificationCategory.material_forecast_warning,
    NotificationCategory.order_unfulfillable,
    NotificationCategory.order_blocked,
    NotificationCategory.platform_reconnect_required,
    NotificationCategory.pending_order_threshold,
    NotificationCategory.backup_failed,
    NotificationCategory.secondary_backup_unreachable,
    NotificationCategory.marketplace_api_soft_limit,
    NotificationCategory.marketplace_api_hard_limit,
    NotificationCategory.shipping_price_changed,
    NotificationCategory.shipping_profile_missing,
    NotificationCategory.replacement_parcel_review,
    NotificationCategory.order_cancellation_pending,
    NotificationCategory.top_ups_due,
)

# Seed defaults: the alert types that most directly need a human's attention right away
# default to immediate; the rest (which are naturally either high-volume or lower-urgency)
# default to batching into the digest. order_unfulfillable (short on stock, but buildable)
# is expected/routine for a maker and defaults to digest; order_blocked (no BOM to build
# from at all) is the real emergency and defaults to immediate.
DEFAULT_IMMEDIATE_ALERT_TYPES: frozenset[NotificationCategory] = frozenset(
    {
        NotificationCategory.marketplace_sync_failure,
        NotificationCategory.material_forecast_critical,
        NotificationCategory.order_blocked,
        NotificationCategory.platform_reconnect_required,
        NotificationCategory.backup_failed,
        NotificationCategory.marketplace_api_hard_limit,
        NotificationCategory.shipping_profile_missing,
        NotificationCategory.replacement_parcel_review,
        NotificationCategory.order_cancellation_pending,
    }
)


class NotificationUrgency(str, enum.Enum):
    immediate = "immediate"
    digest = "digest"


class NotificationDeliveryMode(str, enum.Enum):
    immediate = "immediate"
    digest = "digest"
    off = "off"


class SummaryFrequency(str, enum.Enum):
    daily = "daily"
    weekly = "weekly"


def parse_digest_hours(raw: str | None) -> list[int]:
    """NotificationSettings.digest_hours_local -> a sorted, de-duplicated list of local
    hours. Silently drops anything unparseable or out of range rather than raising: this is
    read on every scheduler tick, and a hand-edited settings row must not be able to take
    the whole notification loop down."""
    if not raw:
        return []
    hours: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            hour = int(part)
        except ValueError:
            continue
        if 0 <= hour <= 23:
            hours.add(hour)
    return sorted(hours)


def format_digest_hours(hours: list[int]) -> str:
    """Inverse of parse_digest_hours, for writing the column from an API payload."""
    return ",".join(str(hour) for hour in sorted({h for h in hours if 0 <= h <= 23}))


class NotificationSettings(Base):
    """Single-row (id=1) notification configuration — channels, quiet hours, and the
    daily/weekly order-summary schedule. Per-alert-type enable/delivery-mode lives on
    NotificationTypeSettings instead (one row per type), the same split GeneralSettings
    doesn't need but BackupSettings' secondary_dir/last_run_* pairing already models: shop-
    wide config here, per-item state broken out.

    pushover_user_key is encrypted at rest with the same Fernet key/column type that
    protects marketplace OAuth tokens (see PlatformAppCredential/services/crypto.py) — a
    Pushover user key isn't as sensitive as an OAuth grant, but there's no reason to invent
    a second storage convention for one more secret column.
    """

    __tablename__ = "notification_settings"
    __table_args__ = (
        CheckConstraint("quiet_hours_start >= 0 AND quiet_hours_start <= 23", name="ck_notif_quiet_start_range"),
        CheckConstraint("quiet_hours_end >= 0 AND quiet_hours_end <= 23", name="ck_notif_quiet_end_range"),
        CheckConstraint(
            "daily_summary_hour_local >= 0 AND daily_summary_hour_local <= 23", name="ck_notif_summary_hour_range"
        ),
        CheckConstraint(
            "daily_summary_day_of_week IS NULL OR (daily_summary_day_of_week >= 0 AND daily_summary_day_of_week <= 6)",
            name="ck_notif_summary_dow_range",
        ),
        CheckConstraint("pending_order_threshold >= 1", name="ck_notif_pending_order_threshold_positive"),
        CheckConstraint("pushover_expiry_hours >= 0", name="ck_notif_pushover_expiry_non_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    windows_notifications_enabled: Mapped[bool] = mapped_column(nullable=False, default=True)
    pushover_enabled: Mapped[bool] = mapped_column(nullable=False, default=False)
    pushover_user_key: Mapped[str | None] = mapped_column(EncryptedString, nullable=True)

    quiet_hours_enabled: Mapped[bool] = mapped_column(nullable=False, default=False)
    quiet_hours_start: Mapped[int] = mapped_column(Integer, nullable=False, default=22)
    quiet_hours_end: Mapped[int] = mapped_column(Integer, nullable=False, default=7)

    # When the digest actually goes out: a comma-separated list of local hours (see
    # parse_digest_hours). Stored as text rather than a child table because it is a handful
    # of small ints on an already-single-row settings object, and the whole thing is written
    # as one PUT — the same reason quiet hours are two plain int columns here.
    #
    # Without a schedule the digest flush ran on every 15-minute scheduler tick, which made
    # "digest" mean nothing more than "immediate, up to 15 minutes late", and trickled out a
    # fresh push every quarter of an hour while events kept arriving. An empty string means
    # exactly that old behaviour (flush on every tick) and is deliberately NOT read as "never
    # flush" — a blank field must not silently strand notifications on the phone side.
    digest_hours_local: Mapped[str] = mapped_column(String, nullable=False, default="9,17")
    digest_last_fired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Hours before a *routine* Pushover message deletes itself from the phone — Pushover's
    # `ttl`, the only lever it offers for clearing a delivered notification. 0 disables it.
    #
    # There is deliberately no "clear this alert now that it's resolved" here, because
    # Pushover cannot do it: tags/cancel_by_tag only stops emergency-priority *retries* (and
    # emergency priority re-alerts with sound until acknowledged, which no order shortfall
    # warrants), and iOS only clears a delivered notification via a throttled silent push or
    # a timer set when it was sent. A timer is what's actually available, so a shortfall
    # alert for an order that shipped hours ago ages off the lock screen instead of sitting
    # there. Only urgency=digest alerts expire; see services/notifications._expiry_seconds
    # for why a blocker never does.
    pushover_expiry_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=24)

    daily_summary_enabled: Mapped[bool] = mapped_column(nullable=False, default=False)
    daily_summary_frequency: Mapped[SummaryFrequency] = mapped_column(
        portable_enum(SummaryFrequency, name="notification_summary_frequency"),
        nullable=False,
        default=SummaryFrequency.daily,
    )
    daily_summary_hour_local: Mapped[int] = mapped_column(Integer, nullable=False, default=18)
    # Only meaningful when daily_summary_frequency == weekly (Monday=0 .. Sunday=6, matching
    # datetime.weekday()); ignored for daily. NULL is a valid state even while weekly is
    # selected in a half-filled-out form — the scheduler simply never fires until it's set.
    daily_summary_day_of_week: Mapped[int | None] = mapped_column(Integer, nullable=True)
    daily_summary_last_fired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # The "items due for counting" reminder, scheduled the same way as the order summary
    # above (see services/stock_take_reminder.py). Off by default.
    stock_take_reminder_enabled: Mapped[bool] = mapped_column(nullable=False, default=False)
    stock_take_reminder_frequency: Mapped[SummaryFrequency] = mapped_column(
        portable_enum(SummaryFrequency, name="notification_summary_frequency"),
        nullable=False,
        default=SummaryFrequency.weekly,
    )
    stock_take_reminder_hour_local: Mapped[int] = mapped_column(Integer, nullable=False, default=9)
    stock_take_reminder_day_of_week: Mapped[int | None] = mapped_column(Integer, nullable=True, default=0)
    stock_take_reminder_last_fired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Threshold for the "pending order count over threshold" alert — kept configurable
    # rather than hard-coded so a shop's normal backlog size doesn't spam this forever.
    low_stock_digest_enabled: Mapped[bool] = mapped_column(nullable=False, default=True, server_default=sa.true())
    # Monday=0 .. Sunday=6; Friday by default.
    low_stock_digest_day_of_week: Mapped[int] = mapped_column(Integer, nullable=False, default=4, server_default="4")
    low_stock_digest_hour_local: Mapped[int] = mapped_column(Integer, nullable=False, default=9, server_default="9")
    low_stock_digest_last_fired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    pending_order_threshold: Mapped[int] = mapped_column(Integer, nullable=False, default=20)

    # Made-to-order products hold no finished stock by design, so an order for one is always
    # "short" and would raise order_unfulfillable on every sale. Off by default: those lines
    # are skipped by the order shortfall alerts unless the user opts in.
    notify_made_to_order_shortfalls: Mapped[bool] = mapped_column(
        nullable=False, default=False, server_default=sa.false()
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class NotificationTypeSettings(Base):
    """One row per alert type (see ALERT_TYPES) — whether it's on at all, and how it
    delivers: immediate (dispatched right away, subject to quiet hours), digest (batched
    into the next digest flush), or off (skipped entirely — not even logged in-app; see
    services/notifications.dispatch_notification)."""

    __tablename__ = "notification_type_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    alert_type: Mapped[NotificationCategory] = mapped_column(
        portable_enum(NotificationCategory, name="notification_category"), nullable=False, unique=True
    )
    enabled: Mapped[bool] = mapped_column(nullable=False, default=True)
    delivery_mode: Mapped[NotificationDeliveryMode] = mapped_column(
        portable_enum(NotificationDeliveryMode, name="notification_delivery_mode"),
        nullable=False,
        default=NotificationDeliveryMode.immediate,
    )


class Notification(Base):
    """The in-app notification log — source of truth for every delivery StockSmith has ever
    raised, whether or not it also went out over Pushover or a Windows toast.

    `urgency` and `delivery_mode` are two different axes and must not be conflated.
    `urgency` is fixed in code per alert condition and means *how important this is* — it is
    read only to decide whether quiet hours may hold a message back. `delivery_mode` is the
    user's per-type setting and means *how this reaches them* — right away, batched into the
    next digest, or not at all — and it is the only thing flush_digest may batch on.

    Batching on `urgency` instead (the original shape) double-delivered every row whose type
    was set to immediate but whose hard-coded urgency was digest: it pushed once at dispatch
    and was then swept into the next digest as well. It also silently dropped the mirror
    case — a type set to digest whose hard-coded urgency was immediate was never picked up
    by any flush, so it reached the in-app log and nothing else.

    digest_sent_at is separate from read_at: read_at means a person opened it in the app;
    digest_sent_at means the periodic digest flush (services/notifications.flush_digest)
    already folded this row into a batched external send, so it must not be sent again on
    the next flush. A digest item can be flushed long before anyone reads it, or read in-app
    before it's ever flushed (and should still not be re-sent).
    """

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    category: Mapped[NotificationCategory] = mapped_column(
        portable_enum(NotificationCategory, name="notification_category"), nullable=False
    )
    urgency: Mapped[NotificationUrgency] = mapped_column(
        portable_enum(NotificationUrgency, name="notification_urgency"), nullable=False
    )
    # How this row was routed externally, captured at dispatch time from the alert type's
    # NotificationTypeSettings. This is what flush_digest batches on — see the class
    # docstring for why it can't just use `urgency`.
    delivery_mode: Mapped[NotificationDeliveryMode] = mapped_column(
        portable_enum(NotificationDeliveryMode, name="notification_delivery_mode"),
        nullable=False,
        default=NotificationDeliveryMode.immediate,
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    body: Mapped[str] = mapped_column(String, nullable=False)
    related_entity_type: Mapped[str | None] = mapped_column(String, nullable=True)
    related_entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    digest_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class NotificationAlertState(Base):
    """Per-entity dedup memory for alert conditions that must fire only on a *transition*
    rather than on every periodic recompute — a material's forecast status moving into
    'critical', an order line newly becoming unfulfillable, a usage counter newly crossing a
    limit. Without this, re-polling the same still-critical material or still-short order
    line every 15 minutes would re-alert every 15 minutes forever.

    alert_key is a short internal namespace string (e.g. "material_forecast_status",
    "order_unfulfillable", "order_blocked") rather than the NotificationCategory enum — some alert
    conditions (the material forecast) share one status field across two categories
    (critical/warning), so the dedup key needs to be coarser than the category that ends up
    dispatched. entity_key is the stringified id of whatever the alert is about (material
    id, order line id, platform name) — plain string because the different alert kinds
    sharing this table point at entirely different tables, and nothing here needs to join
    back to them.
    """

    __tablename__ = "notification_alert_state"
    __table_args__ = (UniqueConstraint("alert_key", "entity_key", name="uq_notification_alert_state_key_entity"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    alert_key: Mapped[str] = mapped_column(String, nullable=False)
    entity_key: Mapped[str] = mapped_column(String, nullable=False)
    last_status: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
