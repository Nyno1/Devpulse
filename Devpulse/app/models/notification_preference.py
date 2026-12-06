from datetime import time

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, String, Time, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin


class NotificationPreference(TimestampMixin, Base):
    __tablename__ = "notification_preferences"
    __table_args__ = (
        CheckConstraint(
            "alert_level IN ('all', 'incidents', 'critical')",
            name="alert_level",
        ),
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    alert_level: Mapped[str] = mapped_column(
        String(32), server_default=text("'all'"), default="all"
    )
    email_enabled: Mapped[bool] = mapped_column(
        Boolean, server_default=text("true"), default=True
    )
    push_enabled: Mapped[bool] = mapped_column(
        Boolean, server_default=text("true"), default=True
    )
    chat_enabled: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), default=False
    )
    pager_enabled: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), default=False
    )
    quiet_hours_enabled: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), default=False
    )
    quiet_start: Mapped[time] = mapped_column(
        Time, server_default=text("'22:00'"), default=time(22, 0)
    )
    quiet_end: Mapped[time] = mapped_column(
        Time, server_default=text("'07:00'"), default=time(7, 0)
    )
    timezone: Mapped[str] = mapped_column(
        String(64), server_default=text("'UTC'"), default="UTC"
    )

    def __repr__(self) -> str:
        return f"NotificationPreference(user_id={self.user_id!r})"
