"""旧每日核验单到逐条考勤核验的受控转换；调用方拥有完整迁移事务。"""

from datetime import timedelta

import sqlalchemy as sa

from app.framework.db.ids import uuid7

_ISSUES = {"absent": "unexcused", "late": "late", "early_leave": "early_leave"}


def _table(connection, name):
    return sa.Table(name, sa.MetaData(), autoload_with=connection, resolve_fks=False)


def prepare_attendance_reviews_v1(connection) -> list[dict]:
    """只接受未删除、未关闭、唯一对应一条已确认异常考勤的旧单据。"""
    review = _table(connection, "edu_att_review")
    record = _table(connection, "edu_att_record")
    session = _table(connection, "edu_att_session")
    plan, seen = [], set()
    for old in connection.execute(sa.select(review).order_by(review.c.id)).mappings():
        if (old["deleted_at"] is not None or old["deleted_by"] is not None or old["status_code"] != "open"
                or old["closed_at"] is not None or old["closed_by"] is not None):
            raise ValueError("旧核验存在删除、关闭或关闭留痕；须单独审核保留方案，未自动转换")
        matches = list(connection.execute(sa.select(
            record.c.id, record.c.attendance_status_code, record.c.remark,
            record.c.created_at, record.c.updated_at, record.c.created_by, record.c.updated_by,
            session.c.flex_form.label("session_config"),
        ).select_from(record.join(session, session.c.id == record.c.session_id)).where(
            record.c.org_id == old["org_id"], session.c.org_id == old["org_id"],
            record.c.student_id == old["student_id"], session.c.class_id == old["class_id"],
            session.c.session_date == old["review_date"],
        )).mappings())
        if len(matches) != 1:
            raise ValueError("旧核验没有唯一对应的考勤记录；未任意选取或拆分历史单据")
        evidence = dict(matches[0])
        if evidence["id"] in seen:
            raise ValueError("多张旧核验指向同一条考勤；须先审核合并方案，未删除单据")
        if evidence["attendance_status_code"] not in _ISSUES:
            raise ValueError("旧核验对应考勤已非异常，须人工核对后再转换")
        if (evidence["session_config"] or {}).get("status", "confirmed") != "confirmed":
            raise ValueError("旧核验对应点名尚未确认，不能转换成有效核验任务")
        seen.add(evidence["id"])
        plan.append({"review": dict(old), "record": evidence})
    return plan


def backfill_attendance_reviews_v1(connection, plan: list[dict], *, migration_time) -> None:
    """保留旧 ID/状态/审计/处理说明；新截止时间为升级时起两小时，不发送通知。"""
    if migration_time.tzinfo is None or migration_time.utcoffset() is None:
        raise ValueError("迁移时间必须带时区")
    review = _table(connection, "edu_att_review")
    history = _table(connection, "edu_att_record_history")
    log = _table(connection, "edu_att_review_log")
    if connection.scalar(sa.select(sa.func.count()).select_from(review)) != len(plan):
        raise ValueError("核验记录数在审核后发生变化，已停止转换")
    if (connection.scalar(sa.select(sa.func.count()).select_from(history))
            or connection.scalar(sa.select(sa.func.count()).select_from(log))):
        raise ValueError("新历史/处理日志表已有记录；须核对迁移状态，未重复生成留痕")
    for item in plan:
        old, evidence = item["review"], item["record"]
        history_id = uuid7()
        connection.execute(history.insert().values(
            id=history_id, org_id=old["org_id"], record_id=evidence["id"], source_code="legacy",
            attendance_status_code=evidence["attendance_status_code"], remark=evidence["remark"],
            created_at=evidence["updated_at"] or evidence["created_at"],
            created_by=evidence["updated_by"] or evidence["created_by"],
        ))
        # 旧“已联系”不证明已经满足新流程的安全核实及成功联系条件。
        note = old["parent_contact_note"]
        result = connection.execute(review.update().where(
            review.c.id == old["id"], review.c.record_id.is_(None), review.c.status_code == "open",
        ).values(
            record_id=evidence["id"], issue_code=_ISSUES[evidence["attendance_status_code"]],
            attendance_status_snapshot=evidence["attendance_status_code"], source_history_id=history_id,
            assignee_user_id=None, due_at=migration_time + timedelta(hours=2), version_no=1,
            is_location_confirmed=False, is_parent_contact_completed=False,
            needs_parent_contact=bool(old["is_parent_contacted"] or str(note or "").strip()),
            contact_result=note, is_notification_pending=False,
        ))
        if result.rowcount != 1:
            raise ValueError("核验状态与预检不一致，已停止转换")
        connection.execute(log.insert().values(
            id=uuid7(), org_id=old["org_id"], review_id=old["id"], version_no=1,
            action_code="created", status_code=old["status_code"], assignee_user_id=None,
            note=("历史每日核验单接入逐条考勤核验，保留原单号、创建时间及处理说明；"
                  f"原核验日期：{old['review_date'].isoformat()}；"
                  f"原已联系家长标记：{'是' if old['is_parent_contacted'] else '否'}；"
                  "旧联系结果已保留，未据此认定新流程已完成核实。"),
            created_at=migration_time, created_by=None,
        ))
    missing = sa.or_(*(review.c[key].is_(None) for key in (
        "record_id", "issue_code", "attendance_status_snapshot", "due_at", "version_no",
    )))
    if connection.scalar(sa.select(sa.func.count()).select_from(review).where(missing)):
        raise ValueError("仍有核验单缺少必要回填，不能设置非空约束")
