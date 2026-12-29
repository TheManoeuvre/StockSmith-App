"""Notifications backend: alert dedup, quiet hours, daily/weekly summary scheduling, and
the summary's cost/profit aggregation (reusing routers/orders.py's own COGS logic).
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models.material import LegacyMaterialCategory, Material, MaterialUnit
from app.models.material_category import MaterialCategory
from app.models.notification import (
    Notification,
    NotificationCategory,
    NotificationDeliveryMode,
    NotificationSettings,
    NotificationTypeSettings,
    NotificationUrgency,
    SummaryFrequency,
)
from app.models.order import Order, OrderLine, OrderStatus
from app.models.product import Personalisation, Product
from app.schemas.dashboard import OrderAwaitingInventory
from app.services import low_stock_digest, notification_alerts, notification_summary, notifications
from app.services.forecasting import MaterialForecast


def _forecast(material_id: int, status: str, name: str = "Filament") -> MaterialForecast:
    return MaterialForecast(
        material_id=material_id,
        name=name,
        current_qty=Decimal(10),
        allocated_qty=Decimal(0),
        on_order_qty=Decimal(0),
        reorder_threshold=Decimal(5),
        supplier_id=None,
        supplier_name=None,
        consumption_rate_per_week=Decimal(1),
        weeks_of_supply=Decimal(1) if status != "ok" else Decimal(10),
        weeks_of_supply_on_hand=Decimal(1) if status != "ok" else Decimal(10),
        fg_buffer_weeks=None,
        lead_time_days=5,
        status=status,
    )


async def _set_type(session, category: NotificationCategory, *, enabled=True, delivery_mode=NotificationDeliveryMode.immediate):
    result = await session.execute(select(NotificationTypeSettings).where(NotificationTypeSettings.alert_type == category))
    row = result.scalar_one_or_none()
    if row is None:
        row = NotificationTypeSettings(alert_type=category, enabled=enabled, delivery_mode=delivery_mode)
        session.add(row)
    else:
        row.enabled = enabled
        row.delivery_mode = delivery_mode
    await session.commit()


async def _notification_titles(session) -> list[str]:
    result = await session.execute(select(Notification).order_by(Notification.id))
    return [n.title for n in result.scalars()]


class TestMaterialForecastDedup:
    async def test_fires_once_on_transition_into_critical(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.material_forecast_critical)
        await _set_type(session, NotificationCategory.material_forecast_warning)

        monkeypatch.setattr(notification_alerts, "compute_material_forecasts", lambda s, **kw: _forecasts_stub(["critical"]))
        await notification_alerts.check_material_forecast_alerts(session)
        assert len(await _notification_titles(session)) == 1

        # Still critical on the next poll — must not refire.
        await notification_alerts.check_material_forecast_alerts(session)
        assert len(await _notification_titles(session)) == 1

    async def test_refires_after_recovering_then_going_critical_again(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.material_forecast_critical)
        await _set_type(session, NotificationCategory.material_forecast_warning)

        monkeypatch.setattr(notification_alerts, "compute_material_forecasts", lambda s, **kw: _forecasts_stub(["critical"]))
        await notification_alerts.check_material_forecast_alerts(session)

        monkeypatch.setattr(notification_alerts, "compute_material_forecasts", lambda s, **kw: _forecasts_stub(["ok"]))
        await notification_alerts.check_material_forecast_alerts(session)

        monkeypatch.setattr(notification_alerts, "compute_material_forecasts", lambda s, **kw: _forecasts_stub(["critical"]))
        await notification_alerts.check_material_forecast_alerts(session)

        assert len(await _notification_titles(session)) == 2

    async def test_recovery_marks_alert_read(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.material_forecast_critical)
        await _set_type(session, NotificationCategory.material_forecast_warning)

        monkeypatch.setattr(notification_alerts, "compute_material_forecasts", lambda s, **kw: _forecasts_stub(["warning"]))
        await notification_alerts.check_material_forecast_alerts(session)
        unread = (await session.execute(select(Notification).where(Notification.read_at.is_(None)))).scalars().all()
        assert len(unread) == 1

        monkeypatch.setattr(notification_alerts, "compute_material_forecasts", lambda s, **kw: _forecasts_stub(["ok"]))
        await notification_alerts.check_material_forecast_alerts(session)
        unread = (await session.execute(select(Notification).where(Notification.read_at.is_(None)))).scalars().all()
        assert unread == []

    async def test_real_forecast_requests_healthy_materials(self, session, monkeypatch):
        """The real compute_material_forecasts omits healthy materials unless asked, which is
        what stopped recovery being seen."""
        await _set_type(session, NotificationCategory.material_forecast_critical)
        seen: dict = {}

        async def spy(s, **kw):
            seen.update(kw)
            return []

        monkeypatch.setattr(notification_alerts, "compute_material_forecasts", spy)
        await notification_alerts.check_material_forecast_alerts(session)
        assert seen.get("include_all") is True

    async def test_disabled_type_never_fires(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.material_forecast_critical, enabled=False)
        await _set_type(session, NotificationCategory.material_forecast_warning, enabled=False)

        monkeypatch.setattr(notification_alerts, "compute_material_forecasts", lambda s, **kw: _forecasts_stub(["critical"]))
        await notification_alerts.check_material_forecast_alerts(session)
        assert await _notification_titles(session) == []


async def _forecasts_stub(statuses: list[str]):
    return [_forecast(i + 1, status) for i, status in enumerate(statuses)]


class TestOrderUnfulfillableDedup:
    def _awaiting(self, line_id: int, *, has_bom: bool = True) -> OrderAwaitingInventory:
        return OrderAwaitingInventory(
            line_id=line_id,
            order_id=100 + line_id,
            product_id=1,
            variant_id=None,
            product_name="Widget",
            variant_name=None,
            short_by=3,
            order_placed_at=datetime.now(timezone.utc),
            platform=None,
            has_bom=has_bom,
        )

    async def test_fires_once_then_stays_quiet_while_still_short(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.order_unfulfillable)
        monkeypatch.setattr(
            notification_alerts, "get_orders_awaiting_inventory", lambda s: _awaiting_stub([self._awaiting(1)])
        )

        await notification_alerts.check_order_unfulfillable_alerts(session)
        await notification_alerts.check_order_unfulfillable_alerts(session)

        assert len(await _notification_titles(session)) == 1

    async def test_refires_after_resolving_and_going_short_again(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.order_unfulfillable)
        line = self._awaiting(2)

        monkeypatch.setattr(notification_alerts, "get_orders_awaiting_inventory", lambda s: _awaiting_stub([line]))
        await notification_alerts.check_order_unfulfillable_alerts(session)

        monkeypatch.setattr(notification_alerts, "get_orders_awaiting_inventory", lambda s: _awaiting_stub([]))
        await notification_alerts.check_order_unfulfillable_alerts(session)

        monkeypatch.setattr(notification_alerts, "get_orders_awaiting_inventory", lambda s: _awaiting_stub([line]))
        await notification_alerts.check_order_unfulfillable_alerts(session)

        assert len(await _notification_titles(session)) == 2

    async def test_has_bom_line_never_dispatches_as_blocked(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.order_unfulfillable)
        await _set_type(session, NotificationCategory.order_blocked)
        monkeypatch.setattr(
            notification_alerts, "get_orders_awaiting_inventory", lambda s: _awaiting_stub([self._awaiting(3)])
        )

        await notification_alerts.check_order_unfulfillable_alerts(session)

        result = await session.execute(select(Notification))
        [notification] = result.scalars().all()
        assert notification.category == NotificationCategory.order_unfulfillable
        assert notification.title == "Order #103: 1 item short"


class TestMadeToOrderShortfalls:
    async def _setup(self, session, monkeypatch, *, opt_in: bool, made_to_order: bool = True):
        await _set_type(session, NotificationCategory.order_unfulfillable)
        await _set_type(session, NotificationCategory.order_blocked)
        product = Product(name="Bespoke", sku="BTO-1", personalisation=Personalisation.required if made_to_order else Personalisation.none, current_stock=0, allocated_qty=0)
        session.add(product)
        await session.flush()
        settings_row = await notifications.get_notification_settings(session)
        settings_row.notify_made_to_order_shortfalls = opt_in
        await session.commit()
        lines = [
            OrderAwaitingInventory(
                line_id=1, order_id=101, product_id=product.id, variant_id=None, product_name="Bespoke",
                variant_name=None, short_by=1, order_placed_at=datetime.now(timezone.utc), platform=None,
                has_bom=has_bom,
            )
            for has_bom in (True, False)
        ]
        lines[1].line_id = 2
        monkeypatch.setattr(notification_alerts, "get_orders_awaiting_inventory", lambda s: _awaiting_stub(lines))

    async def test_default_is_off(self, session):
        settings_row = await notifications.get_notification_settings(session)
        assert settings_row.notify_made_to_order_shortfalls is False

    async def test_made_to_order_lines_are_skipped_by_default(self, session, monkeypatch):
        await self._setup(session, monkeypatch, opt_in=False)
        await notification_alerts.check_order_unfulfillable_alerts(session)
        assert await _notification_titles(session) == []

    async def test_made_to_order_lines_alert_when_opted_in(self, session, monkeypatch):
        await self._setup(session, monkeypatch, opt_in=True)
        await notification_alerts.check_order_unfulfillable_alerts(session)
        assert len(await _notification_titles(session)) == 2

    async def test_ordinary_products_still_alert_when_not_opted_in(self, session, monkeypatch):
        await self._setup(session, monkeypatch, opt_in=False, made_to_order=False)
        await notification_alerts.check_order_unfulfillable_alerts(session)
        assert len(await _notification_titles(session)) == 2


class TestOrderBlockedDedup:
    def _blocked(self, line_id: int) -> OrderAwaitingInventory:
        return OrderAwaitingInventory(
            line_id=line_id,
            order_id=200 + line_id,
            product_id=1,
            variant_id=None,
            product_name="No-BOM Widget",
            variant_name=None,
            short_by=2,
            order_placed_at=datetime.now(timezone.utc),
            platform=None,
            has_bom=False,
        )

    async def test_fires_as_order_blocked_not_order_unfulfillable(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.order_unfulfillable)
        await _set_type(session, NotificationCategory.order_blocked)
        monkeypatch.setattr(
            notification_alerts, "get_orders_awaiting_inventory", lambda s: _awaiting_stub([self._blocked(1)])
        )

        await notification_alerts.check_order_unfulfillable_alerts(session)

        result = await session.execute(select(Notification))
        [notification] = result.scalars().all()
        assert notification.category == NotificationCategory.order_blocked
        assert notification.title == "Order #201 blocked: 1 item with no BOM"

    async def test_fires_once_then_stays_quiet_while_still_blocked(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.order_blocked)
        monkeypatch.setattr(
            notification_alerts, "get_orders_awaiting_inventory", lambda s: _awaiting_stub([self._blocked(2)])
        )

        await notification_alerts.check_order_unfulfillable_alerts(session)
        await notification_alerts.check_order_unfulfillable_alerts(session)

        assert len(await _notification_titles(session)) == 1

    async def test_disabled_type_never_fires(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.order_blocked, enabled=False)
        monkeypatch.setattr(
            notification_alerts, "get_orders_awaiting_inventory", lambda s: _awaiting_stub([self._blocked(3)])
        )

        await notification_alerts.check_order_unfulfillable_alerts(session)

        assert await _notification_titles(session) == []


async def _awaiting_stub(items):
    return list(items)


class TestOrderShortfallGrouping:
    """Several lines of one order going short in the same sweep is one event to a person, so
    it must be one notification — the shape that produced five near-identical "Order awaiting
    product" pushes for a single five-variant order."""

    def _line(self, line_id: int, order_id: int, variant: str | None, *, has_bom: bool = True) -> OrderAwaitingInventory:
        return OrderAwaitingInventory(
            line_id=line_id,
            order_id=order_id,
            product_id=1,
            variant_id=None,
            product_name="Brick Pencil Pot",
            variant_name=variant,
            short_by=1,
            order_placed_at=datetime.now(timezone.utc),
            platform=None,
            has_bom=has_bom,
        )

    async def test_lines_of_one_order_collapse_into_a_single_notification(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.order_unfulfillable)
        lines = [
            self._line(1, 242, "4 Stud / Dark Blue"),
            self._line(2, 242, "6 Stud / Gold"),
            self._line(3, 242, "6 Stud / Silver"),
        ]
        monkeypatch.setattr(notification_alerts, "get_orders_awaiting_inventory", lambda s: _awaiting_stub(lines))

        await notification_alerts.check_order_unfulfillable_alerts(session)

        result = await session.execute(select(Notification))
        [notification] = result.scalars().all()
        assert notification.title == "Order #242: 3 items short"
        # The title identifies the order; the body is what says which items.
        assert "4 Stud / Dark Blue" in notification.body
        assert "6 Stud / Silver" in notification.body
        assert notification.related_entity_id == 242

    async def test_separate_orders_stay_separate(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.order_unfulfillable)
        lines = [self._line(1, 242, "Gold"), self._line(2, 243, "Silver")]
        monkeypatch.setattr(notification_alerts, "get_orders_awaiting_inventory", lambda s: _awaiting_stub(lines))

        await notification_alerts.check_order_unfulfillable_alerts(session)

        assert sorted(await _notification_titles(session)) == [
            "Order #242: 1 item short",
            "Order #243: 1 item short",
        ]

    async def test_a_later_line_on_an_alerted_order_notifies_again_with_context(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.order_unfulfillable)
        first = [self._line(1, 242, "Gold"), self._line(2, 242, "Silver")]
        monkeypatch.setattr(notification_alerts, "get_orders_awaiting_inventory", lambda s: _awaiting_stub(first))
        await notification_alerts.check_order_unfulfillable_alerts(session)

        later = first + [self._line(3, 242, "Bronze")]
        monkeypatch.setattr(notification_alerts, "get_orders_awaiting_inventory", lambda s: _awaiting_stub(later))
        await notification_alerts.check_order_unfulfillable_alerts(session)

        result = await session.execute(select(Notification).order_by(Notification.id))
        notifications_rows = result.scalars().all()
        assert [n.title for n in notifications_rows] == [
            "Order #242: 2 items short",
            "Order #242: 1 item short",
        ]
        # The newly-short line is the news; the two already flagged are context, not a re-alert.
        assert "Bronze" in notifications_rows[1].body
        assert "2 other items on this order were already flagged." in notifications_rows[1].body

    async def test_blocked_lines_group_by_order_too(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.order_blocked)
        lines = [self._line(1, 300, "Gold", has_bom=False), self._line(2, 300, "Silver", has_bom=False)]
        monkeypatch.setattr(notification_alerts, "get_orders_awaiting_inventory", lambda s: _awaiting_stub(lines))

        await notification_alerts.check_order_unfulfillable_alerts(session)

        result = await session.execute(select(Notification))
        [notification] = result.scalars().all()
        assert notification.title == "Order #300 blocked: 2 items with no BOM"

    async def test_awaiting_and_blocked_lines_on_one_order_stay_separate_notifications(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.order_unfulfillable)
        await _set_type(session, NotificationCategory.order_blocked)
        lines = [self._line(1, 400, "Gold"), self._line(2, 400, "Silver", has_bom=False)]
        monkeypatch.setattr(notification_alerts, "get_orders_awaiting_inventory", lambda s: _awaiting_stub(lines))

        await notification_alerts.check_order_unfulfillable_alerts(session)

        assert sorted(await _notification_titles(session)) == [
            "Order #400 blocked: 1 item with no BOM",
            "Order #400: 1 item short",
        ]


