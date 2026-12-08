"""教师画像（需求 2 / P2-2）的租户开通数据：5 个能力维度 + 9 条取数指标。

维度与指标是**口径类主数据**（决定后续所有画像结果）：没落库时画像页面拉不到雷达图轴、
也无法按权重合成。指标 9 条分属 5 个维度，且维度内权重各自合计 100。
可重复执行：已有同 `dimension_key` / `metric_key` 时只跳过，不覆盖租户调整过的名称与权重。
"""

from __future__ import annotations

from sqlmodel import select

from app.modules.role_permission.service import service as role_permissions
from app.modules.role_menu.service import service as role_menus

from .evaluation_support import alive
from .models import EduPortraitDimension, EduPortraitMetric
from .portrait_service import DEFAULT_DIMENSIONS, DEFAULT_METRICS
from .teaching_assessment_service import ASSESS_PERMISSION

ASSESSMENT_DEFAULTS = {ASSESS_PERMISSION: {"admin", "academic_office"}}


async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    org_id = ctx.root_org_id
    dimension_keys = {
        row
        for row in (
            await session.exec(
                select(EduPortraitDimension.dimension_key).where(
                    EduPortraitDimension.org_id == org_id, *alive(EduPortraitDimension)
                )
            )
        ).all()
    }
    for item in DEFAULT_DIMENSIONS:
        if item["dimension_key"] in dimension_keys:
            continue
        session.add(EduPortraitDimension(org_id=org_id, is_active=True, visible_to_teacher=True, **item))
    await session.flush()
    dimension_ids = {
        key: value
        for key, value in (
            await session.exec(
                select(EduPortraitDimension.dimension_key, EduPortraitDimension.id).where(
                    EduPortraitDimension.org_id == org_id, *alive(EduPortraitDimension)
                )
            )
        ).all()
    }
    metric_keys = {
        (str(row[0]), str(row[1]))
        for row in (
            await session.exec(
                select(EduPortraitMetric.dimension_id, EduPortraitMetric.metric_key).where(
                    EduPortraitMetric.org_id == org_id, *alive(EduPortraitMetric)
                )
            )
        ).all()
    }
    for item in DEFAULT_METRICS:
        payload = dict(item)
        dimension_key = payload.pop("dimension_key")
        dimension_id = dimension_ids.get(dimension_key)
        if dimension_id is None:
            continue
        if (str(dimension_id), payload["metric_key"]) in metric_keys:
            continue
        session.add(
            EduPortraitMetric(
                org_id=org_id,
                dimension_id=dimension_id,
                is_active=True,
                visible_to_teacher=True,
                **payload,
            )
        )
    await session.flush()


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    await role_permissions.ensure_default_grants(
        session, ASSESSMENT_DEFAULTS, actor_id=getattr(ctx, "admin_user_id", None),
    )
    await role_menus.grant_for_permission(session, "EduTeachingAssessments", ASSESS_PERMISSION,
                                         actor_id=getattr(ctx, "admin_user_id", None))
