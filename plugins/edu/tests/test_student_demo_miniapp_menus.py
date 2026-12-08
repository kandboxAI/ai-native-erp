"""角色小程序显式清单及重复播种回归，不连接业务数据库。"""
import asyncio
import pytest
from types import SimpleNamespace
from uuid import uuid4

from app.framework.catalog import collect_catalog
from app.modules.education import demo_seed_system as seed
from app.modules.menu.models import SysMenu
from app.modules.miniapp_menu.models import SysMiniappMenu
from app.modules.permission.models import SysPermission
from app.modules.role.models import SysRole
from app.modules.role_menu.models import SysRoleMenu
from app.modules.role_miniapp_menu.models import SysRoleMiniappMenu
from app.modules.role_permission.models import SysRolePermission


EXPECTED = {
    'home', 'todo', 'messages', 'profile', 'edu_grades', 'edu_satisfaction',
    'edu_phone_submit', 'edu_holiday_checkin', 'edu_anonymous', 'edu_student_league',
    'edu_student_works', 'edu_taste', 'edu_homework', 'edu_leave', 'edu_student_portrait',
    'edu_insurance_record', 'edu_timetable',
}


@pytest.mark.parametrize("role_no, expected", [
    ("student", EXPECTED),
    ("digital_resume_demo_student", {"home", "todo", "messages", "profile", "edu_student_digital_resume"}),
    ("parent", {"home", "todo", "messages", "profile", "edu_student_works", "edu_parent_feed", "edu_leave", "edu_student_portrait", "edu_insurance_record", "edu_timetable"}),
    ("admissions_teacher", {"home", "todo", "messages", "profile", "admission_application", "admission_work_log"}),
    ("admissions_office", {"home", "todo", "messages", "profile", "admission_application", "admission_campaign", "admission_work_log"}),
])
def test_student_seed_reconciles_menus_without_changing_other_roles_or_custom_entries(monkeypatch, role_no, expected):
    specs = [next(s for s in seed.ROLE_SPECS if s.role_no == key) for key in (role_no, 'teacher')]
    monkeypatch.setattr(seed, 'ROLE_SPECS', [specs[0]])
    catalog = collect_catalog()
    definitions = {(m.portal_code, m.menu_key): m.permission_key for m in catalog.miniapp_menus}
    menus = [SimpleNamespace(id=uuid4(), portal_code=m.portal_code, menu_key=m.menu_key) for m in catalog.miniapp_menus]
    menus += [SimpleNamespace(id=uuid4(), portal_code='standard', menu_key='custom_entry'),
              SimpleNamespace(id=uuid4(), portal_code='other', menu_key='home')]
    permissions = [SimpleNamespace(id=uuid4(), permission_key=p.key, module_code=p.module_code) for p in catalog.permissions]
    roles = [SimpleNamespace(id=uuid4(), role_no=s.role_no) for s in specs]
    all_ids = {m.id for m in menus}
    bindings = {r.id: set(all_ids) for r in roles}
    removals = []

    class Session:
        async def exec(self, statement):
            entity = statement.column_descriptions[0]['entity']
            fixed = {SysPermission: permissions, SysMenu: [], SysMiniappMenu: menus, SysRole: roles,
                     SysRolePermission: [p.id for p in permissions], SysRoleMenu: []}
            if entity is SysRoleMiniappMenu:
                role_id = next(v for v in statement.compile().params.values() if v in bindings)
                rows = list(bindings[role_id])
            else:
                rows = fixed[entity]
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows))

        async def execute(self, statement):
            assert statement.table.name == 'sys_role_miniapp_menu'
            values = list(statement.compile().params.values())
            role_id = next(v for v in values if not isinstance(v, list) and v in bindings)
            ids = set(next(v for v in values if isinstance(v, list)))
            removals.append((role_id, ids))
            bindings[role_id] -= ids

        def add_all(self, rows):
            for row in rows:
                assert isinstance(row, SysRoleMiniappMenu)
                bindings[row.role_id].add(row.miniapp_menu_id)

        async def flush(self):
            pass

    granted_keys = {p.permission_key for p in permissions if any(g.match(p) for g in specs[0].grants)}
    selected = seed._miniapp_menu_ids(specs[0], menus, granted_keys, definitions)
    assert {m.menu_key for m in menus if m.id in selected} == expected
    assert len(selected) == len(expected)
    if role_no in {'student', 'parent'}:
        assert 'courseware:mobile' in granted_keys  # 接口授权不等于菜单勾选
    managed = {m.id for m in menus if m.portal_code == 'standard' and (m.portal_code, m.menu_key) in definitions}
    preserved = all_ids - managed
    session = Session()
    asyncio.run(seed._ensure_roles(session, uuid4()))
    assert bindings[roles[0].id] == selected | preserved
    assert bindings[roles[1].id] == all_ids
    assert removals == [(roles[0].id, managed - selected)]
    asyncio.run(seed._ensure_roles(session, uuid4()))
    assert bindings[roles[0].id] == selected | preserved
    assert len(removals) == 1