class TestAutoResolve:
    async def test_order_unfulfillable_notification_marked_read_once_order_is_allocated(self, session):
        from app.models.product import Product
        from app.services import allocation

        product = Product(name="Widget", sku="SKU-AR", current_stock=0, allocated_qty=0)
        session.add(product)
        await session.flush()
        order = Order(status=OrderStatus.pending)
        session.add(order)
        await session.flush()
        line = OrderLine(
            order_id=order.id, product_id=product.id, ordered_qty=2, allocated_qty=0, shipped_qty=0, needs_mapping=False
        )
        session.add(line)
        await session.commit()

        notification = await notifications.dispatch_notification(
            session,
            category=NotificationCategory.order_unfulfillable,
            urgency=NotificationUrgency.immediate,
            title="Order can't be fully allocated",
            body="short by 2",
            delivery_mode=NotificationDeliveryMode.immediate,
            related_entity_type="order",
            related_entity_id=order.id,
        )
        assert notification.read_at is None

        # Stock arrives and the order gets (re)allocated — it's no longer blocked.
        product.current_stock = 2
        await session.commit()
        await allocation.allocate_order(session, order)

        await session.refresh(notification)
        assert notification.read_at is not None

    async def test_material_forecast_notification_marked_read_once_back_to_ok(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.material_forecast_critical)
        await _set_type(session, NotificationCategory.material_forecast_warning)

        monkeypatch.setattr(notification_alerts, "compute_material_forecasts", lambda s, **kw: _forecasts_stub(["critical"]))
        await notification_alerts.check_material_forecast_alerts(session)
        result = await session.execute(select(Notification).where(Notification.category == NotificationCategory.material_forecast_critical))
        notification = result.scalar_one()
        assert notification.read_at is None

        monkeypatch.setattr(notification_alerts, "compute_material_forecasts", lambda s, **kw: _forecasts_stub(["ok"]))
        await notification_alerts.check_material_forecast_alerts(session)

        await session.refresh(notification)
        assert notification.read_at is not None

    async def test_pending_order_threshold_notification_marked_read_once_back_under(self, session):
        await _set_type(session, NotificationCategory.pending_order_threshold)
        settings = await notifications.get_notification_settings(session)
        settings.pending_order_threshold = 1
        await session.commit()

        session.add(Order(status=OrderStatus.pending))
        await session.commit()
        await notification_alerts.check_pending_order_threshold(session)
        result = await session.execute(select(Notification).where(Notification.category == NotificationCategory.pending_order_threshold))
        notification = result.scalar_one()
        assert notification.read_at is None

        order = (await session.execute(select(Order))).scalars().first()
        order.status = OrderStatus.shipped
        await session.commit()
        await notification_alerts.check_pending_order_threshold(session)

        await session.refresh(notification)
        assert notification.read_at is not None


