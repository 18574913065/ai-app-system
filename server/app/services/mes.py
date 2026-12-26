from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import utc_now
from app.services.system import effective_data_scope
from app.models.mes import (
    EQUIPMENT_STATUSES,
    WORK_ORDER_PRIORITIES,
    WORK_ORDER_STATUSES,
    WORK_ORDER_TRANSITIONS,
    AuditLog,
    MesEquipment,
    MesEquipmentMaintenanceLog,
    MesProductionLog,
    MesWorkOrder,
)
from app.models.user import User
from app.schemas.mes import (
    EquipmentCreate,
    EquipmentUpdate,
    ProductionLogCreate,
    WorkOrderCreate,
    WorkOrderUpdate,
)


class WorkOrderNotFoundError(LookupError):
    """工单不存在，或当前用户无权查看。"""


class WorkOrderConflictError(RuntimeError):
    """状态流转冲突或重复建单。"""


class WorkOrderValidationError(ValueError):
    """工单参数不合法。"""


class EquipmentNotFoundError(LookupError):
    """设备不存在。"""


class EquipmentConflictError(RuntimeError):
    """设备编号冲突。"""


class EquipmentValidationError(ValueError):
    """设备参数不合法。"""


# 各状态下允许直接修改的字段
EDITABLE_FIELDS: dict[str, set[str]] = {
    "draft": {
        "product_code",
        "product_name",
        "quantity",
        "unit",
        "priority",
        "production_line",
        "planned_start",
        "planned_end",
        "assignee_id",
        "equipment_id",
        "remark",
    },
    "released": {
        "priority",
        "production_line",
        "planned_start",
        "planned_end",
        "assignee_id",
        "equipment_id",
        "remark",
    },
    "in_progress": {"assignee_id", "equipment_id", "remark"},
    "completed": {"remark"},
    "closed": set(),
}

STATUS_ACTIONS = {
    "released": "下达",
    "in_progress": "开工",
    "completed": "完工",
    "closed": "关闭",
}


def ownership_filter(user: User, data_scope: str):
    """按数据范围过滤工单：all 不过滤，own_or_assigned 仅本人创建或被指派。"""
    if data_scope == "all":
        return None
    return or_(
        MesWorkOrder.created_by == user.id,
        MesWorkOrder.assignee_id == user.id,
    )


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def attach_assignee_names(
    session: AsyncSession, orders: list[MesWorkOrder]
) -> None:
    ids = {order.assignee_id for order in orders if order.assignee_id}
    if not ids:
        for order in orders:
            order.assignee_name = None
    else:
        result = await session.execute(
            select(User.id, User.nickname).where(User.id.in_(ids))
        )
        names = dict(result.all())
        for order in orders:
            order.assignee_name = names.get(order.assignee_id)

    eq_ids = {order.equipment_id for order in orders if order.equipment_id}
    if not eq_ids:
        for order in orders:
            order.equipment_no = None
    else:
        result = await session.execute(
            select(MesEquipment.id, MesEquipment.equipment_no).where(
                MesEquipment.id.in_(eq_ids)
            )
        )
        eq_nos = dict(result.all())
        for order in orders:
            order.equipment_no = eq_nos.get(order.equipment_id)

    # 报工进度汇总
    order_ids = [order.id for order in orders]
    if order_ids:
        result = await session.execute(
            select(
                MesProductionLog.work_order_id,
                func.coalesce(func.sum(MesProductionLog.quantity), 0),
            )
            .where(MesProductionLog.work_order_id.in_(order_ids))
            .group_by(MesProductionLog.work_order_id)
        )
        qty_map = dict(result.all())
    else:
        qty_map = {}
    for order in orders:
        order.completed_quantity = float(qty_map.get(order.id, 0))


