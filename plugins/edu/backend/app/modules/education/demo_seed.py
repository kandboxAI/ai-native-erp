"""教务模块的演示数据：先教务基础，再学费、成绩、评课、满意度。"""

from . import (demo_seed_core, demo_seed_evaluation, demo_seed_fee, demo_seed_system,
               demo_seed_asset_permissions, demo_seed_archive_permissions, demo_seed_region)

DEMO_ORDER = 30


async def seed_demo(session, ctx) -> None:
    await demo_seed_system.seed_demo(session, ctx)
    await demo_seed_asset_permissions.setup_tenant(session, ctx)
    await demo_seed_archive_permissions.setup_tenant(session, ctx)
    await demo_seed_core.seed_demo(session, ctx)
    await session.flush()
    await demo_seed_fee.seed_demo(session, ctx)
    await session.flush()
    await demo_seed_region.seed_demo(session, ctx)
    await session.flush()
    await demo_seed_evaluation.seed_demo(session, ctx)


async def seed_exam_test_roster(session, ctx, *, academic_start_year, major_ids,
                                head_teacher_id=None, students_per_class=25):
    """显式开发测试数据：三年级各两班，不随正常开通或全量演示自动运行。"""
    from datetime import date
    from app.core.config import get_settings
    from app.modules.masterdata.service import create_person
    from .models import EduClass, EduClassMajor, EduStudent, EduRegistration, EduClassMember, EduClassHeadTeacher
    if get_settings().app_env != 'development':
        raise ValueError('考试测试名单仅允许在开发环境显式创建')
    if not major_ids or not 1 <= students_per_class <= 100:
        raise ValueError('需要现有专业，且每班人数须在1至100之间')
    seed = demo_seed_core._Seeder(session, ctx)
    counts = dict(classes=0, students=0, registrations=0, members=0, head_teachers=0)
    result = []
    for grade in (1, 2, 3):
        cohort = academic_start_year - grade + 1
        admission = date(cohort, 9, 1)
        for serial in (1, 2):
            no = f'EXAM-TEST-{cohort}-{serial:02d}'
            klass = await seed.first(EduClass, org_id=seed.org_id, class_no=no)
            if klass is None:
                klass = await seed.upsert(EduClass, dict(org_id=seed.org_id, class_no=no),
                    dict(class_name=f'{cohort}级考试测试{serial}班', cohort=cohort, grade_level=grade,
                         class_type_code='administrative', is_active=True))
                counts['classes'] += 1
            elif klass.cohort != cohort or '考试测试' not in klass.class_name:
                raise ValueError('测试班级编号被其他班级使用，未覆盖已有数据')
            major = major_ids[(serial - 1) % len(major_ids)]
            if await seed.first(EduClassMajor, org_id=seed.org_id, class_id=klass.id, major_id=major) is None:
                await seed.upsert(EduClassMajor, dict(org_id=seed.org_id, class_id=klass.id, major_id=major),
                                  dict(is_primary=True, study_mode_code='full_time'))
            if head_teacher_id and await seed.first(EduClassHeadTeacher, org_id=seed.org_id, class_id=klass.id) is None:
                await seed.upsert(EduClassHeadTeacher, dict(org_id=seed.org_id, class_id=klass.id,
                    teacher_id=head_teacher_id, valid_from=admission))
                counts['head_teachers'] += 1
            for index in range(1, students_per_class + 1):
                student_no = f'{no}-{index:03d}'
                student = await seed.first(EduStudent, org_id=seed.org_id, student_no=student_no)
                if student is None:
                    person = await create_person(session, full_name=f'考试测试{cohort % 100:02d}{serial:02d}{index:02d}',
                        mobile=None, actor_id=seed.actor, gender_code='male' if index % 2 else 'female')
                    student = await seed.upsert(EduStudent, dict(org_id=seed.org_id, student_no=student_no),
                        dict(party_id=person.party_id, admission_date=admission, status_code='enrolled', is_active=True))
                    counts['students'] += 1
                if await seed.first(EduRegistration, org_id=seed.org_id, student_id=student.id) is None:
                    await seed.upsert(EduRegistration, dict(org_id=seed.org_id, student_id=student.id, valid_from=admission),
                        dict(cohort=cohort, major_id=major, study_years=3, study_mode_code='full_time', status_code='enrolled'))
                    counts['registrations'] += 1
                if await seed.first(EduClassMember, org_id=seed.org_id, class_id=klass.id, student_id=student.id) is None:
                    await seed.upsert(EduClassMember, dict(org_id=seed.org_id, class_id=klass.id, student_id=student.id,
                                      valid_from=admission), dict(member_role_code='student'))
                    counts['members'] += 1
            result.append(dict(grade_level=grade, cohort=cohort, class_id=str(klass.id), name=klass.class_name, students=students_per_class))
    await session.flush()
    return dict(created=counts, classes=result)
