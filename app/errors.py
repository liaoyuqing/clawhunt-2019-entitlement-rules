"""统一的业务错误：404 / 403 / 409 用 HTTPException + code；422 走 FastAPI 校验错误形状。"""
from __future__ import annotations

from fastapi import HTTPException


class ApiError(HTTPException):
    def __init__(self, status_code: int, code: str, message: str, **extra: object) -> None:
        detail: dict[str, object] = {"code": code, "message": message}
        detail.update(extra)
        super().__init__(status_code=status_code, detail=detail)


def forbidden(missing_permission: str, roles: tuple[str, ...]) -> ApiError:
    return ApiError(
        403,
        "forbidden",
        f"缺少权限 {missing_permission}",
        required_permission=missing_permission,
        roles=list(roles),
    )
