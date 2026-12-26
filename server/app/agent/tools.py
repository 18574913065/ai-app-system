import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import has_all_permissions, has_any_permission
from app.db.session import SessionLocal
from app.models.mes import ToolCall
from app.models.user import User
from app.schemas.mes import WorkOrderCreate, WorkOrderUpdate
from app.services import mes as mes_service

logger = logging.getLogger(__name__)

Handler = Callable[[AsyncSession, User, dict[str, Any]], Awaitable[dict]]


class QueryArgs(BaseModel):
    keyword: str | None = None
    status: str | None = None
    production_line: str | None = None
    assignee: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    limit: int = Field(default=10, ge=1, le=20)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict
    permissions: tuple[str, ...]
    write: bool
    handler: Handler


@dataclass
class ToolExecution:
    result: dict[str, Any]
    status: str
    error: str | None
    duration_ms: int


def _error_message(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        first = exc.errors()[0]
        location = ".".join(str(item) for item in first.get("loc", ()))
        return f"{location}: {first.get('msg', '参数不合法')}".strip(": ")
    return str(exc) or exc.__class__.__name__


async def _resolve_assignee(
    session: AsyncSession, value: str
) -> int | None:
    value = value.strip()
    if not value:
        return None
    valid_users = await session.execute(
        select(User.id).where(User.username == value).limit(1)
    )
    user_id = valid_users.scalar_one_or_none()
    if user_id is not None:
        return user_id
    by_nickname = await session.execute(
        select(User.id).where(User.nickname == value).limit(1)
    )
    return by_nickname.scalar_one_or_none()


async def _query_handler(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict:
    parsed = QueryArgs(**args)
    assignee_id = None
    if parsed.assignee:
        assignee_id = await _resolve_assignee(session, parsed.assignee)
        if assignee_id is None:
            return {"total": 0, "items": []}
    orders, total = await mes_service.list_work_orders(
        session,
        user,
        keyword=parsed.keyword,
        status=parsed.status,
        production_line=parsed.production_line,
        assignee_id=assignee_id,
        date_from=parsed.date_from,
        date_to=parsed.date_to,
        page=1,
        page_size=parsed.limit,
    )
    return {
        "total": total,
        "items": [
            mes_service.order_to_tool_dict(order, order.assignee_name, order.equipment_no)
            for order in orders
        ],
    }


async def _create_handler(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict:
    payload = WorkOrderCreate(**args)
    order = await mes_service.create_work_order(session, user, payload)
    return mes_service.order_to_tool_dict(order, order.assignee_name, order.equipment_no)


async def _update_handler(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict:
    data = dict(args)
    # 完工差异确认只能由前端人工操作传入，AI 工具不允许绕过报工校验
    data.pop("confirm_short", None)
    work_order_no = str(data.pop("work_order_no", "")).strip()
    if not work_order_no:
        raise mes_service.WorkOrderValidationError("缺少 work_order_no")
    if not data:
        raise mes_service.WorkOrderValidationError("没有需要修改的字段")
    order = await mes_service.get_work_order_by_no(
        session, user, work_order_no
    )
    payload = WorkOrderUpdate(**data)
    order = await mes_service.update_work_order(session, user, order, payload)
    return mes_service.order_to_tool_dict(order, order.assignee_name, order.equipment_no)


async def _close_handler(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict:
    data = dict(args)
    work_order_no = str(data.pop("work_order_no", "")).strip()
    if not work_order_no:
        raise mes_service.WorkOrderValidationError("缺少 work_order_no")
    order = await mes_service.get_work_order_by_no(
        session, user, work_order_no
    )
    if order.status not in {"in_progress", "completed"}:
        raise mes_service.WorkOrderConflictError(
            "只有生产中或已完工的工单可以关闭"
        )
    payload = WorkOrderUpdate(status="closed", **data)
    order = await mes_service.update_work_order(session, user, order, payload)
    return mes_service.order_to_tool_dict(order, order.assignee_name, order.equipment_no)


class EquipmentQueryArgs(BaseModel):
    production_line: str | None = None
    status: str | None = None
    limit: int = Field(default=10, ge=1, le=20)


class ProductionLogQueryArgs(BaseModel):
    work_order_no: str


async def _equipment_query_handler(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict:
    parsed = EquipmentQueryArgs(**args)
    equipments, total = await mes_service.list_equipments(
        session,
        production_line=parsed.production_line,
        status=parsed.status,
        page=1,
        page_size=parsed.limit,
    )
    return {
        "total": total,
        "items": [
            mes_service.equipment_to_tool_dict(eq) for eq in equipments
        ],
    }


async def _production_log_query_handler(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict:
    parsed = ProductionLogQueryArgs(**args)
    order = await mes_service.get_work_order_by_no(
        session, user, parsed.work_order_no
    )
    logs, total_qty = await mes_service.list_production_logs(session, order)
    return {
        "work_order_no": order.work_order_no,
        "product_name": order.product_name,
        "planned_quantity": float(order.quantity),
        "unit": order.unit,
        "total_completed": float(total_qty),
        "status": order.status,
        "log_count": len(logs),
        "logs": [
            {
                "quantity": float(log.quantity),
                "reporter": log.reporter_name,
                "remark": log.remark,
                "created_at": log.created_at.isoformat()
                if log.created_at
                else None,
            }
            for log in logs[:20]
        ],
    }


TOOL_REGISTRY: dict[str, ToolSpec] = {
    "mes_work_order_query": ToolSpec(
        name="mes_work_order_query",
        description=(
            "查询生产工单的实时数据。普通用户只能查到本人创建或被指派的工单。"
            "返回值包含工单号、产品、数量、状态、产线、负责人和计划时间。"
            "只要用户询问工单当前状态、进度或是否完工，就必须调用本工具重新查询，"
            "不要复用历史对话里的状态。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "keyword": {
                    "type": "string",
                    "description": "工单号、产品编码或产品名称关键词",
                },
                "status": {
                    "type": "string",
                    "enum": [
                        "draft",
                        "released",
                        "in_progress",
                        "completed",
                        "closed",
                    ],
                },
                "production_line": {"type": "string"},
                "assignee": {
                    "type": "string",
                    "description": "负责人用户名或昵称",
                },
                "date_from": {
                    "type": "string",
                    "description": "计划完成日期起，YYYY-MM-DD",
                },
                "date_to": {
                    "type": "string",
                    "description": "计划完成日期止，YYYY-MM-DD",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 20,
                },
            },
            "required": [],
        },
        permissions=("mes:workorder:view",),
        write=False,
        handler=_query_handler,
    ),
    "mes_work_order_create": ToolSpec(
        name="mes_work_order_create",
        description=(
            "创建生产工单，初始状态为草稿。只能由管理员调用。"
            "只有产品编码、产品名称、数量为必填；计划时间、产线、负责人、备注均可选，"
            "用户没有提供时直接留空建单，不要为了可选字段反复追问。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "product_code": {"type": "string"},
                "product_name": {"type": "string"},
                "quantity": {"type": "number", "exclusiveMinimum": 0},
                "unit": {"type": "string", "default": "件"},
                "priority": {
                    "type": "string",
                    "enum": ["low", "normal", "high", "urgent"],
                },
                "production_line": {"type": "string"},
                "planned_start": {
                    "type": "string",
                    "description": "计划开始时间，ISO 8601",
                },
                "planned_end": {
                    "type": "string",
                    "description": "计划结束时间，ISO 8601",
                },
                "assignee_id": {"type": "integer", "minimum": 1},
                "remark": {"type": "string"},
            },
            "required": ["product_code", "product_name", "quantity"],
        },
        permissions=("mes:workorder:create",),
        write=True,
        handler=_create_handler,
    ),
    "mes_work_order_update": ToolSpec(
        name="mes_work_order_update",
        description=(
            "修改生产工单或推进状态。必须提供精确的工单号；"
            "修改前应先查询确认工单存在。只能由管理员调用。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "work_order_no": {"type": "string"},
                "status": {
                    "type": "string",
                    "enum": [
                        "draft",
                        "released",
                        "in_progress",
                        "completed",
                        "closed",
                    ],
                },
                "priority": {
                    "type": "string",
                    "enum": ["low", "normal", "high", "urgent"],
                },
                "production_line": {"type": "string"},
                "planned_start": {"type": "string"},
                "planned_end": {"type": "string"},
                "assignee_id": {"type": "integer", "minimum": 1},
                "remark": {"type": "string"},
            },
            "required": ["work_order_no"],
        },
        permissions=("mes:workorder:edit", "mes:workorder:status"),
        write=True,
        handler=_update_handler,
    ),
    "mes_work_order_close": ToolSpec(
        name="mes_work_order_close",
        description=(
            "关闭生产工单，只允许关闭生产中或已完工的工单。"
            "必须提供精确的工单号，只能由管理员调用。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "work_order_no": {"type": "string"},
                "remark": {"type": "string"},
            },
            "required": ["work_order_no"],
        },
        permissions=("mes:workorder:status",),
        write=True,
        handler=_close_handler,
    ),
    "mes_equipment_query": ToolSpec(
        name="mes_equipment_query",
        description=(
            "查询设备台账信息，包括设备状态、型号、所属产线。"
            "当用户询问某台设备的情况、某产线有哪些设备、"
            "或设备是否空闲/在用/维护时，调用本工具。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "production_line": {
                    "type": "string",
                    "description": "按产线筛选",
                },
                "status": {
                    "type": "string",
                    "enum": ["idle", "in_use", "maintenance"],
                    "description": "按设备状态筛选",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 20,
                },
            },
            "required": [],
        },
        permissions=("mes:equipment:view",),
        write=False,
        handler=_equipment_query_handler,
    ),
    "mes_production_log_query": ToolSpec(
        name="mes_production_log_query",
        description=(
            "查询指定工单的生产报工记录和累计完工数量。"
            "当用户询问工单做了多少、进度如何、报工明细时调用本工具。"
            "必须提供精确的工单号。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "work_order_no": {
                    "type": "string",
                    "description": "工单号，如 WO-20261213-001",
                },
            },
            "required": ["work_order_no"],
        },
        permissions=("mes:report:view",),
        write=False,
        handler=_production_log_query_handler,
    ),
}