class TestQuietHours:
    def _settings(self, **overrides) -> NotificationSettings:
        base = dict(quiet_hours_enabled=True, quiet_hours_start=22, quiet_hours_end=7)
        base.update(overrides)
        return NotificationSettings(id=1, **base)

    def test_inside_an_overnight_window(self):
        settings = self._settings()
        assert notifications._in_quiet_hours(settings, now=datetime(2026, 1, 1, 23, 0)) is True
        assert notifications._in_quiet_hours(settings, now=datetime(2026, 1, 1, 3, 0)) is True

    def test_outside_an_overnight_window(self):
        settings = self._settings()
        assert notifications._in_quiet_hours(settings, now=datetime(2026, 1, 1, 12, 0)) is False

    def test_disabled_is_never_quiet(self):
        settings = self._settings(quiet_hours_enabled=False)
        assert notifications._in_quiet_hours(settings, now=datetime(2026, 1, 1, 23, 0)) is False

    def test_zero_width_window_is_treated_as_disabled(self):
        settings = self._settings(quiet_hours_start=5, quiet_hours_end=5)
        assert notifications._in_quiet_hours(settings, now=datetime(2026, 1, 1, 5, 0)) is False

    async def test_immediate_urgency_bypasses_quiet_hours(self, session):
        settings = await notifications.get_notification_settings(session)
        settings.quiet_hours_enabled = True
        settings.quiet_hours_start = 0
        settings.quiet_hours_end = 23
        settings.pushover_enabled = False
        await session.commit()

        notification = await notifications.dispatch_notification(
            session,
            category=NotificationCategory.daily_summary,
            urgency=NotificationUrgency.immediate,
            title="Daily order summary",
            body="body",
            delivery_mode=NotificationDeliveryMode.immediate,
        )
        assert notification is not None
        assert notification.read_at is None  # in-app record always stands regardless of quiet hours

    async def test_off_delivery_mode_skips_the_in_app_log_entirely(self, session):
        notification = await notifications.dispatch_notification(
            session,
            category=NotificationCategory.pending_order_threshold,
            urgency=NotificationUrgency.digest,
            title="Should never be logged",
            body="body",
            delivery_mode=NotificationDeliveryMode.off,
        )
        assert notification is None
        assert await _notification_titles(session) == []


