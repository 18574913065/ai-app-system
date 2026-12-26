from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.security import utc_now
from app.models.user import Base, JSON_VARIANT

EQUIPMENT_STATUSES = ("idle", "in_use", "maintenance")

WORK_ORDER_STATUSES = (
    "draft",
    "released",
    "in_progress",
    "completed",
    "closed",
)
WORK_ORDER_PRIORITIES = ("low", "normal", "high", "urgent")

# 服务端状态机：key 为当前状态，value 为允许流转到的状态
WORK_ORDER_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"released"},
    "released": {"in_progress"},
    "in_progress": {"completed"},
    "completed": {"closed"},
    "closed": set(),
}


class MesWorkOrder(Base):
    __tablename__ = "mes_work_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    work_order_no: Mapped[str] = mapped_column(
        String(32), unique=True, index=True
    )
    product_code: Mapped[str] = mapped_column(String(64), index=True)
    product_name: Mapped[str] = mapped_column(String(128))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    unit: Mapped[str] = mapped_column(String(16), default="件")
    status: Mapped[str] = mapped_column(
        String(16), default="draft", index=True
    )
    priority: Mapped[str] = mapped_column(String(16), default="normal")
    production_line: Mapped[str | None] = mapped_column(String(64))
    planned_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    planned_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    actual_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    actual_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assignee_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    equipment_id: Mapped[int | None] = mapped_column(
        ForeignKey("mes_equipments.id", ondelete="SET NULL"), index=True
    )
    created_by: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    remark: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class ToolCall(Base):
    __tablename__ = "tool_calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("runs.id", ondelete="CASCADE"), index=True
    )
    tool_call_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(64), index=True)
    args: Mapped[dict | None] = mapped_column(JSON_VARIANT)
    result: Mapped[dict | None] = mapped_column(JSON_VARIANT)
    status: Mapped[str] = mapped_column(String(16), default="success")
    error: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    action: Mapped[str] = mapped_column(String(64), index=True)
    resource: Mapped[str] = mapped_column(String(32), index=True)
    resource_id: Mapped[int | None] = mapped_column(Integer)
    detail: Mapped[dict | None] = mapped_column(JSON_VARIANT)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )


class MesEquipment(Base):
    __tablename__ = "mes_equipments"

    id: Mapped[int] = mapped_column(primary_key=True)
    equipment_no: Mapped[str] = mapped_column(
        String(32), unique=True, index=True
    )
    name: Mapped[str] = mapped_column(String(128))
    model: Mapped[str] = mapped_column(String(128), default="")
    production_line: Mapped[str | None] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(
        String(16), default="idle", index=True
    )
    remark: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class MesEquipmentMaintenanceLog(Base):
    __tablename__ = "mes_equipment_maintenance_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    equipment_id: Mapped[int] = mapped_column(
        ForeignKey("mes_equipments.id", ondelete="CASCADE"), index=True
    )
    equipment_no: Mapped[str] = mapped_column(String(32))
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class MesProductionLog(Base):
    __tablename__ = "mes_production_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    work_order_id: Mapped[int] = mapped_column(
        ForeignKey("mes_work_orders.id", ondelete="CASCADE"), index=True
    )
    work_order_no: Mapped[str] = mapped_column(String(32))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    reporter_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    remark: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
