"""按考试所属学年配置各年级科目；已建成绩册只调整受影响年级。"""
from collections import Counter, defaultdict
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from . import exam_register_repository as repo
from .exam_register_models import (
    EduExamRegister, EduExamSubject, EduExamSelectedSubject, EduExamGradeSubject,
    EduExamClassSheet, EduExamClassSubject, EduExamCandidate, EduExamMarkItem,
    EduExamMark, EduExamMarkValue,
)
from .models import EduClass


def class_grade(year, klass):
    value = year.start_date.year - klass.cohort + 1
    if value not in (1, 2, 3):
        raise AppException(f'{klass.class_name}无法确定为一至三年级，请核对班级入学年份与考试所属学年', 422)
    return value


async def roster_grades(session, org, term_id, day):
    year = await repo.academic_year(session, org, term_id)
    if year is None:
        raise AppException('考试所属学年不存在，请核对学期设置', 422)
    roster = await repo.school_roster(session, org, day)
    summary = defaultdict(lambda: {'classes': set(), 'students': set()})
    for klass, student, _ in roster:
        grade = class_grade(year, klass)
        summary[grade]['classes'].add(klass.id)
        summary[grade]['students'].add(student.id)
    return year, roster, [dict(grade_level=g, class_count=len(r['classes']), student_count=len(r['students']))
                          for g, r in sorted(summary.items())]


async def grade_options(user, term_id, day):
    from . import exam_register_service as core
    org = await core.authorize(user, core.CONFIG)
    async with core.get_session_context() as session:
        term = await repo.term(session, org, term_id)
        if not term or not term.start_date <= day <= term.end_date:
            raise AppException('请选择学期内的考试日期', 422)
        _, _, grades = await roster_grades(session, org, term_id, day)
        return grades


async def arrangement_payload(session, exam):
    subjects = {s.id: s for s in await repo.rows(session, EduExamSelectedSubject, exam.org_id, exam_id=exam.id)}
    links = await repo.rows(session, EduExamGradeSubject, exam.org_id, exam_id=exam.id)
    sheets = await repo.rows(session, EduExamClassSheet, exam.org_id, exam_id=exam.id)
    if sheets:
        candidates = await repo.rows(session, EduExamCandidate, exam.org_id, sheet_id=[s.id for s in sheets])
        students = Counter(c.sheet_id for c in candidates)
        grades = [dict(grade_level=g, class_count=sum(s.grade_level_snapshot == g for s in sheets),
                       student_count=sum(students[s.id] for s in sheets if s.grade_level_snapshot == g))
                  for g in sorted({s.grade_level_snapshot for s in sheets if s.grade_level_snapshot})]
    else:
        _, _, grades = await roster_grades(session, exam.org_id, exam.term_id, exam.start_date)
    configured = defaultdict(list)
    for link in sorted(links, key=lambda r: (r.grade_level, r.sort_no)):
        configured[link.grade_level].append(str(subjects[link.selected_subject_id].subject_id))
    return dict(version_no=exam.version_no, is_readonly=exam.status_code == 'published', grades=grades,
                grade_subjects=[dict(grade_level=g, subject_ids=ids) for g, ids in sorted(configured.items())])


async def get_arrangement(user, exam_id):
    from . import exam_register_service as core
    org = await core.authorize(user, core.CONFIG)
    async with core.get_session_context() as session:
        exam = await core.exam_row(session, user, org, exam_id)
        return await arrangement_payload(session, exam)


