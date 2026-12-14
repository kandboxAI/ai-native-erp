import logging
from datetime import datetime, time, timedelta
from uuid import UUID
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now, LOCAL_TIMEZONE, to_local_datetime, format_display_datetime
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from app.modules.file.service import service as file_service
from . import repository as repo

logger = logging.getLogger(__name__)


def dates(start, end):
    while start <= end:
        yield start
        start += timedelta(days=1)


def cutoff(batch, day):
    return datetime.combine(day, time.fromisoformat(batch.deadline), tzinfo=LOCAL_TIMEZONE)


def status(batch, day, record, now):
    if day > now.date(): return "future"
    if record and to_local_datetime(record.submitted_at) <= now:
        return "late" if to_local_datetime(record.submitted_at) > cutoff(batch, day) else "submitted"
    return "pending" if now <= cutoff(batch, day) else "missed"


def eligible(person, day, class_id=None):
    return any(m["start"] <= day <= m["end"] and (class_id is None or m["class_id"] == str(class_id)) for m in person["memberships"])


def tracking_row(batch, person, records, now, photo_counts):
    valid = {r.date: r for r in records if eligible(person, r.date, r.class_id) and to_local_datetime(r.submitted_at) <= now}
    latest = max((to_local_datetime(r.submitted_at) for r in valid.values()), default=None)
    day_rows = {}
    submitted = missed = due = streak = 0
    for day in dates(batch.start_date, batch.end_date):
        state = status(batch, day, valid.get(day), now) if eligible(person, day) else "future"
        record = valid.get(day)
        day_rows[str(day)] = {"status": state, "submitted_at": format_display_datetime(record.submitted_at) if record else "",
            "photo_count": photo_counts.get(record.id, 0) if record else 0, "version": record.version if record else None}
        submitted += state in ("submitted", "late")
        missed += state == "missed"
        due += state not in ("pending", "future")
    for day in reversed(list(dates(batch.start_date, min(now.date(), batch.end_date)))):
        if not eligible(person, day) or now <= cutoff(batch, day): continue
        if day in valid or (latest is not None and cutoff(batch, day) <= latest): break
        streak += 1
    result = {k: v for k, v in person.items() if k not in ("memberships", "party_id")}
    result.update(days=day_rows, submitted_count=submitted, missed_count=missed, due_count=due, streak=streak,
        last_submitted=format_display_datetime(latest) or "", alert=streak >= batch.alert_days,
        guardian_name="", relation="", mobile="")
    return result


def submission_item(row, photos):
    if row is None: return None
    return {"id": str(row.id), "student_id": str(row.student_id), "date": str(row.date), "photos": [p["url"] for p in photos],
        "photo_files": photos, "note": row.note, "source": row.source,
        "submitted_at": format_display_datetime(row.submitted_at), "version": row.version}