def available_tools(permissions: list[str] | tuple[str, ...]) -> list[ToolSpec]:
    return [
        spec
        for spec in TOOL_REGISTRY.values()
        if has_any_permission(permissions, spec.permissions)
    ]


def required_permissions(
    spec: ToolSpec, args: dict[str, Any]
) -> tuple[str, ...]:
    if spec.name == "mes_work_order_update":
        required: list[str] = []
        if "status" in args:
            required.append("mes:workorder:status")
        if any(key not in {"work_order_no", "status"} for key in args):
            required.append("mes:workorder:edit")
        return tuple(required or ["mes:workorder:edit"])
    return spec.permissions


def openai_tools(specs: list[ToolSpec]) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": spec.name,
                "description": spec.description,
                "parameters": spec.parameters,
            },
        }
        for spec in specs
    ]


async def execute_tool(
    run_id: str,
    tool_call_id: str,
    name: str,
    args: dict[str, Any],
    user_id: int,
    permissions: list[str],
) -> ToolExecution:
    started = time.monotonic()
    spec = TOOL_REGISTRY.get(name)
    status = "error"
    error: str | None = None

    if spec is None or not has_all_permissions(
        permissions, required_permissions(spec, args)
    ):
        result = {"error": "没有调用该工具的权限"}
        error = "tool_forbidden"
    else:
        async with SessionLocal() as session:
            user = await session.get(User, user_id)
            if user is None:
                result = {"error": "用户不存在"}
                error = "user_not_found"
            else:
                try:
                    result = await spec.handler(session, user, args)
                    status = "success"
                except (
                    mes_service.WorkOrderNotFoundError,
                    mes_service.WorkOrderConflictError,
                    mes_service.WorkOrderValidationError,
                    mes_service.EquipmentNotFoundError,
                    mes_service.EquipmentConflictError,
                    mes_service.EquipmentValidationError,
                    ValidationError,
                ) as exc:
                    await session.rollback()
                    error = _error_message(exc)
                    result = {"error": error}
                except Exception as exc:  # noqa: BLE001
                    await session.rollback()
                    error = f"工具执行失败：{exc.__class__.__name__}"
                    result = {"error": error}

    duration_ms = int((time.monotonic() - started) * 1000)
    try:
        async with SessionLocal() as session:
            session.add(
                ToolCall(
                    run_id=run_id,
                    tool_call_id=tool_call_id,
                    name=name,
                    args=args,
                    result=result,
                    status=status,
                    error=error,
                    duration_ms=duration_ms,
                )
            )
            await session.commit()
    except Exception:
        logger.exception("记录工具调用失败", extra={"run_id": run_id})
    return ToolExecution(
        result=result,
        status=status,
        error=error,
        duration_ms=duration_ms,
    )


async def record_tool_failure(
    run_id: str,
    tool_call_id: str,
    name: str,
    args_text: str,
) -> ToolExecution:
    error = "工具参数不是合法 JSON"
    result = {"error": error}
    try:
        async with SessionLocal() as session:
            session.add(
                ToolCall(
                    run_id=run_id,
                    tool_call_id=tool_call_id,
                    name=name,
                    args={"raw": args_text[:1000]},
                    result=result,
                    status="error",
                    error=error,
                    duration_ms=0,
                )
            )
            await session.commit()
    except Exception:
        logger.exception("记录工具调用失败", extra={"run_id": run_id})
    return ToolExecution(
        result=result, status="error", error=error, duration_ms=0
    )


def summarize_result(result: dict[str, Any], limit: int = 300) -> str:
    text = json.dumps(result, ensure_ascii=False, default=str)
    if len(text) <= limit:
        return text
    return f"{text[:limit]}…"
