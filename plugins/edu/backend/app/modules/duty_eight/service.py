from datetime import datetime, time, timedelta
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now, to_local_datetime, format_display_datetime, LOCAL_TIMEZONE
from app.framework.db.session import get_session_context
from app.modules.education.dormitory_repository import weekend_friday_of
from . import repository as repo
from .schemas import SLOTS, BoardQuery


def slot_state(slot, day, now, completed, late=False):
    if completed:
        return ("late", "迟到完成") if late else ("done", "已完成")
    start = datetime.combine(day, time.fromisoformat(slot["start"]), tzinfo=LOCAL_TIMEZONE)
    end = datetime.combine(day, time.fromisoformat(slot["end"]), tzinfo=LOCAL_TIMEZONE) + timedelta(minutes=1)
    if now < start:
        return "upcoming", "未到点"
    return ("open", "待完成") if now < end else ("missed", "未完成")


def is_late(slot, day, at):
    return to_local_datetime(at) >= datetime.combine(day, time.fromisoformat(slot["end"]), tzinfo=LOCAL_TIMEZONE) + timedelta(minutes=1)


def boards(rows, day, now, evidence, full=False):
    punches, attendance, hygiene, residents, lines, photos = evidence
    punch_map = {(p.class_id, p.teacher_id, p.slot_key): p for p in punches}
    checked = {(aid, sid): at for aid, sid, at in lines}
    output = []
    for cls, teacher, name in rows:
        slots = []
        for definition in SLOTS:
            slot = dict(definition)
            key = slot["key"]
            done, need, late, at, evidence_text = 0, 1, False, None, "现场拍照到岗"
            if slot["mode"] == "punch":
                record = punch_map.get((cls.id, teacher.id, key))
                if record:
                    done, at = 1, record.punched_at
                    late = is_late(slot, day, at)
                    slot.update(record_id=str(record.id), remark=record.remark)
                    if full:
                        slot["photo"] = photos.get(record.id)
            elif key == "rollcall":
                matches = [r for r in attendance if r.class_id == cls.id]
                done = int(bool(matches))
                # Attendance records have their own occurrence time; taken_at is the audit time.
                times = []
                for r in matches:
                    text = r.flex_form.get("checked_at")
                    try:
                        event = datetime.fromisoformat(text.replace("Z", "+00:00")) if text else None
                        if event is not None:
                            event = to_local_datetime(event)
                    except (ValueError, AttributeError, TypeError):
                        event = None
                    times.append(event or (to_local_datetime(r.taken_at) if to_local_datetime(r.taken_at).date() == day
                        else datetime.combine(day, time(8), tzinfo=LOCAL_TIMEZONE)))
                at = min(times) if times else None
                late = bool(at and is_late(slot, day, at))
                evidence_text = f"已确认课堂考勤 {len(matches)} 次"
            elif key == "hygiene":
                matches = [r for r in hygiene if r.class_id == cls.id]
                done, need = len({r.slot_key for r in matches} & {"am", "noon", "eve"}), 3
                at = max((r.reported_at for r in matches), default=None)
                late = any(r.status == "迟到报备" for r in matches)
                evidence_text = f"公共区卫生早午晚 {done}/3"
            else:
                expected = {(aid, sid) for cid, aid, sid in residents if cid == cls.id}
                covered = expected & checked.keys()
                done, need = len(covered), len(expected)
                at = max((checked[p] for p in covered), default=None)
                if need:
                    evidence_text = f"真实查寝覆盖 {done}/{need} 人"
                elif weekend_friday_of(day):
                    evidence_text = "本班本周末无留宿学生，无需查寝"
                else:
                    evidence_text = "本班当天无在住学生，无需查寝"
                # Dorm checks currently only store check_date, not an evening event time. Do not invent lateness.
            state, label = slot_state(slot, day, now, done >= need, late)
            if key == "dorm" and not need:
                label = "无需查寝"
            slot.update(status=state, statusText=label, doneCount=done, needCount=need,
                evidence=evidence_text, punched_at=format_display_datetime(at) if at else "")
            slots.append(slot)
        output.append(dict(id=f"{cls.id}:{teacher.id}", date=str(day), class_id=str(cls.id),
            class_name=cls.class_name, teacher_id=str(teacher.id), teacher=name, total=8,
            done=sum(s["status"] in ("done", "late") for s in slots),
            late=sum(s["status"] == "late" for s in slots),
            missed=sum(s["status"] == "missed" for s in slots), slots=slots))
    return output


class DutyEightService:
    async def options(self, user):
        now = local_now()
        async with get_session_context() as session:
            rows, _ = await repo.list_assignments(session, user, now.date(), BoardQuery(page_size=100), teacher=True)
            if not rows:
                raise AppException("仅在任班主任可使用一天八到", 403)
            return dict(today=str(now.date()), server_time=now.isoformat(), slots=SLOTS,
                classes=[dict(value=str(c.id), label=c.class_name, teacher_id=str(t.id), teacher=name) for c,t,name in rows])

    async def list(self, user, params):
        now = local_now()
        day = params.date or now.date()
        async with get_session_context() as session:
            rows, total = await repo.list_assignments(session, user, day, params)
            data = await repo.evidence(session, [c.id for c,_,_ in rows], day,
                pairs=[(c.id,t.id) for c,t,_ in rows]) if rows else ([],[],[],[],[])
            return dict(items=boards(rows, day, now, data), total=total, page=params.page, page_size=params.page_size)

    async def detail(self, user, class_id, teacher_id=None, day=None, teacher=False):
        now = local_now()
        day = day or now.date()
        if teacher and day != now.date():
            raise AppException("小程序仅查询今天的八到记录", 422)
        async with get_session_context() as session:
            row = await repo.require_assignment(session, user, day, class_id, teacher_id, teacher=teacher)
            data = await repo.evidence(session, [row[0].id], day, full=True, pairs=[(row[0].id,row[1].id)])
            return boards([row], day, now, data, full=True)[0]

    async def save(self, user, body):
        now = local_now()
        slot = next(s for s in SLOTS if s["key"] == body.slot_key)
        if now < datetime.combine(now.date(), time.fromisoformat(slot["start"]), tzinfo=LOCAL_TIMEZONE):
            raise AppException(f"{slot['title']}尚未到开始时间（{slot['start']}）", 422)
        async with get_session_context() as session:
            row = await repo.require_assignment(session, user, now.date(), body.class_id, teacher=True, lock=True)
            record = await repo.save(session, user, body, row, now)
            await session.commit()
            return dict(id=str(record.id), date=str(record.date), slot_key=record.slot_key,
                punched_at=format_display_datetime(record.punched_at), late=is_late(slot, now.date(), now))


service = DutyEightService()