async def apply_arrangement(session, user, exam, grade_subjects, confirm_removal=False):
    from . import exam_register_service as core
    if exam.status_code == 'published':
        raise AppException('已发布成绩不能修改考试科目，请先撤回发布', 409)
    org = exam.org_id
    sheets = await repo.rows(session, EduExamClassSheet, org, exam_id=exam.id)
    if sheets:
        required = {s.grade_level_snapshot for s in sheets}
    else:
        _, _, grades = await roster_grades(session, org, exam.term_id, exam.start_date)
        required = {g['grade_level'] for g in grades}
    requested = {r.grade_level: r.subject_ids for r in grade_subjects}
    if not required:
        raise AppException('考试日期没有在读班级，请先维护班级和在班学生名单', 422)
    if None in required or required - requested.keys():
        raise AppException('请为全部参考年级设置考试科目', 422)
    all_selected = await repo.rows(session, EduExamSelectedSubject, org, exam_id=exam.id)
    selected = {s.subject_id: s for s in all_selected}
    selected_by_id = {s.id: s for s in all_selected}
    links = await repo.including_deleted(session, EduExamGradeSubject, org, exam_id=exam.id)
    old = defaultdict(list)
    for link in sorted(links, key=lambda r: (r.grade_level, r.sort_no)):
        if link.deleted_at is None:
            old[link.grade_level].append(selected_by_id[link.selected_subject_id].subject_id)
    wanted = list(dict.fromkeys(sid for g in sorted(requested) for sid in requested[g]))
    catalog = {s.id: s for s in await repo.rows(session, EduExamSubject, org, id=wanted)}
    if len(catalog) != len(wanted) or any(not catalog[sid].is_active and sid not in old[g]
                                         for g, ids in requested.items() for sid in ids):
        raise AppException('请选择有效且已启用的考试科目', 422)
    changed = {g for g in set(old) | set(requested) if old[g] != requested.get(g, [])}
    affected = [s for s in sheets if s.grade_level_snapshot in changed]
    if any(s.status_code == 'pending_review' for s in affected):
        raise AppException('受影响年级已有班级提交成绩，请先退回这些班级后修改科目', 409)
    data = await core.bundle(session, exam, affected)
    candidates = data['candidates']
    all_cs = await repo.including_deleted(session, EduExamClassSubject, org, sheet_id=[s.id for s in sheets]) if sheets else []
    cs_map = {(c.sheet_id, c.selected_subject_id): c for c in all_cs}
    sheet_map = {s.id: s for s in sheets}
    removed_cs = {c.id for c in all_cs if c.deleted_at is None and c.sheet_id in {s.id for s in affected}
                  and selected_by_id[c.selected_subject_id].subject_id not in requested[sheet_map[c.sheet_id].grade_level_snapshot]}
    removed_marks = [m for m in data['marks'] if m.class_subject_id in removed_cs]
    removed_ids = {m.id for m in removed_marks}
    has_scores = any(m.score_value is not None or m.is_absent for m in removed_marks) or any(
        v.mark_id in removed_ids and v.score_value is not None for v in data['values'])
    if has_scores and not confirm_removal:
        return dict(requires_confirmation=True, message='移除的科目已有录分，确认后将清空这些科目的成绩，修改历史保留。其他科目不受影响。')

    for sid in wanted:
        if sid not in selected:
            row = EduExamSelectedSubject(org_id=org, exam_id=exam.id, subject_id=sid,
                  subject_name_snapshot=catalog[sid].subject_name, sort_no=len(selected),
                  created_by=user.user_id, updated_by=user.user_id)
            await repo.add(session, row)
            selected[sid] = row
    link_map = {(r.grade_level, r.selected_subject_id): r for r in links}
    active_pairs = {(g, selected[sid].id) for g, ids in requested.items() for sid in ids}
    for link in links:
        if (link.grade_level, link.selected_subject_id) not in active_pairs and link.deleted_at is None:
            link.deleted_at = utc_now(); link.deleted_by = user.user_id; core.touch(link, user); repo.stage(session,link)
    for g, ids in requested.items():
        for n, sid in enumerate(ids):
            link = link_map.get((g, selected[sid].id)) or EduExamGradeSubject(
                org_id=org, exam_id=exam.id, selected_subject_id=selected[sid].id, grade_level=g, created_by=user.user_id)
            link.sort_no = n; link.deleted_at = None; link.deleted_by = None; core.touch(link, user); repo.stage(session,link)
    history = []
    for mark in removed_marks:
        record = core.change_record(user, mark, data, dict(score_value=None, is_absent=False, items=[]), '调整年级考试科目，移除原应考科目')
        if record: history.append(record)
        mark.score_value = None; mark.is_absent = False; mark.score_level_code = None
        mark.deleted_at = utc_now(); mark.deleted_by = user.user_id; core.touch(mark, user); repo.stage(session,mark)
    for cs in all_cs:
        if cs.id in removed_cs:
            cs.deleted_at = utc_now(); cs.deleted_by = user.user_id; core.touch(cs, user); repo.stage(session,cs)
    if removed_ids: await repo.purge(session, EduExamMarkValue, org, mark_id=list(removed_ids))
    await repo.add_all(session, history)
    # 恢复同一科目时复用原实体标识及分项设置，分数保持清空，避免破坏预警等历史引用。
    all_marks = await repo.including_deleted(session, EduExamMark, org, candidate_id=[c.id for c in candidates]) if candidates else []
    marks = {(m.candidate_id, m.class_subject_id): m for m in all_marks}
    new_items, new_marks = [], []
    for sheet in affected:
        for sid in requested[sheet.grade_level_snapshot]:
            cs = cs_map.get((sheet.id, selected[sid].id))
            if cs is None:
                cs = EduExamClassSubject(org_id=org, sheet_id=sheet.id, selected_subject_id=selected[sid].id,
                                        created_by=user.user_id, updated_by=user.user_id)
                await repo.add(session, cs)
                new_items.append(EduExamMarkItem(org_id=org, class_subject_id=cs.id, item_name='总分',
                    full_score=100, weight_ratio=100, sort_no=0, created_by=user.user_id, updated_by=user.user_id))
            cs.deleted_at = None; cs.deleted_by = None; core.touch(cs, user); repo.stage(session,cs)
            for candidate in (c for c in candidates if c.sheet_id == sheet.id):
                mark = marks.get((candidate.id, cs.id))
                if mark is None:
                    mark = EduExamMark(org_id=org, candidate_id=candidate.id, class_subject_id=cs.id, created_by=user.user_id)
                mark.deleted_at = None; mark.deleted_by = None; core.touch(mark, user); new_marks.append(mark)
        sheet.version_no += 1; core.touch(sheet, user); repo.stage(session,sheet)
    await repo.add_all(session, new_items)
    await repo.add_all(session, new_marks)
    exam.version_no += 1; core.touch(exam, user); await repo.add(session, exam)
    return dict(requires_confirmation=False, version_no=exam.version_no)


