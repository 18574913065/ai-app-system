from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refreshToken: str = Field(min_length=1, max_length=512)


class TokenData(BaseModel):
    accessToken: str
    refreshToken: str
    expires: str


class LoginData(TokenData):
    id: int
    avatar: str
    username: str
    nickname: str
    roles: list[str]
    permissions: list[str]
    dataScope: Literal["all", "own_or_assigned"] = "own_or_assigned"


class LoginResponse(BaseModel):
    success: bool = True
    data: LoginData


class RefreshResponse(BaseModel):
    success: bool = True
    data: TokenData


class AsyncRoutesResponse(BaseModel):
    success: bool = True
    data: list[dict] = Field(default_factory=list)


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    nickname: str
    avatar: str
    roles: list[str]
    permissions: list[str]