async def list_work_orders(
    session: AsyncSession,
    user: User,
    *,
    keyword: str | None = None,
    status: str | None = None,
    production_line: str | None = None,
    assignee_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = 1,
    page_size: int = 10,
) -> tuple[list[MesWorkOrder], int]:
    statement = select(MesWorkOrder)
    data_scope = await effective_data_scope(session, user)
    scope = ownership_filter(user, data_scope)
    if scope is not None:
        statement = statement.where(scope)
    if keyword and keyword.strip():
        pattern = f"%{escape_like(keyword.strip())}%"
        statement = statement.where(
            or_(
                MesWorkOrder.work_order_no.ilike(pattern, escape="\\"),
                MesWorkOrder.product_code.ilike(pattern, escape="\\"),
                MesWorkOrder.product_name.ilike(pattern, escape="\\"),
            )
        )
    if status:
        if status not in WORK_ORDER_STATUSES:
            raise WorkOrderValidationError("不支持的状态筛选")
        statement = statement.where(MesWorkOrder.status == status)
    if production_line and production_line.strip():
        statement = statement.where(
            MesWorkOrder.production_line.ilike(
                f"%{escape_like(production_line.strip())}%", escape="\\"
            )
        )
    if assignee_id is not None:
        statement = statement.where(MesWorkOrder.assignee_id == assignee_id)
    if date_from:
        statement = statement.where(
            MesWorkOrder.planned_end
            >= datetime.combine(date_from, time.min, tzinfo=timezone.utc)
        )
    if date_to:
        next_day = date_to + timedelta(days=1)
        statement = statement.where(
            MesWorkOrder.planned_end
            < datetime.combine(next_day, time.min, tzinfo=timezone.utc)
        )

    total = await session.scalar(
        select(func.count()).select_from(statement.subquery())
    )
    result = await session.execute(
        statement.order_by(
            MesWorkOrder.created_at.desc(), MesWorkOrder.id.desc()
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    orders = list(result.scalars().all())
    await attach_assignee_names(session, orders)
    return orders, total or 0


async def get_work_order(
    session: AsyncSession, user: User, order_id: int
) -> MesWorkOrder:
    order = await session.get(MesWorkOrder, order_id)
    if order is None:
        raise WorkOrderNotFoundError("工单不存在")
    data_scope = await effective_data_scope(session, user)
    if data_scope != "all" and user.id not in {
        order.created_by,
        order.assignee_id,
    }:
        raise WorkOrderNotFoundError("工单不存在")
    await attach_assignee_names(session, [order])
    return order


async def get_work_order_by_no(
    session: AsyncSession, user: User, work_order_no: str
) -> MesWorkOrder:
    result = await session.execute(
        select(MesWorkOrder).where(
            MesWorkOrder.work_order_no == work_order_no.strip()
        )
    )
    order = result.scalar_one_or_none()
    if order is None:
        raise WorkOrderNotFoundError(f"工单 {work_order_no} 不存在")
    data_scope = await effective_data_scope(session, user)
    if data_scope != "all" and user.id not in {
        order.created_by,
        order.assignee_id,
    }:
        raise WorkOrderNotFoundError(f"工单 {work_order_no} 不存在")
    await attach_assignee_names(session, [order])
    return order


async def _validate_assignee(
    session: AsyncSession, assignee_id: int | None
) -> None:
    if assignee_id is None:
        return
    if await session.get(User, assignee_id) is None:
        raise WorkOrderValidationError("指派的用户不存在")


async def _validate_equipment(
    session: AsyncSession, equipment_id: int | None
) -> None:
    if equipment_id is None:
        return
    if await session.get(MesEquipment, equipment_id) is None:
        raise WorkOrderValidationError("关联的设备不存在")


def _local_date_prefix() -> str:
    settings = get_settings()
    try:
        today = datetime.now(ZoneInfo(settings.token_timezone))
    except Exception:
        today = datetime.now()
    return f"WO-{today.strftime('%Y%m%d')}-"


async def _next_work_order_no(session: AsyncSession) -> str:
    prefix = _local_date_prefix()
    latest = await session.scalar(
        select(MesWorkOrder.work_order_no)
        .where(MesWorkOrder.work_order_no.like(f"{prefix}%"))
        .order_by(MesWorkOrder.work_order_no.desc())
        .limit(1)
    )
    sequence = 1
    if latest:
        try:
            sequence = int(latest.rsplit("-", 1)[1]) + 1
        except (IndexError, ValueError):
            sequence = 1
    return f"{prefix}{sequence:03d}"


def add_audit(
    session: AsyncSession,
    user_id: int,
    action: str,
    resource_id: int,
    detail: dict[str, Any] | None = None,
) -> None:
    session.add(
        AuditLog(
            user_id=user_id,
            action=action,
            resource="work_order",
            resource_id=resource_id,
            detail=detail,
        )
    )


def _snapshot(order: MesWorkOrder) -> dict[str, Any]:
    return {
        "work_order_no": order.work_order_no,
        "status": order.status,
        "priority": order.priority,
        "production_line": order.production_line,
        "assignee_id": order.assignee_id,
        "planned_start": order.planned_start.isoformat()
        if order.planned_start
        else None,
        "planned_end": order.planned_end.isoformat()
        if order.planned_end
        else None,
    }


async def create_work_order(
    session: AsyncSession,
    user: User,
    payload: WorkOrderCreate,
) -> MesWorkOrder:
    await _validate_assignee(session, payload.assignee_id)
    await _validate_equipment(session, payload.equipment_id)

    if payload.production_line and payload.planned_start:
        window_start = utc_now() - timedelta(minutes=5)
        duplicate = await session.scalar(
            select(MesWorkOrder.id).where(
                MesWorkOrder.product_code == payload.product_code,
                MesWorkOrder.production_line == payload.production_line,
                MesWorkOrder.planned_start == payload.planned_start,
                MesWorkOrder.created_at >= window_start,
            )
        )
        if duplicate is not None:
            raise WorkOrderConflictError(
                "5 分钟内已存在相同产品、产线、计划开始时间的工单"
            )

    user_id = user.id
    for _ in range(3):
        order = MesWorkOrder(
            work_order_no=await _next_work_order_no(session),
            product_code=payload.product_code,
            product_name=payload.product_name,
            quantity=Decimal(payload.quantity),
            unit=payload.unit,
            status="draft",
            priority=payload.priority,
            production_line=payload.production_line,
            planned_start=payload.planned_start,
            planned_end=payload.planned_end,
            assignee_id=payload.assignee_id,
            equipment_id=payload.equipment_id,
            created_by=user_id,
            remark=payload.remark or "",
        )
        session.add(order)
        try:
            await session.flush()
            break
        except IntegrityError:
            await session.rollback()
    else:
        raise WorkOrderConflictError("工单号生成冲突，请重试")

    add_audit(
        session,
        user_id,
        "work_order.create",
        order.id,
        {"after": _snapshot(order)},
    )
    await session.commit()
    await session.refresh(order)
    await attach_assignee_names(session, [order])
    return order


async def update_work_order(
    session: AsyncSession,
    user: User,
    order: MesWorkOrder,
    payload: WorkOrderUpdate,
) -> MesWorkOrder:
    data = payload.model_dump(exclude_unset=True)
    new_status = data.pop("status", None)
    confirm_short = bool(data.pop("confirm_short", False))
    now = utc_now()

    if order.status == "closed" and data:
        raise WorkOrderValidationError("已关闭的工单不能再修改")

    allowed = EDITABLE_FIELDS[order.status]
    invalid_fields = set(data) - allowed
    if invalid_fields:
        names = "、".join(sorted(invalid_fields))
        raise WorkOrderValidationError(
            f"{order.status} 状态不允许修改字段：{names}"
        )

    if "assignee_id" in data:
        await _validate_assignee(session, data["assignee_id"])
    if "equipment_id" in data:
        await _validate_equipment(session, data["equipment_id"])

    before = _snapshot(order)

    status_changed = new_status is not None and new_status != order.status
    if status_changed:
        if new_status not in WORK_ORDER_TRANSITIONS[order.status]:
            raise WorkOrderConflictError(
                f"不允许从 {order.status} 流转到 {new_status}"
            )
        if new_status in ("released", "in_progress") and order.equipment_id:
            eq = await session.get(MesEquipment, order.equipment_id)
            if eq and eq.status == "maintenance":
                raise WorkOrderConflictError(
                    f"关联设备 {eq.equipment_no}（{eq.name}）正在维护中，"
                    f"不允许{ '下达' if new_status == 'released' else '开工' }"
                )
        if new_status == "completed" and not confirm_short:
            target_quantity = data.get("quantity") or order.quantity
            logged = await session.scalar(
                select(func.sum(MesProductionLog.quantity)).where(
                    MesProductionLog.work_order_id == order.id
                )
            )
            logged = logged or Decimal("0")
            if logged < target_quantity:
                raise WorkOrderConflictError(
                    f"累计报工 {logged} / {target_quantity}，未达工单数量；"
                    f"请先报工，或显式确认差异后完工"
                )
        order.status = new_status
        if new_status == "in_progress" and order.actual_start is None:
            order.actual_start = now
        elif new_status == "completed":
            order.actual_end = now
        elif new_status == "closed":
            order.closed_at = now

        # 设备状态联动：开工 → 使用中；完工/关闭 → 空闲（维护中不动）
        if order.equipment_id:
            eq = await session.get(MesEquipment, order.equipment_id)
            if eq and eq.status != "maintenance":
                if new_status == "in_progress":
                    eq.status = "in_use"
                elif new_status in ("completed", "closed"):
                    eq.status = "idle"

    for field, value in data.items():
        setattr(order, field, value)

    if order.planned_start and order.planned_end:
        if order.planned_end < order.planned_start:
            raise WorkOrderValidationError("计划结束时间不能早于开始时间")

    order.updated_at = now
    if status_changed:
        add_audit(
            session,
            user.id,
            "work_order.status",
            order.id,
            {"before": before, "after": _snapshot(order)},
        )
    else:
        action = (
            "work_order.assign"
            if set(data) == {"assignee_id"}
            else "work_order.update"
        )
        add_audit(
            session,
            user.id,
            action,
            order.id,
            {"before": before, "after": _snapshot(order)},
        )

    await session.commit()
    await session.refresh(order)
    await attach_assignee_names(session, [order])
    return order


async def list_history(
    session: AsyncSession, order: MesWorkOrder, limit: int = 50
) -> list[AuditLog]:
    result = await session.execute(
        select(AuditLog)
        .where(
            AuditLog.resource == "work_order",
            AuditLog.resource_id == order.id,
        )
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def history_user_names(
    session: AsyncSession, logs: list[AuditLog]
) -> dict[int, str]:
    ids = {log.user_id for log in logs}
    if not ids:
        return {}
    result = await session.execute(
        select(User.id, User.nickname).where(User.id.in_(ids))
    )
    return dict(result.all())


def order_to_tool_dict(
    order: MesWorkOrder,
    assignee_name: str | None = None,
    equipment_no: str | None = None,
) -> dict[str, Any]:
    return {
        "work_order_no": order.work_order_no,
        "product_code": order.product_code,
        "product_name": order.product_name,
        "quantity": float(order.quantity),
        "unit": order.unit,
        "status": order.status,
        "priority": order.priority,
        "production_line": order.production_line,
        "equipment_no": equipment_no,
        "planned_start": order.planned_start.isoformat()
        if order.planned_start
        else None,
        "planned_end": order.planned_end.isoformat()
        if order.planned_end
        else None,
        "assignee": assignee_name,
        "remark": order.remark,
    }


# ── 设备台账 ──────────────────────────────────────────────────────────────────

def _next_equipment_no_prefix() -> str:
    return "EQ-"


async def _next_equipment_no(session: AsyncSession) -> str:
    prefix = _next_equipment_no_prefix()
    latest = await session.scalar(
        select(MesEquipment.equipment_no)
        .where(MesEquipment.equipment_no.like(f"{prefix}%"))
        .order_by(MesEquipment.equipment_no.desc())
        .limit(1)
    )
    sequence = 1
    if latest:
        try:
            sequence = int(latest.rsplit("-", 1)[1]) + 1
        except (IndexError, ValueError):
            sequence = 1
    return f"{prefix}{sequence:03d}"


async def list_equipments(
    session: AsyncSession,
    *,
    production_line: str | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[MesEquipment], int]:
    if status and status not in EQUIPMENT_STATUSES:
        raise EquipmentValidationError("不支持的状态筛选")
    statement = select(MesEquipment)
    if production_line and production_line.strip():
        statement = statement.where(
            MesEquipment.production_line.ilike(
                f"%{escape_like(production_line.strip())}%", escape="\\"
            )
        )
    if status:
        statement = statement.where(MesEquipment.status == status)
    total = await session.scalar(
        select(func.count()).select_from(statement.subquery())
    )
    result = await session.execute(
        statement.order_by(MesEquipment.equipment_no)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(result.scalars().all()), total or 0


async def get_equipment(session: AsyncSession, equipment_id: int) -> MesEquipment:
    eq = await session.get(MesEquipment, equipment_id)
    if eq is None:
        raise EquipmentNotFoundError("设备不存在")
    return eq


async def create_equipment(
    session: AsyncSession, user_id: int, payload: EquipmentCreate
) -> MesEquipment:
    for _ in range(3):
        eq = MesEquipment(
            equipment_no=await _next_equipment_no(session),
            name=payload.name,
            model=payload.model,
            production_line=payload.production_line,
            status=payload.status,
            remark=payload.remark,
            created_by=user_id,
        )
        session.add(eq)
        try:
            await session.flush()
            break
        except IntegrityError:
            await session.rollback()
    else:
        raise EquipmentConflictError("设备编号生成冲突，请重试")
    await session.commit()
    await session.refresh(eq)
    return eq


async def update_equipment(
    session: AsyncSession, eq: MesEquipment, payload: EquipmentUpdate,
    user_id: int | None = None,
) -> MesEquipment:
    data = payload.model_dump(exclude_unset=True)
    old_status = eq.status
    for field, value in data.items():
        setattr(eq, field, value)
    new_status = eq.status
    eq.updated_at = utc_now()

    # 维护记录联动：进入 maintenance → 建记录；离开 → 补全 end_time
    if old_status != new_status and new_status == "maintenance":
        session.add(
            MesEquipmentMaintenanceLog(
                equipment_id=eq.id,
                equipment_no=eq.equipment_no,
                start_time=utc_now(),
                reason=eq.remark or "",
                created_by=user_id or eq.created_by,
            )
        )
    elif old_status == "maintenance" and new_status != "maintenance":
        result = await session.execute(
            select(MesEquipmentMaintenanceLog)
            .where(
                MesEquipmentMaintenanceLog.equipment_id == eq.id,
                MesEquipmentMaintenanceLog.end_time.is_(None),
            )
            .order_by(MesEquipmentMaintenanceLog.id.desc())
            .limit(1)
        )
        open_log = result.scalar_one_or_none()
        if open_log:
            open_log.end_time = utc_now()

    await session.commit()
    await session.refresh(eq)
    return eq


async def list_maintenance_logs(
    session: AsyncSession, equipment_id: int
) -> list[MesEquipmentMaintenanceLog]:
    result = await session.execute(
        select(MesEquipmentMaintenanceLog)
        .where(MesEquipmentMaintenanceLog.equipment_id == equipment_id)
        .order_by(MesEquipmentMaintenanceLog.start_time.desc())
    )
    return list(result.scalars().all())


async def get_dashboard_stats(
    session: AsyncSession,
    *,
    user: User | None = None,
    data_scope: str = "all",
    include_workorder: bool = True,
    include_equipment: bool = True,
) -> dict[str, Any]:
    scope = (
        ownership_filter(user, data_scope)
        if user is not None and data_scope != "all"
        else None
    )
    wo_total = wo_in_progress = wo_completed = 0
    total_qty = 0
    weekly: list[dict[str, Any]] = []
    now = utc_now()
    if include_workorder:
        def scoped(statement):
            return statement.where(scope) if scope is not None else statement

        wo_total = await session.scalar(
            scoped(select(func.count()).select_from(MesWorkOrder))
        )
        wo_in_progress = await session.scalar(
            scoped(
                select(func.count())
                .select_from(MesWorkOrder)
                .where(MesWorkOrder.status == "in_progress")
            )
        )
        wo_completed = await session.scalar(
            scoped(
                select(func.count())
                .select_from(MesWorkOrder)
                .where(MesWorkOrder.status == "completed")
            )
        )
        total_qty = await session.scalar(
            scoped(
                select(
                    func.coalesce(func.sum(MesProductionLog.quantity), 0)
                ).join(
                    MesWorkOrder,
                    MesProductionLog.work_order_id == MesWorkOrder.id,
                )
            )
        )
        seven_days_ago = now - timedelta(days=7)
        rows = await session.execute(
            scoped(
                select(
                    func.date(MesProductionLog.created_at).label("day"),
                    func.coalesce(
                        func.sum(MesProductionLog.quantity), 0
                    ).label("qty"),
                )
                .join(
                    MesWorkOrder,
                    MesProductionLog.work_order_id == MesWorkOrder.id,
                )
                .where(MesProductionLog.created_at >= seven_days_ago)
                .group_by(func.date(MesProductionLog.created_at))
                .order_by(func.date(MesProductionLog.created_at))
            )
        )
        qty_by_day = {str(r.day): float(r.qty) for r in rows.all()}
        for i in range(6, -1, -1):
            day = (now - timedelta(days=i)).strftime("%Y-%m-%d")
            weekly.append({"date": day, "quantity": qty_by_day.get(day, 0)})
    else:
        for i in range(6, -1, -1):
            day = (now - timedelta(days=i)).strftime("%Y-%m-%d")
            weekly.append({"date": day, "quantity": 0})

    eq_total = eq_idle = eq_in_use = eq_maintenance = 0
    if include_equipment:
        eq_total = await session.scalar(
            select(func.count()).select_from(MesEquipment)
        )
        eq_idle = await session.scalar(
            select(func.count())
            .select_from(MesEquipment)
            .where(MesEquipment.status == "idle")
        )
        eq_in_use = await session.scalar(
            select(func.count())
            .select_from(MesEquipment)
            .where(MesEquipment.status == "in_use")
        )
        eq_maintenance = await session.scalar(
            select(func.count())
            .select_from(MesEquipment)
            .where(MesEquipment.status == "maintenance")
        )

    return {
        "work_order_total": wo_total or 0,
        "work_order_in_progress": wo_in_progress or 0,
        "work_order_completed": wo_completed or 0,
        "equipment_total": eq_total or 0,
        "equipment_idle": eq_idle or 0,
        "equipment_in_use": eq_in_use or 0,
        "equipment_maintenance": eq_maintenance or 0,
        "total_reported_quantity": float(total_qty or 0),
        "weekly_reported": weekly,
    }


async def delete_equipment(session: AsyncSession, equipment_id: int) -> None:
    eq = await session.get(MesEquipment, equipment_id)
    if eq is None:
        raise EquipmentNotFoundError("设备不存在")
    # 检查是否有工单引用
    ref_count = await session.scalar(
        select(func.count())
        .select_from(MesWorkOrder)
        .where(MesWorkOrder.equipment_id == equipment_id)
    )
    if ref_count and ref_count > 0:
        raise EquipmentConflictError(
            f"设备 {eq.equipment_no} 已被 {ref_count} 张工单引用，不能删除"
        )
    await session.delete(eq)
    await session.commit()


async def delete_work_order(
    session: AsyncSession, order: MesWorkOrder
) -> None:
    if order.status != "draft":
        raise WorkOrderConflictError("只有草稿状态的工单可以删除")
    await session.delete(order)
    await session.commit()


def equipment_to_tool_dict(eq: MesEquipment) -> dict[str, Any]:
    return {
        "equipment_no": eq.equipment_no,
        "name": eq.name,
        "model": eq.model,
        "production_line": eq.production_line,
        "status": eq.status,
        "remark": eq.remark,
    }


# ── 生产报工 ──────────────────────────────────────────────────────────────────

async def list_production_logs(
    session: AsyncSession, order: MesWorkOrder
) -> tuple[list[MesProductionLog], Decimal]:
    result = await session.execute(
        select(MesProductionLog)
        .where(MesProductionLog.work_order_id == order.id)
        .order_by(MesProductionLog.created_at.desc())
    )
    logs = list(result.scalars().all())
    total_qty = await session.scalar(
        select(func.sum(MesProductionLog.quantity)).where(
            MesProductionLog.work_order_id == order.id
        )
    )
    reporter_ids = {log.reporter_id for log in logs}
    if reporter_ids:
        r = await session.execute(
            select(User.id, User.nickname).where(User.id.in_(reporter_ids))
        )
        names = dict(r.all())
        for log in logs:
            log.reporter_name = names.get(log.reporter_id)
    return logs, total_qty or Decimal("0")


async def create_production_log(
    session: AsyncSession,
    user: User,
    order: MesWorkOrder,
    payload: ProductionLogCreate,
) -> MesProductionLog:
    if order.status != "in_progress":
        raise WorkOrderValidationError("只有生产中的工单才能报工")
    logged = await session.scalar(
        select(func.sum(MesProductionLog.quantity)).where(
            MesProductionLog.work_order_id == order.id
        )
    )
    logged = logged or Decimal("0")
    if logged + payload.quantity > order.quantity:
        raise WorkOrderValidationError(
            f"报工超出工单数量：已报 {logged}，本次 {payload.quantity}，"
            f"工单数量 {order.quantity}"
        )
    log = MesProductionLog(
        work_order_id=order.id,
        work_order_no=order.work_order_no,
        quantity=payload.quantity,
        reporter_id=user.id,
        remark=payload.remark,
    )
    session.add(log)
    add_audit(
        session,
        user.id,
        "work_order.production_log",
        order.id,
        {"quantity": float(payload.quantity), "remark": payload.remark},
    )
    await session.commit()
    await session.refresh(log)
    log.reporter_name = user.nickname
    return log