class TestDigestRouting:
    """flush_digest batches on delivery_mode (how the user asked to receive it), never on
    urgency (how important it is). Batching on urgency double-sent anything immediate whose
    urgency happened to be digest, and never sent anything digest whose urgency happened to
    be immediate."""

    async def _flush_recording(self, session, monkeypatch) -> list[tuple[str, str]]:
        sent: list[tuple[str, str]] = []

        async def _record(_session, _settings, title, body, _ttl=None):
            sent.append((title, body))

        monkeypatch.setattr(notifications, "_deliver_external", _record)
        settings = await notifications.get_notification_settings(session)
        settings.digest_hours_local = ""  # no schedule: flush on this call
        await session.commit()
        await notifications.flush_digest(session)
        return sent

    async def test_an_immediately_delivered_alert_is_not_also_swept_into_the_digest(
        self, session, monkeypatch
    ):
        # order_unfulfillable carries urgency=digest in code but the user set it to deliver
        # right away — it must go out exactly once, at dispatch.
        await notifications.dispatch_notification(
            session,
            category=NotificationCategory.order_unfulfillable,
            urgency=NotificationUrgency.digest,
            title="Order #242: 3 items short",
            body="body",
            delivery_mode=NotificationDeliveryMode.immediate,
        )

        assert await self._flush_recording(session, monkeypatch) == []

    async def test_a_digest_delivered_alert_with_immediate_urgency_still_gets_swept(
        self, session, monkeypatch
    ):
        # The mirror case: order_blocked carries urgency=immediate in code, but the user set
        # it to Digest. It has to reach the digest, or it reaches nothing at all.
        await notifications.dispatch_notification(
            session,
            category=NotificationCategory.order_blocked,
            urgency=NotificationUrgency.immediate,
            title="Order #300 blocked: 2 items with no BOM",
            body="body",
            delivery_mode=NotificationDeliveryMode.digest,
        )

        sent = await self._flush_recording(session, monkeypatch)
        assert len(sent) == 1
        assert "Order #300 blocked" in sent[0][1]

    async def test_a_flushed_notification_is_never_flushed_twice(self, session, monkeypatch):
        await notifications.dispatch_notification(
            session,
            category=NotificationCategory.material_forecast_warning,
            urgency=NotificationUrgency.digest,
            title="Filament is running low",
            body="body",
            delivery_mode=NotificationDeliveryMode.digest,
        )

        assert len(await self._flush_recording(session, monkeypatch)) == 1
        assert await self._flush_recording(session, monkeypatch) == []

    async def test_digest_body_lines_carry_each_notification_title(self, session, monkeypatch):
        for title in ("Order #242: 3 items short", "Order #243: 1 item short"):
            await notifications.dispatch_notification(
                session,
                category=NotificationCategory.order_unfulfillable,
                urgency=NotificationUrgency.digest,
                title=title,
                body="body",
                delivery_mode=NotificationDeliveryMode.digest,
            )

        [(title, body)] = await self._flush_recording(session, monkeypatch)
        assert title == "Order Alert: 2 items"
        # Distinguishable lines — the whole point of the roll-up. Generic per-alert titles
        # used to render this as the same string repeated.
        assert body == "- Order #242: 3 items short\n- Order #243: 1 item short"


class TestDigestSchedule:
    def _settings(self, **overrides) -> NotificationSettings:
        base = dict(digest_hours_local="9,17", digest_last_fired_at=None)
        base.update(overrides)
        return NotificationSettings(id=1, **base)

    def test_not_due_before_the_first_slot_of_the_day(self):
        settings = self._settings(digest_last_fired_at=datetime(2026, 1, 1, 17, 0, tzinfo=timezone.utc))
        assert notifications._digest_due(settings, now=datetime(2026, 1, 2, 8, 0)) is False

    def test_due_once_a_slot_has_passed(self):
        settings = self._settings(digest_last_fired_at=datetime(2026, 1, 1, 17, 0, tzinfo=timezone.utc))
        assert notifications._digest_due(settings, now=datetime(2026, 1, 2, 9, 30)) is True

    def test_not_due_again_within_the_same_slot(self):
        settings = self._settings(digest_last_fired_at=datetime(2026, 1, 2, 9, 5, tzinfo=timezone.utc))
        assert notifications._digest_due(settings, now=datetime(2026, 1, 2, 9, 50)) is False
        assert notifications._digest_due(settings, now=datetime(2026, 1, 2, 16, 0)) is False

    def test_due_again_at_the_next_slot(self):
        settings = self._settings(digest_last_fired_at=datetime(2026, 1, 2, 9, 5, tzinfo=timezone.utc))
        assert notifications._digest_due(settings, now=datetime(2026, 1, 2, 17, 10)) is True

    def test_a_missed_slot_fires_late_rather_than_being_skipped(self):
        # Machine asleep at 17:00, woken at 21:00 — the 17:00 digest still goes out.
        settings = self._settings(digest_last_fired_at=datetime(2026, 1, 2, 9, 0, tzinfo=timezone.utc))
        assert notifications._digest_due(settings, now=datetime(2026, 1, 2, 21, 0)) is True

    def test_no_configured_hours_means_flush_every_tick(self):
        settings = self._settings(digest_hours_local="")
        assert notifications._digest_due(settings, now=datetime(2026, 1, 2, 3, 0)) is True

    def test_never_fired_is_always_due_once_a_slot_has_passed(self):
        assert notifications._digest_due(self._settings(), now=datetime(2026, 1, 2, 12, 0)) is True

    async def test_a_pending_notification_waits_for_its_slot(self, session, monkeypatch):
        sent: list[tuple[str, str]] = []

        async def _record(_session, _settings, title, body, _ttl=None):
            sent.append((title, body))

        monkeypatch.setattr(notifications, "_deliver_external", _record)
        settings = await notifications.get_notification_settings(session)
        settings.digest_hours_local = "9,17"
        settings.digest_last_fired_at = datetime.now(timezone.utc)  # this slot already served
        await session.commit()

        await notifications.dispatch_notification(
            session,
            category=NotificationCategory.order_unfulfillable,
            urgency=NotificationUrgency.digest,
            title="Order #242: 1 item short",
            body="body",
            delivery_mode=NotificationDeliveryMode.digest,
        )
        await notifications.flush_digest(session)

        assert sent == []
        result = await session.execute(select(Notification))
        assert all(n.digest_sent_at is None for n in result.scalars())

    async def test_an_empty_due_slot_is_still_marked_served(self, session, monkeypatch):
        """Otherwise the slot stays due, and the next notification to arrive goes out within
        one scheduler tick — exactly the un-batched trickle the schedule exists to stop."""
        monkeypatch.setattr(notifications, "_deliver_external", _noop_deliver)
        settings = await notifications.get_notification_settings(session)
        settings.digest_hours_local = ""
        settings.digest_last_fired_at = None
        await session.commit()

        await notifications.flush_digest(session)

        settings = await notifications.get_notification_settings(session)
        assert settings.digest_last_fired_at is not None


