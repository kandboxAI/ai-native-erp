"""经营页身份上下文：HTTP 依赖与本人数据过滤共用同一结构。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException


@dataclass(frozen=True)
class MiniViewerProfile:
    mode: str
    employee_id: UUID | None
    employee_name: str
    org_id: UUID | None
    org_name: str
    user: AuthenticatedUser | None = None

    def __getitem__(self, key: str) -> Any:
        return getattr(self, key)


def coerce_mini_viewer(viewer: MiniViewerProfile | dict | Any) -> MiniViewerProfile:
    """本人接口统一入口；兼容测试里的 SimpleNamespace 与历史 dict。"""
    if isinstance(viewer, MiniViewerProfile):
        return viewer
    if isinstance(viewer, dict):
        return MiniViewerProfile(
            mode=viewer.get("mode") or "self",
            employee_id=viewer.get("employee_id"),
            employee_name=viewer.get("employee_name") or "",
            org_id=viewer.get("org_id"),
            org_name=viewer.get("org_name") or "",
            user=viewer.get("user"),
        )
    return MiniViewerProfile(
        mode=getattr(viewer, "mode", "self"),
        employee_id=getattr(viewer, "employee_id", None),
        employee_name=getattr(viewer, "employee_name", "") or "",
        org_id=getattr(viewer, "org_id", None),
        org_name=getattr(viewer, "org_name", "") or "",
        user=getattr(viewer, "user", None),
    )


def require_self_actor(viewer: MiniViewerProfile) -> AuthenticatedUser:
    if viewer.user is None:
        raise AppException(message="无效的身份上下文", status_code=500)
    return viewer.user