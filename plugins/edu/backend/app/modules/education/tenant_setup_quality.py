"""教学质量评估（需求 16 / P2-1）的租户开通数据：9 条评估指标定义。

指标是**口径类主数据**（决定后续所有聚合结果），必须在开通时落库，
否则评估页面拉不到指标下拉、也无法按权重聚合。
可重复执行：已存在同 `metric_key` 的指标时只跳过，不覆盖租户调整过的名称与权重。
"""

from __future__ import annotations

from sqlmodel import select

from .evaluation_support import alive
from .models import EduQualityMetric
from .quality_service import DEFAULT_METRICS


async def setup_tenant(session, ctx) -> None:
    org_id = ctx.root_org_id
    existing = {
        row
        for row in (
            await session.exec(
                select(EduQualityMetric.metric_key).where(
                    EduQualityMetric.org_id == org_id, *alive(EduQualityMetric)
                )
            )
        ).all()
    }
    for item in DEFAULT_METRICS:
        if item["metric_key"] in existing:
            continue
        session.add(EduQualityMetric(org_id=org_id, is_active=True, **item))
    await session.flush()