async def _noop_deliver(_session, _settings, _title, _body, _ttl=None):
    return None


class TestDigestBodyFitsThePhone:
    """iOS cuts a push off after ~7 lines, so a digest lists items only while the whole message
    fits, and otherwise summarises by category — a long list was being cut mid-item."""

    async def _flush(self, session, monkeypatch) -> tuple[str, str]:
        sent: list[tuple[str, str]] = []

        async def _record(_session, _settings, title, body, _ttl=None):
            sent.append((title, body))

        monkeypatch.setattr(notifications, "_deliver_external", _record)
        settings = await notifications.get_notification_settings(session)
        settings.digest_hours_local = ""
        await session.commit()
        await notifications.flush_digest(session)
        assert len(sent) == 1
        return sent[0]

    async def _material(self, session, name: str, category: str) -> Material:
        row = MaterialCategory(name=category, sort_order=1)
        existing = await session.execute(select(MaterialCategory).where(MaterialCategory.name == category))
        row = existing.scalar_one_or_none() or row
        session.add(row)
        await session.flush()
        material = Material(
            name=name, category=LegacyMaterialCategory.other, category_id=row.id, unit=MaterialUnit.each
        )
        session.add(material)
        await session.commit()
        return material

    async def _warn(self, session, material: Material, name: str | None = None) -> None:
        await notifications.dispatch_notification(
            session,
            category=NotificationCategory.material_forecast_warning,
            urgency=NotificationUrgency.digest,
            title=f"{name or material.name} is running low",
            body="body",
            delivery_mode=NotificationDeliveryMode.digest,
            related_entity_type="material",
            related_entity_id=material.id,
        )

    async def test_a_few_items_are_listed_in_full(self, session, monkeypatch):
        for name in ("Bambu Lab | PLA Matte | Ice Blue", "Magnet | 6x3mm Disk"):
            await self._warn(session, await self._material(session, name, "Filament"))

        title, body = await self._flush(session, monkeypatch)

        assert title == "Stock Alert: 2 items"
        assert body == "- Bambu Lab | PLA Matte | Ice Blue\n- Magnet | 6x3mm Disk"

    async def test_a_critical_material_keeps_a_marker_among_plain_names(self, session, monkeypatch):
        await self._warn(session, await self._material(session, "Ice Blue", "Filament"))
        black = await self._material(session, "Black", "Filament")
        await notifications.dispatch_notification(
            session,
            category=NotificationCategory.material_forecast_critical,
            urgency=NotificationUrgency.immediate,
            title="Black is critically low",
            body="body",
            delivery_mode=NotificationDeliveryMode.digest,
            related_entity_type="material",
            related_entity_id=black.id,
        )

        _, body = await self._flush(session, monkeypatch)

        assert body == "- Ice Blue\n- Black (critical)"

    async def test_too_many_items_become_counts_by_material_category(self, session, monkeypatch):
        for i in range(8):
            await self._warn(session, await self._material(session, f"Bambu Lab | PLA Basic | Colour {i}", "Filament"))
        await self._warn(session, await self._material(session, "Magnet | 6x3mm Disk", "Hardware"))
        await self._warn(session, await self._material(session, "Bottle Opener Insert", "Hardware"))
        await self._warn(session, await self._material(session, "Mailer Box", "Packaging"))

        title, body = await self._flush(session, monkeypatch)

        assert title == "Stock Alert: 11 items"
        assert body == "8 × Filament low\n2 × Hardware low\n1 × Packaging low"
        assert len(body) <= notifications._DIGEST_DETAIL_CHAR_BUDGET

    async def test_counts_cover_non_material_alerts_and_critical_materials(self, session, monkeypatch):
        for i in range(4):
            await notifications.dispatch_notification(
                session,
                category=NotificationCategory.order_unfulfillable,
                urgency=NotificationUrgency.digest,
                title=f"Order #{240 + i} \u2014 3 items short on a very long product name here",
                body="body",
                delivery_mode=NotificationDeliveryMode.digest,
            )
        material = await self._material(session, "Bambu Lab | PETG HF | Black", "Filament")
        await notifications.dispatch_notification(
            session,
            category=NotificationCategory.material_forecast_critical,
            urgency=NotificationUrgency.immediate,
            title="Bambu Lab | PETG HF | Black is critically low",
            body="body",
            delivery_mode=NotificationDeliveryMode.digest,
            related_entity_type="material",
            related_entity_id=material.id,
        )

        title, body = await self._flush(session, monkeypatch)

        assert body == "4 × Orders short on stock\n1 × Filament critically low"
        assert title == "Alerts: 5 items"

    async def test_a_material_deleted_before_the_flush_falls_back_to_a_generic_label(self, session, monkeypatch):
        for i in range(8):
            await notifications.dispatch_notification(
                session,
                category=NotificationCategory.material_forecast_warning,
                urgency=NotificationUrgency.digest,
                title=f"Some Long Material Name Number {i} is running low",
                body="body",
                delivery_mode=NotificationDeliveryMode.digest,
                related_entity_type="material",
                related_entity_id=9999 + i,
            )

        _, body = await self._flush(session, monkeypatch)

        assert body == "8 × Material low"


