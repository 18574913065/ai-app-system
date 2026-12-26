from datetime import date

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from app.core.deps import (
    CurrentUser,
    DbSession,
    EquipmentCreator,
    EquipmentDeleter,
    EquipmentEditor,
    EquipmentViewer,
    ReportCreator,
    ReportViewer,
    WorkOrderCreator,
    WorkOrderDeleter,
    WorkOrderFormUser,
    WorkOrderViewer,
    ensure_permissions,
)
from app.services.system import effective_data_scope, effective_permissions
from app.models.user import User
from app.schemas.mes import (
    AssigneeListResponse,
    AssigneeOut,
    EquipmentCreate,
    EquipmentListResponse,
    EquipmentResponse,
    EquipmentUpdate,
    DashboardData,
    DashboardResponse,
    MaintenanceLogListResponse,
    MaintenanceLogOut,
    ProductionLogCreate,
    ProductionLogListResponse,
    ProductionLogResponse,
    WorkOrderCreate,
    WorkOrderHistoryItem,
    WorkOrderHistoryResponse,
    WorkOrderListResponse,
    WorkOrderResponse,
    WorkOrderUpdate,
)
from app.services import mes as mes_service

router = APIRouter(prefix="/api/ai/mes", tags=["MES 生产工单"])


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, (mes_service.WorkOrderNotFoundError, mes_service.EquipmentNotFoundError)):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, (mes_service.WorkOrderConflictError, mes_service.EquipmentConflictError)):
        return HTTPException(status_code=409, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


@router.get("/assignees", response_model=AssigneeListResponse)
async def list_assignees(_: WorkOrderFormUser, session: DbSession):
    result = await session.execute(select(User).order_by(User.id))
    return AssigneeListResponse(
        data=[
            AssigneeOut(
                id=user.id, username=user.username, nickname=user.nickname
            )
            for user in result.scalars().all()
        ]
    )


@router.get("/work-orders", response_model=WorkOrderListResponse)
async def list_work_orders(
    user: WorkOrderViewer,
    session: DbSession,
    keyword: str | None = Query(default=None, max_length=200),
    status: str | None = Query(default=None),
    production_line: str | None = Query(default=None, max_length=64),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
):
    try:
        orders, total = await mes_service.list_work_orders(
            session,
            user,
            keyword=keyword,
            status=status,
            production_line=production_line,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
        )
    except mes_service.WorkOrderValidationError as exc:
        raise _http_error(exc) from exc
    return WorkOrderListResponse(data=orders, total=total)


@router.get("/work-orders/{order_id}", response_model=WorkOrderResponse)
async def get_work_order(
    order_id: int, user: WorkOrderViewer, session: DbSession
):
    try:
        order = await mes_service.get_work_order(session, user, order_id)
    except mes_service.WorkOrderNotFoundError as exc:
        raise _http_error(exc) from exc
    return WorkOrderResponse(data=order)


@router.get(
    "/work-orders/{order_id}/history",
    response_model=WorkOrderHistoryResponse,
)
async def get_work_order_history(
    order_id: int, user: WorkOrderViewer, session: DbSession
):
    try:
        order = await mes_service.get_work_order(session, user, order_id)
    except mes_service.WorkOrderNotFoundError as exc:
        raise _http_error(exc) from exc
    logs = await mes_service.list_history(session, order)
    names = await mes_service.history_user_names(session, logs)
    return WorkOrderHistoryResponse(
        data=[
            WorkOrderHistoryItem(
                id=log.id,
                action=log.action,
                user_id=log.user_id,
                user_name=names.get(log.user_id, "未知用户"),
                detail=log.detail,
                created_at=log.created_at,
            )
            for log in logs
        ]
    )


@router.post(
    "/work-orders",
    response_model=WorkOrderResponse,
    status_code=201,
)
async def create_work_order(
    payload: WorkOrderCreate, user: WorkOrderCreator, session: DbSession
):
    try:
        order = await mes_service.create_work_order(session, user, payload)
    except (
        mes_service.WorkOrderConflictError,
        mes_service.WorkOrderValidationError,
    ) as exc:
        raise _http_error(exc) from exc
    return WorkOrderResponse(data=order)


@router.patch("/work-orders/{order_id}", response_model=WorkOrderResponse)
async def update_work_order(
    order_id: int,
    payload: WorkOrderUpdate,
    user: CurrentUser,
    session: DbSession,
):
    data = payload.model_dump(exclude_unset=True)
    required: list[str] = []
    if "status" in data:
        required.append("mes:workorder:status")
    if any(key != "status" for key in data):
        required.append("mes:workorder:edit")
    if not required:
        required.append("mes:workorder:edit")
    await ensure_permissions(user, session, *required)
    try:
        order = await mes_service.get_work_order(session, user, order_id)
        order = await mes_service.update_work_order(
            session, user, order, payload
        )
    except (
        mes_service.WorkOrderNotFoundError,
        mes_service.WorkOrderConflictError,
        mes_service.WorkOrderValidationError,
    ) as exc:
        raise _http_error(exc) from exc
    return WorkOrderResponse(data=order)


# ── 生产报工 ──────────────────────────────────────────────────────────────────

@router.get(
    "/work-orders/{order_id}/logs",
    response_model=ProductionLogListResponse,
)
async def list_production_logs(
    order_id: int, user: ReportViewer, session: DbSession
):
    try:
        order = await mes_service.get_work_order(session, user, order_id)
    except mes_service.WorkOrderNotFoundError as exc:
        raise _http_error(exc) from exc
    logs, total_qty = await mes_service.list_production_logs(session, order)
    return ProductionLogListResponse(data=logs, total_quantity=total_qty)


@router.post(
    "/work-orders/{order_id}/logs",
    response_model=ProductionLogResponse,
    status_code=201,
)
async def create_production_log(
    order_id: int,
    payload: ProductionLogCreate,
    user: ReportCreator,
    session: DbSession,
):
    try:
        order = await mes_service.get_work_order(session, user, order_id)
    except mes_service.WorkOrderNotFoundError as exc:
        raise _http_error(exc) from exc
    data_scope = await effective_data_scope(session, user)
    if data_scope != "all" and user.id != order.assignee_id:
        raise HTTPException(status_code=403, detail="只有负责人或管理员可以报工")
    try:
        log = await mes_service.create_production_log(session, user, order, payload)
    except mes_service.WorkOrderValidationError as exc:
        raise _http_error(exc) from exc
    return ProductionLogResponse(data=log)


# ── 设备台账 ──────────────────────────────────────────────────────────────────

@router.get("/equipments", response_model=EquipmentListResponse)
async def list_equipments(
    _: EquipmentViewer,
    session: DbSession,
    production_line: str | None = Query(default=None, max_length=64),
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    try:
        equipments, total = await mes_service.list_equipments(
            session,
            production_line=production_line,
            status=status,
            page=page,
            page_size=page_size,
        )
    except mes_service.EquipmentValidationError as exc:
        raise _http_error(exc) from exc
    return EquipmentListResponse(data=equipments, total=total)


@router.post("/equipments", response_model=EquipmentResponse, status_code=201)
async def create_equipment(
    payload: EquipmentCreate, user: EquipmentCreator, session: DbSession
):
    try:
        eq = await mes_service.create_equipment(session, user.id, payload)
    except mes_service.EquipmentConflictError as exc:
        raise _http_error(exc) from exc
    return EquipmentResponse(data=eq)


@router.patch("/equipments/{equipment_id}", response_model=EquipmentResponse)
async def update_equipment(
    equipment_id: int,
    payload: EquipmentUpdate,
    user: EquipmentEditor,
    session: DbSession,
):
    try:
        eq = await mes_service.get_equipment(session, equipment_id)
        eq = await mes_service.update_equipment(session, eq, payload, user_id=user.id)
    except (
        mes_service.EquipmentNotFoundError,
        mes_service.EquipmentValidationError,
    ) as exc:
        raise _http_error(exc) from exc
    return EquipmentResponse(data=eq)


@router.get(
    "/equipments/{equipment_id}/maintenance-logs",
    response_model=MaintenanceLogListResponse,
)
async def list_maintenance_logs(
    equipment_id: int, _: EquipmentViewer, session: DbSession
):
    try:
        eq = await mes_service.get_equipment(session, equipment_id)
    except mes_service.EquipmentNotFoundError as exc:
        raise _http_error(exc) from exc
    logs = await mes_service.list_maintenance_logs(session, eq.id)
    return MaintenanceLogListResponse(
        data=[
            MaintenanceLogOut.model_validate(log) for log in logs
        ]
    )


@router.delete("/equipments/{equipment_id}", status_code=204)
async def delete_equipment(
    equipment_id: int, _: EquipmentDeleter, session: DbSession
):
    try:
        await mes_service.delete_equipment(session, equipment_id)
    except (
        mes_service.EquipmentNotFoundError,
        mes_service.EquipmentConflictError,
    ) as exc:
        raise _http_error(exc) from exc


@router.delete("/work-orders/{order_id}", status_code=204)
async def delete_work_order(
    order_id: int, _: WorkOrderDeleter, session: DbSession
):
    try:
        order = await mes_service.get_work_order(session, _, order_id)
        await mes_service.delete_work_order(session, order)
    except (
        mes_service.WorkOrderNotFoundError,
        mes_service.WorkOrderConflictError,
    ) as exc:
        raise _http_error(exc) from exc


@router.get("/dashboard", response_model=DashboardResponse)
async def get_dashboard(user: CurrentUser, session: DbSession):
    permissions = set(await effective_permissions(session, user))
    data_scope = await effective_data_scope(session, user)
    can_workorder = "*:*:*" in permissions or "mes:workorder:view" in permissions
    can_equipment = "*:*:*" in permissions or "mes:equipment:view" in permissions
    data = await mes_service.get_dashboard_stats(
        session,
        user=user,
        data_scope=data_scope,
        include_workorder=can_workorder,
        include_equipment=can_equipment,
    )
    return DashboardResponse(data=DashboardData(**data))
