from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DataScope = Literal["all", "own_or_assigned"]


def normalize_permissions(values: list[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        item = value.strip()
        if item and item not in result:
            result.append(item)
    return result


class RoleCreate(BaseModel):
    code: str = Field(
        min_length=2, max_length=32, pattern=r"^[a-z][a-z0-9_-]{1,31}$"
    )
    name: str = Field(min_length=1, max_length=50)
    description: str = Field(default="", max_length=200)
    permissions: list[str] = Field(default_factory=list, max_length=50)
    data_scope: DataScope = "own_or_assigned"
    enabled: bool = True

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("角色名称不能为空")
        return name

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str) -> str:
        return value.strip()

    @field_validator("permissions")
    @classmethod
    def validate_permissions(cls, value: list[str]) -> list[str]:
        return normalize_permissions(value)


class RoleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    description: str | None = Field(default=None, max_length=200)
    permissions: list[str] | None = Field(default=None, max_length=50)
    data_scope: DataScope | None = None
    enabled: bool | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        name = value.strip()
        if not name:
            raise ValueError("角色名称不能为空")
        return name

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("permissions")
    @classmethod
    def validate_permissions(cls, value: list[str] | None) -> list[str] | None:
        return normalize_permissions(value) if value is not None else None


class RoleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: str
    permissions: list[str]
    data_scope: str
    enabled: bool
    user_count: int = 0
    created_at: datetime
    updated_at: datetime


class RoleListResponse(BaseModel):
    success: bool = True
    data: list[RoleOut]
    total: int


class PermissionNode(BaseModel):
    id: int
    type: Literal["directory", "menu", "button"]
    name: str
    code: str | None = None
    children: list["PermissionNode"] = Field(default_factory=list)


class PermissionTreeResponse(BaseModel):
    success: bool = True
    data: list[PermissionNode]


PermissionNode.model_rebuild()


class RoleResponse(BaseModel):
    success: bool = True
    data: RoleOut


class RoleDeleteResponse(BaseModel):
    success: bool = True
    data: dict


class UserCreate(BaseModel):
    username: str = Field(
        min_length=3, max_length=50, pattern=r"^[A-Za-z][A-Za-z0-9_]{2,49}$"
    )
    nickname: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=8, max_length=128)
    roles: list[str] = Field(min_length=1)
    is_active: bool = True

    @field_validator("nickname")
    @classmethod
    def validate_nickname(cls, value: str) -> str:
        nickname = value.strip()
        if not nickname:
            raise ValueError("昵称不能为空")
        return nickname

    @field_validator("roles")
    @classmethod
    def validate_roles(cls, value: list[str]) -> list[str]:
        return normalize_permissions(value)


class UserUpdate(BaseModel):
    nickname: str | None = Field(default=None, min_length=1, max_length=50)
    roles: list[str] | None = Field(default=None, min_length=1)
    is_active: bool | None = None

    @field_validator("nickname")
    @classmethod
    def validate_nickname(cls, value: str | None) -> str | None:
        if value is None:
            return None
        nickname = value.strip()
        if not nickname:
            raise ValueError("昵称不能为空")
        return nickname

    @field_validator("roles")
    @classmethod
    def validate_roles(cls, value: list[str] | None) -> list[str] | None:
        return normalize_permissions(value) if value is not None else None


class UserPasswordReset(BaseModel):
    password: str = Field(min_length=8, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    nickname: str
    roles: list[str]
    permissions: list[str]
    is_active: bool
    created_at: datetime


class UserListResponse(BaseModel):
    success: bool = True
    data: list[UserOut]
    total: int


class UserResponse(BaseModel):
    success: bool = True
    data: UserOut


class UserPasswordResetResponse(BaseModel):
    success: bool = True
    data: dict


class UserDeleteResponse(BaseModel):
    success: bool = True
    data: dict