class TestPushoverExpiry:
    """Pushover's `ttl` is the only handle on a delivered notification — there is no
    resolve-driven clear, so routine alerts age off on a timer and blockers never do."""

    def _settings(self, **overrides) -> NotificationSettings:
        base = dict(pushover_expiry_hours=24)
        base.update(overrides)
        return NotificationSettings(id=1, **base)

    def test_routine_alerts_expire_after_the_configured_hours(self):
        assert notifications._expiry_seconds(self._settings(), NotificationUrgency.digest) == 24 * 3600

    def test_the_period_is_configurable(self):
        settings = self._settings(pushover_expiry_hours=4)
        assert notifications._expiry_seconds(settings, NotificationUrgency.digest) == 4 * 3600

    def test_zero_hours_disables_expiry(self):
        settings = self._settings(pushover_expiry_hours=0)
        assert notifications._expiry_seconds(settings, NotificationUrgency.digest) is None

    def test_blockers_and_failures_never_expire(self):
        # An order that can never be built, or a backup that failed, doesn't stop being true
        # after a day — deleting it off the lock screen would lose the only prompt there was.
        assert notifications._expiry_seconds(self._settings(), NotificationUrgency.immediate) is None

    async def test_dispatch_passes_the_ttl_for_a_routine_alert(self, session, monkeypatch):
        ttls: list[int | None] = []

        async def _record(_session, _settings, _title, _body, ttl=None):
            ttls.append(ttl)

        monkeypatch.setattr(notifications, "_deliver_external", _record)
        settings = await notifications.get_notification_settings(session)
        settings.pushover_expiry_hours = 6
        await session.commit()

        await notifications.dispatch_notification(
            session,
            category=NotificationCategory.order_unfulfillable,
            urgency=NotificationUrgency.digest,
            title="Order #242: 1 item short",
            body="body",
            delivery_mode=NotificationDeliveryMode.immediate,
        )
        await notifications.dispatch_notification(
            session,
            category=NotificationCategory.order_blocked,
            urgency=NotificationUrgency.immediate,
            title="Order #300 blocked: 1 item with no BOM",
            body="body",
            delivery_mode=NotificationDeliveryMode.immediate,
        )

        assert ttls == [6 * 3600, None]

    async def test_a_digest_batch_containing_a_blocker_does_not_expire(self, session, monkeypatch):
        ttls: list[int | None] = []

        async def _record(_session, _settings, _title, _body, ttl=None):
            ttls.append(ttl)

        monkeypatch.setattr(notifications, "_deliver_external", _record)
        settings = await notifications.get_notification_settings(session)
        settings.digest_hours_local = ""
        await session.commit()

        for urgency in (NotificationUrgency.digest, NotificationUrgency.immediate):
            await notifications.dispatch_notification(
                session,
                category=NotificationCategory.order_unfulfillable,
                urgency=urgency,
                title=f"{urgency.value} item",
                body="body",
                delivery_mode=NotificationDeliveryMode.digest,
            )

        await notifications.flush_digest(session)
        assert ttls == [None]

    async def test_an_all_routine_digest_batch_expires(self, session, monkeypatch):
        ttls: list[int | None] = []

        async def _record(_session, _settings, _title, _body, ttl=None):
            ttls.append(ttl)

        monkeypatch.setattr(notifications, "_deliver_external", _record)
        settings = await notifications.get_notification_settings(session)
        settings.digest_hours_local = ""
        settings.pushover_expiry_hours = 12
        await session.commit()

        await notifications.dispatch_notification(
            session,
            category=NotificationCategory.order_unfulfillable,
            urgency=NotificationUrgency.digest,
            title="Order #242: 1 item short",
            body="body",
            delivery_mode=NotificationDeliveryMode.digest,
        )

        await notifications.flush_digest(session)
        assert ttls == [12 * 3600]

    async def test_send_pushover_omits_ttl_when_unset(self, session, monkeypatch):
        captured: dict = {}

        class _Response:
            status_code = 200

            def json(self):
                return {"status": 1}

        class _Client:
            def __init__(self, **_kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_exc):
                return False

            async def post(self, _url, data=None):
                captured.update(data or {})
                return _Response()

        monkeypatch.setattr(notifications.httpx, "AsyncClient", _Client)
        monkeypatch.setattr(notifications.app_settings, "pushover_app_api_token", "token")

        await notifications.send_pushover("userkey", "title", "body")
        assert "ttl" not in captured

        await notifications.send_pushover("userkey", "title", "body", ttl_seconds=3600)
        assert captured["ttl"] == "3600"


class TestSummaryDueCalculation:
    def _settings(self, **overrides) -> NotificationSettings:
        base = dict(
            daily_summary_enabled=True,
            daily_summary_frequency=SummaryFrequency.daily,
            daily_summary_hour_local=18,
            daily_summary_day_of_week=None,
            daily_summary_last_fired_at=None,
        )
        base.update(overrides)
        return NotificationSettings(id=1, **base)

    @pytest.mark.parametrize(
        "hour,last_run_iso,expected",
        [
            (18, None, True),
            (18, "2026-08-09T18:30:00", False),
            (18, "2026-08-08T18:30:00", True),
            (18, "2026-08-09T10:00:00", True),
            (10, None, False),
        ],
    )
    def test_daily_due_calculation(self, hour, last_run_iso, expected):
        last = datetime.fromisoformat(last_run_iso).astimezone() if last_run_iso else None
        settings = self._settings(daily_summary_last_fired_at=last)
        now = datetime(2026, 8, 9, hour, 0, 0)
        assert notification_summary._is_due(now, settings) is expected

    def test_disabled_never_due(self):
        settings = self._settings(daily_summary_enabled=False)
        assert notification_summary._is_due(datetime(2026, 8, 9, 18, 0, 0), settings) is False

    def test_weekly_only_fires_on_the_configured_day(self):
        settings = self._settings(daily_summary_frequency=SummaryFrequency.weekly, daily_summary_day_of_week=0)  # Monday
        monday = datetime(2026, 8, 10, 18, 0, 0)  # a Monday
        tuesday = datetime(2026, 8, 11, 18, 0, 0)
        assert monday.weekday() == 0
        assert notification_summary._is_due(monday, settings) is True
        assert notification_summary._is_due(tuesday, settings) is False

    def test_weekly_does_not_refire_later_the_same_day(self):
        settings = self._settings(
            daily_summary_frequency=SummaryFrequency.weekly,
            daily_summary_day_of_week=0,
            daily_summary_last_fired_at=datetime(2026, 8, 10, 18, 5, 0, tzinfo=timezone.utc),
        )
        later_same_monday = datetime(2026, 8, 10, 19, 0, 0)
        assert notification_summary._is_due(later_same_monday, settings) is False

    def test_weekly_with_no_day_configured_never_fires(self):
        settings = self._settings(daily_summary_frequency=SummaryFrequency.weekly, daily_summary_day_of_week=None)
        assert notification_summary._is_due(datetime(2026, 8, 10, 18, 0, 0), settings) is False


