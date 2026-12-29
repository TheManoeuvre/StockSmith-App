from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.notification import NotificationCategory, NotificationDeliveryMode, NotificationUrgency, SummaryFrequency


class NotificationTypeSettingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    alert_type: NotificationCategory
    enabled: bool
    delivery_mode: NotificationDeliveryMode


class NotificationTypeSettingUpdate(BaseModel):
    alert_type: NotificationCategory
    enabled: bool
    delivery_mode: NotificationDeliveryMode


class NotificationSettingsRead(BaseModel):
    windows_notifications_enabled: bool
    pushover_enabled: bool
    # Last 4 characters only — see services/notifications.mask_pushover_key. None when no
    # key is stored.
    pushover_user_key_masked: str | None
    # Hours before a routine Pushover message deletes itself from the phone; 0 never expires.
    # Blockers and failures ignore it — see services/notifications._expiry_seconds.
    pushover_expiry_hours: int

    quiet_hours_enabled: bool
    quiet_hours_start: int
    quiet_hours_end: int

    # Local hours at which batched notifications actually go out. Exposed as a list rather
    # than the comma-separated string the column stores — see models/notification
    # .parse_digest_hours / format_digest_hours. Empty means "send as soon as the scheduler
    # next ticks", the pre-schedule behaviour.
    digest_hours: list[int]

    daily_summary_enabled: bool
    daily_summary_frequency: SummaryFrequency
    daily_summary_hour_local: int
    daily_summary_day_of_week: int | None

    stock_take_reminder_enabled: bool
    stock_take_reminder_frequency: SummaryFrequency
    stock_take_reminder_hour_local: int
    stock_take_reminder_day_of_week: int | None

    low_stock_digest_enabled: bool
    low_stock_digest_day_of_week: int
    low_stock_digest_hour_local: int

    pending_order_threshold: int
    notify_made_to_order_shortfalls: bool

    alert_types: list[NotificationTypeSettingRead]


class NotificationSettingsUpdate(BaseModel):
    windows_notifications_enabled: bool
    pushover_enabled: bool
    # This is a full-settings PUT, not a partial patch, so the semantics are: omit/leave as
    # the masked placeholder returned by GET to keep the stored key unchanged, send an empty
    # string to clear it, or send a new value to replace it. See routers/notifications.py's
    # _resolve_pushover_key for the masked-echo detection.
    pushover_user_key: str | None = None
    # Capped at a fortnight: past that the message has outlived any decision it could prompt,
    # and Pushover keeps nothing forever either.
    pushover_expiry_hours: int = Field(default=24, ge=0, le=336)

    quiet_hours_enabled: bool
    quiet_hours_start: int = Field(ge=0, le=23)
    quiet_hours_end: int = Field(ge=0, le=23)

    digest_hours: list[int] = Field(default_factory=list)

    daily_summary_enabled: bool
    daily_summary_frequency: SummaryFrequency
    daily_summary_hour_local: int = Field(ge=0, le=23)
    daily_summary_day_of_week: int | None = Field(default=None, ge=0, le=6)

    # Optional so a client that predates the reminder keeps working; omitted leaves it off.
    stock_take_reminder_enabled: bool = False
    stock_take_reminder_frequency: SummaryFrequency = SummaryFrequency.weekly
    stock_take_reminder_hour_local: int = Field(default=9, ge=0, le=23)
    stock_take_reminder_day_of_week: int | None = Field(default=None, ge=0, le=6)

    # Optional so a client that predates the digest keeps working; omitted means the default.
    low_stock_digest_enabled: bool = True
    low_stock_digest_day_of_week: int = Field(default=4, ge=0, le=6)
    low_stock_digest_hour_local: int = Field(default=9, ge=0, le=23)

    pending_order_threshold: int = Field(ge=1)
    # Optional so a client that predates it keeps working; omitted means off.
    notify_made_to_order_shortfalls: bool = False

    alert_types: list[NotificationTypeSettingUpdate]


class PushoverTestResult(BaseModel):
    success: bool
    reason: str | None = None


class NotificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category: NotificationCategory
    urgency: NotificationUrgency
    delivery_mode: NotificationDeliveryMode
    title: str
    body: str
    related_entity_type: str | None
    related_entity_id: int | None
    created_at: datetime
    read_at: datetime | None


class NotificationPage(BaseModel):
    items: list[NotificationRead]
    total: int


class UnreadCount(BaseModel):
    count: int