def test_menu_allowlist_does_not_bypass_required_interface_permission():
    spec = next(s for s in seed.ROLE_SPECS if s.role_no == 'student')
    menus = [SimpleNamespace(id=uuid4(), portal_code='standard', menu_key='edu_phone_submit')]
    assert seed._miniapp_menu_ids(spec, menus, set(), {('standard', 'edu_phone_submit'): 'phone:submit'}) == set()


def test_all_demo_roles_have_explicit_valid_miniapp_lists():
    catalog = collect_catalog()
    definitions = {(m.portal_code, m.menu_key): m.permission_key for m in catalog.miniapp_menus}
    menus = [SimpleNamespace(id=uuid4(), portal_code=m.portal_code, menu_key=m.menu_key) for m in catalog.miniapp_menus]
    for spec in seed.ROLE_SPECS:
        assert spec.miniapp_menu_keys is not None, spec.role_no
        assert spec.miniapp_menu_keys <= {m.menu_key for m in menus if m.portal_code == 'standard'}, spec.role_no
        permissions = {p.key for p in catalog.permissions if any(g.match(SimpleNamespace(permission_key=p.key, module_code=p.module_code)) for g in spec.grants)}
        selected = seed._miniapp_menu_ids(spec, menus, permissions, definitions)
        assert {m.menu_key for m in menus if m.id in selected} == spec.miniapp_menu_keys, spec.role_no


def test_every_role_has_todo_and_only_school_staff_receive_handling_permission():
    roles = {s.role_no: s for s in seed.ROLE_SPECS}
    def has(spec, key):
        return any(g.match(SimpleNamespace(permission_key=key, module_code='workflow')) for g in spec.grants)
    for spec in roles.values():
        if spec.role_no == 'digital_resume_demo_student':
            assert not any(has(spec, f'workflow_task:{action}') for action in ('list', 'detail', 'complete'))
            continue
        if spec.role_no == 'gate_guard':
            assert 'todo' not in spec.miniapp_menu_keys
            assert not any(has(spec, f'workflow_task:{action}') for action in ('list', 'detail', 'complete'))
            continue
        assert 'todo' in spec.miniapp_menu_keys, spec.role_no
        assert has(spec, 'workflow_task:list'), spec.role_no
        assert has(spec, 'workflow_task:detail'), spec.role_no
        assert has(spec, 'workflow_task:complete') == (spec.role_no not in {'student', 'parent', 'admissions_teacher'}), spec.role_no
    for role_no in ('teacher', 'logistics', 'finance', 'parent', 'student', 'admissions_teacher', 'admissions_office'):
        assert not has(roles[role_no], 'workflow_task:supervise'), role_no


def test_admissions_roles_separate_record_management_and_finance_permissions():
    from app.modules.admission.catalog import MANAGE_TEACHERS, MANAGE_WORK_LOGS

    catalog = collect_catalog()
    roles = {role.role_no: role for role in seed.ROLE_SPECS}
    spec = roles['admissions_office']

    def grants(role):
        return {p.key for p in catalog.permissions if any(
            g.match(SimpleNamespace(permission_key=p.key, module_code=p.module_code)) for g in role.grants)}

    admission_keys = {p.key for p in catalog.permissions if p.module_code == 'admission'} - {'admission_commission:list'}
    granted = grants(spec)
    assert admission_keys and admission_keys <= granted
    menus = [m for m in catalog.menus if m.permission_key in admission_keys]
    assert menus
    assert all(m.permission_key in granted for m in menus)
    assert spec.data_scope_code == 'organization'
    assert {MANAGE_TEACHERS, MANAGE_WORK_LOGS} <= granted
    teacher_grants = grants(roles['admissions_teacher'])
    assert {'admission_work_log:list', 'admission_work_log:create'} <= teacher_grants
    assert not ({MANAGE_TEACHERS, MANAGE_WORK_LOGS, 'admission_teacher:create'} & teacher_grants)
    assert 'admission_commission:list' not in granted
    assert 'admission_commission:list' in grants(roles['finance'])


