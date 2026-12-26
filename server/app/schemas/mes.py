from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Priority = Literal["low", "normal", "high", "urgent"]
Status = Literal["draft", "released", "in_progress", "completed", "closed"]
EquipmentStatus = Literal["idle", "in_use", "maintenance"]


class WorkOrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    work_order_no: str
    product_code: str
    product_name: str
    quantity: Decimal
    unit: str
    status: str
    priority: str
    production_line: str | None
    planned_start: datetime | None
    planned_end: datetime | None
    actual_start: datetime | None
    actual_end: datetime | None
    closed_at: datetime | None
    assignee_id: int | None
    assignee_name: str | None = None
    equipment_id: int | None
    equipment_no: str | None = None
    completed_quantity: float | None = None
    created_by: int
    remark: str
    created_at: datetime
    updated_at: datetime


class WorkOrderListResponse(BaseModel):
    success: bool = True
    data: list[WorkOrderOut]
    total: int


class WorkOrderResponse(BaseModel):
    success: bool = True
    data: WorkOrderOut


class WorkOrderHistoryItem(BaseModel):
    id: int
    action: str
    user_id: int
    user_name: str
    detail: dict | None = None
    created_at: datetime


class WorkOrderHistoryResponse(BaseModel):
    success: bool = True
    data: list[WorkOrderHistoryItem]


class AssigneeOut(BaseModel):
    id: int
    username: str
    nickname: str


class AssigneeListResponse(BaseModel):
    success: bool = True
    data: list[AssigneeOut]


class WorkOrderCreate(BaseModel):
    product_code: str = Field(min_length=1, max_length=64)
    product_name: str = Field(min_length=1, max_length=128)
    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    unit: str = Field(default="件", min_length=1, max_length=16)
    priority: Priority = "normal"
    production_line: str | None = Field(default=None, max_length=64)
    planned_start: datetime | None = None
    planned_end: datetime | None = None
    assignee_id: int | None = Field(default=None, ge=1)
    equipment_id: int | None = Field(default=None, ge=1)
    remark: str = Field(default="", max_length=1000)

    @field_validator("product_code", "product_name", "unit")
    @classmethod
    def strip_required(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("不能为空")
        return cleaned

    @field_validator("production_line", "remark")
    @classmethod
    def strip_optional(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @model_validator(mode="after")
    def validate_dates(self):
        if (
            self.planned_start
            and self.planned_end
            and self.planned_end < self.planned_start
        ):
            raise ValueError("计划结束时间不能早于开始时间")
        return self


class WorkOrderUpdate(BaseModel):
    product_code: str | None = Field(default=None, min_length=1, max_length=64)
    product_name: str | None = Field(
        default=None, min_length=1, max_length=128
    )
    quantity: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=2
    )
    unit: str | None = Field(default=None, min_length=1, max_length=16)
    priority: Priority | None = None
    production_line: str | None = Field(default=None, max_length=64)
    planned_start: datetime | None = None
    planned_end: datetime | None = None
    assignee_id: int | None = Field(default=None, ge=1)
    equipment_id: int | None = Field(default=None, ge=1)
    remark: str | None = Field(default=None, max_length=1000)
    status: Status | None = None
    # 完工时累计报工未达工单数量，需显式置 True 才放行；
    # 后端强制校验，避免绕过前端确认（含 AI 工具调用）。
    confirm_short: bool = False

    @field_validator("product_code", "product_name", "unit")
    @classmethod
    def strip_required(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("不能为空")
        return cleaned

    @field_validator("production_line", "remark")
    @classmethod
    def strip_optional(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


# ── 设备台账 ──────────────────────────────────────────────────────────────────

class EquipmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    equipment_no: str
    name: str
    model: str
    production_line: str | None
    status: str
    remark: str
    created_by: int
    created_at: datetime
    updated_at: datetime


class EquipmentListResponse(BaseModel):
    success: bool = True
    data: list[EquipmentOut]
    total: int


class EquipmentResponse(BaseModel):
    success: bool = True
    data: EquipmentOut


class EquipmentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    model: str = Field(default="", max_length=128)
    production_line: str | None = Field(default=None, max_length=64)
    status: EquipmentStatus = "idle"
    remark: str = Field(default="", max_length=1000)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("不能为空")
        return cleaned

    @field_validator("model", "remark")
    @classmethod
    def strip_optional(cls, value: str) -> str:
        return value.strip()

    @field_validator("production_line")
    @classmethod
    def strip_line(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class EquipmentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    model: str | None = Field(default=None, max_length=128)
    production_line: str | None = Field(default=None, max_length=64)
    status: EquipmentStatus | None = None
    remark: str | None = Field(default=None, max_length=1000)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("不能为空")
        return cleaned

    @field_validator("model", "remark")
    @classmethod
    def strip_optional(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("production_line")
    @classmethod
    def strip_line(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


# ── 设备维护记录 ──────────────────────────────────────────────────────────────

class MaintenanceLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    equipment_id: int
    equipment_no: str
    start_time: datetime
    end_time: datetime | None
    reason: str
    created_by: int
    created_at: datetime


class MaintenanceLogListResponse(BaseModel):
    success: bool = True
    data: list[MaintenanceLogOut]


class DashboardResponse(BaseModel):
    success: bool = True
    data: "DashboardData"


class DashboardData(BaseModel):
    work_order_total: int = 0
    work_order_in_progress: int = 0
    work_order_completed: int = 0
    equipment_total: int = 0
    equipment_idle: int = 0
    equipment_in_use: int = 0
    equipment_maintenance: int = 0
    total_reported_quantity: float = 0
    weekly_reported: list[dict] = []


# ── 生产报工 ──────────────────────────────────────────────────────────────────

class ProductionLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    work_order_id: int
    work_order_no: str
    quantity: Decimal
    reporter_id: int
    reporter_name: str | None = None
    remark: str
    created_at: datetime


class ProductionLogListResponse(BaseModel):
    success: bool = True
    data: list[ProductionLogOut]
    total_quantity: Decimal


class ProductionLogResponse(BaseModel):
    success: bool = True
    data: ProductionLogOut


class ProductionLogCreate(BaseModel):
    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    remark: str = Field(default="", max_length=1000)

    @field_validator("remark")
    @classmethod
    def strip_remark(cls, value: str) -> str:
        return value.strip()
