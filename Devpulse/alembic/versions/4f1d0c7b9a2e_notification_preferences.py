from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "4f1d0c7b9a2e"
down_revision: Union[str, Sequence[str], None] = "9c82dee6e424"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "notification_preferences",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("alert_level", sa.String(length=32), server_default=sa.text("'all'"), nullable=False),
        sa.Column("email_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("push_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("chat_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("pager_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("quiet_hours_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("quiet_start", sa.Time(), server_default=sa.text("'22:00'"), nullable=False),
        sa.Column("quiet_end", sa.Time(), server_default=sa.text("'07:00'"), nullable=False),
        sa.Column("timezone", sa.String(length=64), server_default=sa.text("'UTC'"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "alert_level IN ('all', 'incidents', 'critical')",
            name=op.f("ck_notification_preferences_alert_level"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_notification_preferences_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_notification_preferences")),
    )


def downgrade() -> None:
    op.drop_table("notification_preferences")