class TestSummaryAggregation:
    def _order(
        self,
        *,
        product_id: int,
        shipped_at: datetime,
        subtotal,
        shipping_charged,
        payment_fees,
        shipping_cost_snapshot,
        shipped_qty: int,
        cost_per_unit_snapshot,
    ) -> Order:
        order = Order(
            status=OrderStatus.shipped,
            shipped_at=shipped_at,
            subtotal=subtotal,
            shipping_charged=shipping_charged,
            payment_fees=payment_fees,
            shipping_cost_snapshot=shipping_cost_snapshot,
        )
        order.lines = [
            OrderLine(
                ordered_qty=shipped_qty,
                allocated_qty=shipped_qty,
                shipped_qty=shipped_qty,
                product_id=product_id,
                needs_mapping=False,
                cost_per_unit_snapshot=cost_per_unit_snapshot,
            )
        ]
        return order

    async def test_aggregates_revenue_profit_and_items_and_flags_pending_cogs(self, session, monkeypatch):
        now = datetime(2026, 8, 9, 12, 0, 0, tzinfo=timezone.utc)
        window_start = now - timedelta(days=1)

        product = Product(name="Widget")
        session.add(product)
        await session.flush()

        clean_order = self._order(
            product_id=product.id,
            shipped_at=now - timedelta(hours=1),
            subtotal=Decimal("50.00"),
            shipping_charged=Decimal("5.00"),
            payment_fees=Decimal("3.00"),
            shipping_cost_snapshot=Decimal("2.00"),
            shipped_qty=2,
            cost_per_unit_snapshot=Decimal("10.00"),
        )
        pending_order = self._order(
            product_id=product.id,
            shipped_at=now - timedelta(hours=2),
            subtotal=Decimal("30.00"),
            shipping_charged=Decimal("4.00"),
            payment_fees=Decimal("2.00"),
            shipping_cost_snapshot=Decimal("1.50"),
            shipped_qty=1,
            cost_per_unit_snapshot=None,  # never allocated a cost — COGS pending
        )
        too_old_order = self._order(
            product_id=product.id,
            shipped_at=window_start - timedelta(days=1),
            subtotal=Decimal("999.00"),
            shipping_charged=Decimal("0"),
            payment_fees=Decimal("0"),
            shipping_cost_snapshot=Decimal("0"),
            shipped_qty=99,
            cost_per_unit_snapshot=Decimal("0"),
        )
        session.add_all([clean_order, pending_order, too_old_order])
        await session.commit()

        settings = await notifications.get_notification_settings(session)
        settings.daily_summary_enabled = True
        settings.daily_summary_hour_local = 12
        settings.daily_summary_last_fired_at = window_start
        settings.pushover_enabled = False
        await session.commit()

        monkeypatch.setattr(notification_summary, "get_kitting_cogs_by_order", _no_kitting_cogs)
        monkeypatch.setattr(notification_summary, "datetime", _FixedDatetime(now=now, utcnow=now))

        await notification_summary.maybe_fire_order_summary(session, settings)

        result = await session.execute(select(Notification).where(Notification.category == NotificationCategory.daily_summary))
        summary = result.scalar_one()

        assert "2 orders shipped, 3 items" in summary.body
        # revenue = (50+5) + (30+4) = 89.00; default currency is GBP (see seed), so £.
        assert "Revenue: £89.00" in summary.body
        # clean order profit = 50+5-3-2-(10*2) = 30.00; pending order has no cost snapshot, so
        # _compute_net_profit treats its materials cost as £0: 30+4-2-1.5-0 = 30.50. Total: 60.50.
        assert "Net profit: £60.50" in summary.body
        assert "1 order" in summary.body and "pending cost sync" in summary.body

        refreshed_settings = await notifications.get_notification_settings(session)
        assert refreshed_settings.daily_summary_last_fired_at is not None

    async def test_no_shipped_orders_advances_watermark_without_dispatching(self, session, monkeypatch):
        settings = await notifications.get_notification_settings(session)
        settings.daily_summary_enabled = True
        settings.daily_summary_hour_local = 12
        settings.daily_summary_last_fired_at = datetime(2026, 8, 8, 12, 0, 0, tzinfo=timezone.utc)
        await session.commit()

        fixed_now = datetime(2026, 8, 9, 12, 0, 0, tzinfo=timezone.utc)
        monkeypatch.setattr(notification_summary, "datetime", _FixedDatetime(now=fixed_now, utcnow=fixed_now))

        await notification_summary.maybe_fire_order_summary(session, settings)

        result = await session.execute(select(Notification).where(Notification.category == NotificationCategory.daily_summary))
        assert result.scalar_one_or_none() is None

    async def test_a_new_summary_marks_the_previous_one_read(self, session, monkeypatch):
        product = Product(name="Widget")
        session.add(product)
        await session.flush()

        settings = await notifications.get_notification_settings(session)
        settings.daily_summary_enabled = True
        settings.daily_summary_hour_local = 12
        settings.daily_summary_last_fired_at = datetime(2026, 8, 8, 12, 0, 0, tzinfo=timezone.utc)
        settings.pushover_enabled = False
        await session.commit()

        monkeypatch.setattr(notification_summary, "get_kitting_cogs_by_order", _no_kitting_cogs)

        first_shipped = datetime(2026, 8, 9, 11, 0, 0, tzinfo=timezone.utc)
        session.add(
            self._order(
                product_id=product.id,
                shipped_at=first_shipped,
                subtotal=Decimal("10.00"),
                shipping_charged=Decimal("0"),
                payment_fees=Decimal("0"),
                shipping_cost_snapshot=Decimal("0"),
                shipped_qty=1,
                cost_per_unit_snapshot=Decimal("0"),
            )
        )
        await session.commit()

        first_now = datetime(2026, 8, 9, 12, 0, 0, tzinfo=timezone.utc)
        monkeypatch.setattr(notification_summary, "datetime", _FixedDatetime(now=first_now, utcnow=first_now))
        await notification_summary.maybe_fire_order_summary(session, settings)

        result = await session.execute(select(Notification).where(Notification.category == NotificationCategory.daily_summary))
        first_summary = result.scalar_one()
        assert first_summary.read_at is None

        second_shipped = datetime(2026, 8, 10, 11, 0, 0, tzinfo=timezone.utc)
        session.add(
            self._order(
                product_id=product.id,
                shipped_at=second_shipped,
                subtotal=Decimal("20.00"),
                shipping_charged=Decimal("0"),
                payment_fees=Decimal("0"),
                shipping_cost_snapshot=Decimal("0"),
                shipped_qty=1,
                cost_per_unit_snapshot=Decimal("0"),
            )
        )
        await session.commit()

        second_now = datetime(2026, 8, 10, 12, 0, 0, tzinfo=timezone.utc)
        monkeypatch.setattr(notification_summary, "datetime", _FixedDatetime(now=second_now, utcnow=second_now))
        await notification_summary.maybe_fire_order_summary(session, settings)

        result = await session.execute(
            select(Notification).where(Notification.category == NotificationCategory.daily_summary).order_by(Notification.id)
        )
        summaries = result.scalars().all()
        assert len(summaries) == 2
        await session.refresh(summaries[0])
        assert summaries[0].read_at is not None  # superseded by the new one
        assert summaries[1].read_at is None


