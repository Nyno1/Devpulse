from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin
from app.models.enums import HealthState, HttpMethod, MonitorStatus, enum_column

if TYPE_CHECKING:
    from app.models.incident import Incident
    from app.models.monitor_check import MonitorCheck
    from app.models.user import User


class Monitor(TimestampMixin, Base):
    __tablename__ = "monitors"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_monitors_user_id_name"),
        CheckConstraint(
            "check_interval_seconds BETWEEN 30 AND 86400", name="interval_range"
        ),
        CheckConstraint("timeout_seconds BETWEEN 1 AND 60", name="timeout_range"),
        CheckConstraint(
            "timeout_seconds <= check_interval_seconds", name="timeout_le_interval"
        ),
        CheckConstraint(
            "expected_status_code BETWEEN 100 AND 599", name="expected_status_range"
        ),
        Index("ix_monitors_user_id", "user_id"),
        Index("ix_monitors_status_last_checked_at", "status", "last_checked_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    http_method: Mapped[HttpMethod] = mapped_column(
        enum_column(HttpMethod, "http_method"),
        nullable=False,
        default=HttpMethod.GET,
        server_default=HttpMethod.GET.value,
    )
    headers: Mapped[dict[str, str] | None] = mapped_column(JSONB, nullable=True)
    check_interval_seconds: Mapped[int] = mapped_column(
        nullable=False, default=60, server_default="60"
    )
    timeout_seconds: Mapped[int] = mapped_column(
        nullable=False, default=10, server_default="10"
    )
    expected_status_code: Mapped[int] = mapped_column(
        nullable=False, default=200, server_default="200"
    )
    show_on_status_page: Mapped[bool] = mapped_column(
        nullable=False, default=False, server_default="false"
    )
    status: Mapped[MonitorStatus] = mapped_column(
        enum_column(MonitorStatus, "monitor_status"),
        nullable=False,
        default=MonitorStatus.ACTIVE,
        server_default=MonitorStatus.ACTIVE.value,
    )
    health_state: Mapped[HealthState] = mapped_column(
        enum_column(HealthState, "health_state"),
        nullable=False,
        default=HealthState.UNKNOWN,
        server_default=HealthState.UNKNOWN.value,
    )
    last_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    owner: Mapped["User"] = relationship(back_populates="monitors")

    checks: Mapped[list["MonitorCheck"]] = relationship(
            back_populates="monitor", cascade="all, delete-orphan", passive_deletes=True
        )
    incidents: Mapped[list["Incident"]] = relationship(
            back_populates="monitor", cascade="all, delete-orphan", passive_deletes=True
        )

    def __repr__(self) -> str:
        return f"Monitor(id={self.id!r}, name={self.name!r}, url={self.url!r})"
