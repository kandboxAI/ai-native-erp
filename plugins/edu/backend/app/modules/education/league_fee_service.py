"""年度团费通知：租户共用日期，按入团月份计算当年团费。"""
from datetime import date
from decimal import Decimal
import logging

from pydantic import BaseModel, Field, model_validator

from app.auth.scope_filters import has_global_access
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context
from app.modules.notification_center.service import notify
from app.modules.notification_center.repository import repository as notifications
from app.modules.system_setting.service import service as settings

from . import league_repository as repository

logger = logging.getLogger(__name__)
SETTING_KEY = "education_league_fee_notice"
SCENE_KEY = "education.league.fee_annual"
NOTICE_TITLE = "{year}年度团费缴纳通知"
NOTICE_CONTENT = "{name}，{year}年度团费共{amount}元（{months}个月，每月{monthly_fee}元，入团当月计费）。请到学生科缴纳。"


class LeagueFeeSetting(BaseModel):
    monthly_fee: Decimal = Field(default=Decimal("0.20"), gt=0, max_digits=18, decimal_places=2)
    month: int = Field(default=12, ge=1, le=12)
    day: int = Field(default=15, ge=1, le=31)

    @model_validator(mode="after")
    def valid_annual_date(self):
        try:
            date(2001, self.month, self.day)
        except ValueError as exc:
            raise ValueError("请选择每年都存在的通知日期") from exc
        return self


async def get_setting() -> LeagueFeeSetting:
    raw = await settings.get_raw(SETTING_KEY)
    return LeagueFeeSetting.model_validate_json(raw) if raw else LeagueFeeSetting()


async def save_setting(body: LeagueFeeSetting, user):
    if not has_global_access(user, "student_league:register"):
        raise AppException("需要全局团籍登记权限才能配置年度团费通知", 403)
    async with get_session_context() as session:
        await settings.save_json(session, key=SETTING_KEY, name="团费缴纳配置",
                                 value=body.model_dump(mode="json"), actor_id=user.user_id)
        await session.commit()


def annual_fee(joined_on: date | None, year: int, monthly_fee: Decimal = Decimal("0.20")) -> Decimal | None:
    if joined_on is None or joined_on.year > year:
        return None
    months = 13 - joined_on.month if joined_on.year == year else 12
    return (monthly_fee * months).quantize(Decimal("0.01"))


async def send_annual_fee_notices():
    today = local_now().date()
    rule = await get_setting()
    if today < date(today.year, rule.month, rule.day):
        return
    async with get_session_context() as session:
        if not await repository.lock_fee_notices(session):
            return
        scene = await notifications.scene_by_key(session, SCENE_KEY)
        if scene is None:
            from app.modules.notification_center.tenant_setup import setup_tenant
            await setup_tenant(session, None)
        elif not scene.is_active:
            return
        for student, name, student_user_id, class_id in await repository.fee_notice_students(session, today):
            amount = annual_fee(student.league_join_date, today.year, rule.monthly_fee)
            if amount is None or student.league_join_date > today:
                logger.warning("团费通知跳过：入团时间缺失或尚未到达，student_id=%s", student.id)
                continue
            recipients = set(await repository.fee_head_teacher_users(session, class_id, student.org_id, today))
            if student_user_id:
                recipients.add(student_user_id)
            months = 13 - student.league_join_date.month if student.league_join_date.year == today.year else 12
            content = NOTICE_CONTENT.format(name=name, year=today.year, amount=f"{amount:.2f}",
                                            months=months, monthly_fee=f"{rule.monthly_fee:.2f}")
            for user_id in sorted(recipients, key=str):
                event_key = f"league_fee:{today.year}:{student.id}:{user_id}"
                if await notifications.notification_by_event_key(session, event_key):
                    continue
                await notify(session, scene_key=SCENE_KEY, recipients=[user_id], recipient_limit=[user_id],
                             payload={"title": NOTICE_TITLE.format(year=today.year), "content": content},
                             org_id=student.org_id, source_module_code="education", event_key=event_key)
        await session.commit()