class TestNotificationHistoryWindow:
    """The in-app notification window (list_notifications with unread_only=False, what
    NotificationCenter polls) only shows a rolling window of history — a read notification
    older than NOTIFICATION_HISTORY_DAYS drops off, but an unread one never ages out."""

    async def _add(self, session, *, created_at: datetime, read: bool, title: str) -> Notification:
        notification = Notification(
            category=NotificationCategory.pending_order_threshold,
            urgency=NotificationUrgency.digest,
            delivery_mode=NotificationDeliveryMode.digest,
            title=title,
            body="body",
            created_at=created_at,
            read_at=created_at if read else None,
        )
        session.add(notification)
        await session.commit()
        return notification

    async def test_old_read_notification_drops_out_of_the_window(self, session):
        now = datetime.now(timezone.utc)
        await self._add(session, created_at=now - timedelta(days=3), read=True, title="old read")
        await self._add(session, created_at=now - timedelta(hours=1), read=True, title="recent read")

        items, total = await notifications.list_notifications(session)
        titles = [n.title for n in items]
        assert "old read" not in titles
        assert "recent read" in titles
        assert total == 1

    async def test_old_unread_notification_never_ages_out(self, session):
        now = datetime.now(timezone.utc)
        await self._add(session, created_at=now - timedelta(days=30), read=False, title="old unread")

        items, total = await notifications.list_notifications(session)
        assert [n.title for n in items] == ["old unread"]
        assert total == 1


async def _no_kitting_cogs(session, order_ids):
    return {}


class _FixedDatetime:
    """A drop-in for the `datetime` name inside notification_summary: `.now()` (naive,
    for `_is_due`'s local-hour check) and `.now(timezone.utc)` (aware, for the query
    window) both resolve to fixed values instead of the real wall clock."""

    def __init__(self, *, now: datetime, utcnow: datetime):
        self._now = now
        self._utcnow = utcnow

    def now(self, tz=None):
        return self._now if tz is None else self._utcnow.astimezone(tz)


def _low(status: str, *, below_floor: bool = False, on_order: int = 0, material_id: int = 1, name: str = "Insert"):
    forecast = _forecast(material_id, status, name)
    forecast.below_floor = below_floor
    forecast.on_order_qty = Decimal(on_order)
    return forecast


def _stub(monkeypatch, module, *forecasts):
    async def fake(_session, **_kw):
        return list(forecasts)

    monkeypatch.setattr(module, "compute_material_forecasts", fake)


class TestLowStockRepeats:
    async def test_warning_repeats_at_most_once_in_seven_days(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.material_forecast_warning)
        for status in ("warning", "ok", "warning"):
            _stub(monkeypatch, notification_alerts, _low(status))
            await notification_alerts.check_material_forecast_alerts(session)
        assert len(await _notification_titles(session)) == 1

        for row in (await session.execute(select(Notification))).scalars():
            row.created_at = datetime.now(timezone.utc) - timedelta(days=8)
        await session.commit()
        for status in ("ok", "warning"):
            _stub(monkeypatch, notification_alerts, _low(status))
            await notification_alerts.check_material_forecast_alerts(session)
        assert len(await _notification_titles(session)) == 2

    async def test_critical_still_alerts_inside_the_quiet_period(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.material_forecast_warning)
        await _set_type(session, NotificationCategory.material_forecast_critical)
        for status in ("warning", "critical"):
            _stub(monkeypatch, notification_alerts, _low(status))
            await notification_alerts.check_material_forecast_alerts(session)
        assert len(await _notification_titles(session)) == 2

    async def test_under_the_reorder_level_is_low_without_sales_history(self, session, monkeypatch):
        await _set_type(session, NotificationCategory.material_forecast_warning)
        _stub(monkeypatch, notification_alerts, _low("insufficient_data", below_floor=True))
        await notification_alerts.check_material_forecast_alerts(session)
        assert await _notification_titles(session) == ["Insert is running low"]


class TestLowStockDigest:
    async def _fire(self, session, monkeypatch, *forecasts):
        _stub(monkeypatch, low_stock_digest, *forecasts)
        settings = await notifications.get_notification_settings(session)
        settings.low_stock_digest_day_of_week = datetime.now().weekday()
        settings.low_stock_digest_hour_local = 0
        await low_stock_digest.maybe_fire_low_stock_digest(session, settings)
        return list((await session.execute(select(Notification))).scalars())

    async def test_lists_low_materials_with_nothing_on_order_critical_first(self, session, monkeypatch):
        rows = await self._fire(
            session,
            monkeypatch,
            _low("warning", material_id=1, name="Apple"),
            _low("critical", material_id=2, name="Zinc"),
            _low("warning", material_id=3, name="Ordered", on_order=5),
            _low("ok", material_id=4, name="Fine"),
        )
        assert [(r.title, r.body) for r in rows] == [("Weekly low stock: 2 items", "- Zinc (critical)\n- Apple")]

    async def test_fires_once_and_says_nothing_when_nothing_is_low(self, session, monkeypatch):
        assert await self._fire(session, monkeypatch, _low("ok")) == []
        assert await self._fire(session, monkeypatch, _low("warning")) == []

    def test_long_lists_are_cut_at_a_whole_line(self):
        body = low_stock_digest._body([f"- Material number {n}" for n in range(40)])
        assert len(body) <= 250
        assert body.endswith("more")