class HolidayHomeworkService:
    async def options(self, user, action):
        async with get_session_context() as session:
            return await repo.options(session, user, action)

    async def batches(self, user, teacher=False):
        async with get_session_context() as session:
            return await repo.list_batches(session, user, "teacher" if teacher else "list")

    async def save(self, user, body, batch_id=None):
        async with get_session_context() as session:
            row = await repo.require_batch(session, batch_id, user, "update", lock=True) if batch_id else None
            if (row and row.version != body.expected_version) or (not row and body.expected_version is not None):
                raise AppException("作业已更新，请刷新后重试", 409)
            attachment_ids = body.attachment_ids
            if attachment_ids is None:
                existing = await file_service.list_for_business(session, repo.ASSIGNMENT_TYPE, [row.id]) if row else []
                archive_file_ids = [file.id for file in existing]
            else:
                archive_file_ids = list(dict.fromkeys(attachment_ids))
            if not body.assignment and not archive_file_ids:
                raise AppException("请填写作业要求或上传附件", 422)
            row = await repo.save_batch(session, user, body, row)
            from .todo_service import sync_batch
            await sync_batch(session, row, actor_id=user.user_id, force=True)
            # 返回不依赖查询权限；写权限用户可以布置，但不能借此读取上传记录。
            result = {"id": str(row.id), "version": row.version}
            archive = await self.archive_assignment(session, row, user) if body.assignment else None
            if attachment_ids is not None:
                await file_service.replace(session, attachment_ids, user=user, org_id=row.org_id,
                    scene_code=repo.ASSIGNMENT_SCENE, business_type_code=repo.ASSIGNMENT_TYPE, business_id=row.id)
            batch_id, org_id = row.id, row.org_id
            await session.commit()
        if archive_file_ids:
            # 先提交作业与附件绑定，附件归档读取已提交的原件。
            attachments = await self.archive_assignment_files(
                user, batch_id, org_id, body.class_ids, archive_file_ids,
            )
            if archive is None:
                archive = attachments
            else:
                archive["archived"] += attachments["archived"]
                archive["message"] = "，".join(dict.fromkeys(filter(None, (archive["message"], attachments["message"]))))
        result["knowledge_archive"] = archive
        return result

    async def archive_assignment_files(self, user, batch_id, org_id, class_ids, file_ids):
        if "knowledge" not in user.enabled_plugin_keys or is_model_request():
            return {"archived": 0, "message": "当前无法归档到班级知识库"}
        from app.modules.knowledge.governance import archive_owner_attachments

        archived = drafts = failed = unavailable = 0
        for class_id in class_ids:
            try:
                sync = await archive_owner_attachments(user, owner_key="education.class",
                    owner_entity_id=class_id, org_id=org_id, source_scene=repo.ASSIGNMENT_SCENE,
                    source_type=repo.ASSIGNMENT_TYPE, source_id=batch_id, file_ids=file_ids,
                    deduplicate_files=True, publish_on_save=True)
            except Exception as error:
                logger.warning("假期作业附件归档失败 (%s): %s", batch_id, type(error).__name__)
                failed += len(file_ids)
                continue
            if sync is None:
                unavailable += 1
                continue
            archived += sync["archived"]
            drafts += sync["drafts"]
            failed += sync["failed"]
        messages = []
        if unavailable:
            messages.append(f"{unavailable} 个班级没有已启用的知识库")
        if failed:
            messages.append(f"{failed} 份附件未能归档")
        if drafts:
            messages.append(f"{drafts} 份附件暂未进入发布队列，请核对知识库配置或原版本状态")
        return {"archived": archived, "message": "，".join(messages)}

    async def archive_assignment(self, session, row, user):
        if "knowledge" not in user.enabled_plugin_keys or is_model_request():
            return {"archived": 0, "message": "当前无法归档到班级知识库"}
        from app.modules.knowledge.business_documents import append_owner_snapshot
        from .knowledge_bindings import OWNER_KEY

        title = f"{row.academic_year} {row.title}作业"
        content = f"# {title}\n\n作业日期：{row.start_date} 至 {row.end_date}\n\n每日截止：{row.deadline}\n\n## 作业要求\n\n{row.assignment}\n"
        targets = []
        unavailable = 0
        archive_error = ""
        for link in await repo.assignment_classes(session, row.id):
            try:
                async with session.begin_nested():
                    target = await append_owner_snapshot(session, user, base_owner_key="education.class",
                        base_entity_id=link.class_id, owner_key=OWNER_KEY, entity_id=link.id,
                        org_id=row.org_id, title=title, content=content, publish_on_save=True)
            except AppException as error:
                archive_error = f"班级知识库归档未完成（{error.message}）"
                continue
            if target:
                targets.append(target)
            else:
                unavailable += 1
        missing = f"{unavailable} 个班级没有已启用的知识库" if unavailable else ""
        return {"archived": len(targets), "message": "，".join(filter(None, (missing, archive_error))),
                "target": targets[0] if len(targets) == 1 else None}

    async def board(self, user, batch_id, class_id=None, mobile=False, teacher=False):
        async with get_session_context() as session:
            batch = await repo.require_batch(session, batch_id, user, "teacher" if teacher else "list", mobile=mobile)
            roster = await repo.roster(session, batch, user, "teacher" if teacher else "list", class_id=class_id, mobile=mobile)
            if mobile and not roster: raise AppException("无权查看该作业", 404)
            records = await repo.submissions(session, batch.id, [UUID(p["student_id"]) for p in roster])
            grouped = {}
            for record in records: grouped.setdefault(str(record.student_id), []).append(record)
            now = local_now()
            counts = await file_service.count_for_business(session, repo.BUSINESS_TYPE, [record.id for record in records])
            rows = [tracking_row(batch, p, grouped.get(p["student_id"], []), now, counts) for p in roster]
            rows.sort(key=lambda r: (-r["streak"], -r["missed_count"], r["student_no"], r["student_id"]))
            return {"items": rows, "server_time": now.isoformat()}

    async def detail(self, user, batch_id, student_id, day, mobile=False, teacher=False):
        async with get_session_context() as session:
            batch = await repo.require_batch(session, batch_id, user, "teacher" if teacher else "detail", mobile)
            roster = await repo.roster(session, batch, user, "teacher" if teacher else "detail", mobile=mobile)
            person = next((p for p in roster if p["student_id"] == str(student_id)), None)
            if person is None or not batch.start_date <= day <= batch.end_date or not eligible(person, day):
                raise AppException("学生不属于作业布置范围或日期不在其应交范围内", 404)
            record = await repo.submission(session, batch.id, student_id, day)
            if record and not eligible(person, day, record.class_id): record = None
            photos = (await file_service.items_for_business(session, repo.BUSINESS_TYPE, [record.id]))[record.id] if record else []
            return {"record": submission_item(record, photos), **await repo.guardian(session, person["party_id"], batch.org_id)}

    async def submit(self, user, batch_id, body, mobile=False):
        async with get_session_context() as session:
            # 同批次串行锁：检查版本、日期、班级编辑与重复上传均在一事务内完成。
            batch = await repo.require_batch(session, batch_id, user, "submit", mobile, lock=True)
            roster = await repo.roster(session, batch, user, "submit", mobile=mobile)
            person = next((p for p in roster if p["student_id"] == str(body.student_id)), None)
            now = local_now()
            if person is None: raise AppException("无权为该学生上传作业", 403)
            if not batch.start_date <= body.date <= batch.end_date or body.date > now.date() or not eligible(person, body.date):
                raise AppException("只能上传作业范围内已到日期且在班期间的作业", 422)
            membership = next(m for m in person["memberships"] if m["start"] <= body.date <= m["end"])
            person["class_id"] = UUID(membership["class_id"])
            source = "student" if mobile and person["party_id"] == user.party_id else "parent" if mobile else "homeroom"
            row = await repo.persist_submission(session, batch, person, body, user, source, now)
            from .todo_service import complete_submission
            await complete_submission(session, batch, body.student_id, body.date, user.user_id)
            result = submission_item(row, (await file_service.items_for_business(session, repo.BUSINESS_TYPE, [row.id]))[row.id])
            await session.commit()
            return result

    async def family_batches(self, user):
        async with get_session_context() as session:
            result = []
            # 不枚举其他学生记录；仅按本人/有效监护关系和班级匹配作业。
            rows = await repo.family_batches(session, user)
            attachments = await file_service.items_for_business(session, repo.ASSIGNMENT_TYPE, [row.id for row in rows])
            for row in rows:
                result.append({"id": str(row.id), "title": row.title, "start_date": str(row.start_date), "end_date": str(row.end_date),
                    "deadline": row.deadline, "assignment": row.assignment, "alert_days": row.alert_days, "attachments": attachments[row.id]})
            return result


service = HolidayHomeworkService()