def test_unbound_business_menu_is_not_automatically_granted_to_every_role():
    menus = [SimpleNamespace(id=uuid4(), portal_code='standard', menu_key=key)
             for key in ('home', 'unbound_business', 'allowed_business', 'denied_business')]
    definitions = {('standard', m.menu_key): None for m in menus}
    definitions[('standard', 'allowed_business')] = 'sample:list'
    definitions[('standard', 'denied_business')] = 'sample:manage'
    for spec in seed.ROLE_SPECS:
        if spec.miniapp_menu_keys is None:
            selected = seed._miniapp_menu_ids(spec, menus, {'sample:list'}, definitions)
            assert selected == {menus[0].id, menus[2].id}
    explicit = seed.RoleSpec('sample', '示例', 'self', '', miniapp_menu_keys=frozenset({'unbound_business'}))
    assert seed._miniapp_menu_ids(explicit, menus, set(), definitions) == {menus[1].id}


def test_parent_feed_and_student_report_grants_are_limited_to_required_actions():
    catalog = collect_catalog()
    roles = {role.role_no: role for role in seed.ROLE_SPECS}
    granted = {
        key: {p.key for p in catalog.permissions
              if any(g.match(SimpleNamespace(permission_key=p.key, module_code=p.module_code)) for g in roles[key].grants)}
        for key in ("parent", "student")
    }
    assert {key for key in granted["parent"] if key.startswith("class_log:")} == {
        "class_log:list", "class_log:detail", "class_log:parent",
    }
    assert "anonymous_report:submit" in granted["student"]
    assert "anonymous_report:process" not in granted["student"]
    assert "anonymous_report:identity" not in granted["student"]


def test_inspection_ledger_is_registered_and_in_student_affairs_explicit_menu_list():
    catalog = collect_catalog()
    entries = [m for m in catalog.miniapp_menus if m.path == "/pages/eval-ledger/index"]
    assert len(entries) == 1
    menu = entries[0]
    assert (menu.portal_code, menu.menu_key, menu.menu_name, menu.permission_key) == (
        "standard", "edu_homeroom_ledger", "督察记录", "homeroom_ledger:list")
    assert menu.permission_key in {p.key for p in catalog.permissions}
    staff = next(s for s in seed.ROLE_SPECS if s.role_no == "student_affairs")
    assert menu.menu_key in staff.miniapp_menu_keys
    for role_no in ("student", "parent", "admissions_teacher"):
        spec = next(s for s in seed.ROLE_SPECS if s.role_no == role_no)
        assert menu.menu_key not in spec.miniapp_menu_keys


def test_digital_resume_demo_is_student_only():
    from app.modules.education import tenant_setup_mobile

    catalog = collect_catalog()
    permission_keys = {permission.key for permission in catalog.permissions}
    menu = next(item for item in catalog.miniapp_menus if item.menu_key == "edu_student_digital_resume")
    assert menu.permission_key == "student_digital_resume:mobile"
    assert menu.permission_key in permission_keys
    assert tenant_setup_mobile.DEFAULTS[menu.permission_key] == {"student", "digital_resume_demo_student"}

    roles = {spec.role_no: spec for spec in seed.ROLE_SPECS}
    assert menu.menu_key in roles["digital_resume_demo_student"].miniapp_menu_keys
    assert menu.menu_key not in roles["student"].miniapp_menu_keys
    assert menu.menu_key not in roles["parent"].miniapp_menu_keys
    assert menu.menu_key not in roles["homeroom_teacher"].miniapp_menu_keys
    assert any(grant.match(SimpleNamespace(permission_key=menu.permission_key, module_code="student_affairs"))
               for grant in roles["digital_resume_demo_student"].grants)
    assert not any(grant.match(SimpleNamespace(permission_key=menu.permission_key, module_code="student_affairs"))
                   for grant in roles["student"].grants)
    permission = next(p for p in catalog.permissions if p.key == menu.permission_key)
    for role_no, spec in roles.items():
        if role_no == "digital_resume_demo_student":
            continue
        assert menu.menu_key not in spec.miniapp_menu_keys, role_no
        assert not any(
            grant.match(
                SimpleNamespace(
                    permission_key=menu.permission_key,
                    module_code=permission.module_code,
                )
            )
            for grant in spec.grants
        ), role_no

    account = next(item for item in seed.ACCOUNTS if item.email == "student@example.com")
    assert "digital_resume_demo_student" in account.role_nos
    assert any(grant.match(SimpleNamespace(
        permission_key="student_digital_resume:review", module_code="student_affairs",
    )) for grant in roles["homeroom_teacher"].grants)