async def save_arrangement(user, exam_id, body):
    from . import exam_register_service as core
    org = await core.authorize(user, core.CONFIG)
    async with core.get_session_context() as session:
        exam = await core.exam_row(session, user, org, exam_id, True)
        core.version(exam, body.version_no)
        result = await apply_arrangement(session, user, exam, body.grade_subjects, body.confirm_removal)
        if not result['requires_confirmation']: await session.commit()
        return result


def expected_marks(data):
    candidates = Counter(c.sheet_id for c in data['candidates'])
    subjects = Counter(c.sheet_id for c in data['class_subjects'])
    return sum(n * subjects[sheet_id] for sheet_id, n in candidates.items())


async def seed_legacy_arrangements(session, org, user):
    """仅给旧考试补年级快照和原科目关系；不改任何成绩或已设置的科目。"""
    for exam in await repo.rows(session, EduExamRegister, org):
        year = await repo.academic_year(session, org, exam.term_id)
        sheets = await repo.rows(session, EduExamClassSheet, org, exam_id=exam.id)
        for sheet in sheets:
            if sheet.grade_level_snapshot is None:
                klass = (await repo.including_deleted(session, EduClass, org, id=sheet.class_id))[0]
                sheet.grade_level_snapshot = class_grade(year, klass)
                repo.stage(session,sheet)
        if await repo.rows(session, EduExamGradeSubject, org, exam_id=exam.id):
            continue
        selected = await repo.rows(session, EduExamSelectedSubject, org, exam_id=exam.id)
        pairs = set()
        if sheets:
            grades = {s.id: s.grade_level_snapshot for s in sheets}
            for cs in await repo.rows(session, EduExamClassSubject, org, sheet_id=list(grades)):
                pairs.add((grades[cs.sheet_id], cs.selected_subject_id))
        else:
            _, _, summary = await roster_grades(session, org, exam.term_id, exam.start_date)
            pairs = {(g['grade_level'], s.id) for g in summary for s in selected}
        await repo.add_all(session, [EduExamGradeSubject(org_id=org, exam_id=exam.id,
            selected_subject_id=s.id, grade_level=g, sort_no=s.sort_no,
            created_by=user.user_id, updated_by=user.user_id) for g, sid in pairs for s in selected if s.id == sid])
    await session.flush()
