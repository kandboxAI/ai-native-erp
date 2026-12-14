"""导入已计算工资、核对账号、按月发布工资条；不会执行银行转账。"""
import hashlib
from collections import defaultdict
from datetime import date
from decimal import Decimal
from uuid import UUID
from app.auth.scope_filters import resolve_effective_data_scope, ensure_org_access, resolve_write_org_id
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.user_profile.person_login_service import active_named_accounts, account_briefs
from app.modules.user_profile.provisioning import assign_roles
from . import payslip_repository as repo
from .payslip_presentation import fields as display_fields, group as field_group
from .payslip_models import HrPayrollImport, HrPayrollImportColumn, HrPayrollSlip, HrPayrollSlipValue, HrPayrollImportSummary
from .payslip_excel import parse, clean, TYPES, OTHER_PERSONNEL_TYPE
from .evaluation_support import notify
VIEW = 'education:payroll:view'
IMPORT = 'education:payroll:calculate'
SEND = 'education:payroll:review'
MINE = 'education:payroll:mine'

def month_date(value):
    try:
        d = date.fromisoformat(value + '-01')
        if len(value) != 7:
            raise ValueError()
        return d
    except (ValueError, TypeError):
        raise AppException('工资月份格式应为YYYY-MM', 422)

async def organization(user, permission=VIEW):
    if permission not in user.permissions or VIEW not in user.permissions:
        raise AppException('没有工资管理权限', 403)
    if resolve_effective_data_scope(user, permission) not in {'all', 'organization'}:
        raise AppException('工资管理需要本单位范围的财务授权', 403)
    org = resolve_write_org_id(user, user.org_id, permission)
    ensure_org_access(user, org, permission)
    return org

def touch(row, user):
    row.updated_at = utc_now()
    row.updated_by = user.user_id

def check_version(row, n):
    if row.version_no != n:
        raise AppException('数据已更新，请刷新后再操作', 409)

def _display_personnel_type(code):
    return code if code in TYPES else OTHER_PERSONNEL_TYPE


def slip_payload(s):
    kind = _display_personnel_type(s.personnel_type_code)
    return dict(id=str(s.id), name=s.employee_name_snapshot, type=kind, type_name=TYPES[kind], sheet=s.source_sheet_snapshot, row=s.source_row_no, user_id=str(s.user_id) if s.user_id else None, match_status=s.match_status_code, gross=str(s.gross_amount) if s.gross_amount is not None else None, net=str(s.net_amount), sent_at=s.sent_at)

async def match(session, user, org, names):
    found = await active_named_accounts(session, tenant_id=user.tenant_id, org_id=org, names={clean(n) for n in names})
    brief = await account_briefs(session, {u['user_id'] for u in found})
    result = defaultdict(dict)
    for u in found:
        for name in {clean(u['display_name']), clean(u['person_name'])}:
            if name:
                result[name][str(u['user_id'])] = dict(id=str(u['user_id']), name=u['display_name'], label=f"{u['display_name']} · {brief.get(u['user_id'], {}).get('login_mobile_masked') or str(u['user_id'])[-8:]}")
    return {n: list(values.values()) for n, values in result.items()}

async def preview(user, content, filename, month=None):
    org = await organization(user, IMPORT)
    data = parse(content, filename, month)
    async with get_session_context() as session:
        matches = await match(session, user, org, [r['name'] for r in data['rows']])
        existing = await repo.rows(session, HrPayrollImport, org, month=month_date(data['month']))
    for r in data['rows']:
        r['candidates'] = matches.get(clean(r['name']), [])
        r['match_status'] = 'matched' if len(r['candidates']) == 1 else 'ambiguous' if r['candidates'] else 'unmatched'
    return data | dict(existing_id=str(existing[0].id) if existing else None, existing_status=existing[0].status_code if existing else None, total=len(data['rows']), matched=sum((r['match_status'] == 'matched' for r in data['rows'])), net_total=str(sum((Decimal(r['net']) for r in data['rows'] if r['net'] is not None), Decimal(0))))

async def import_file(user, content, filename, month=None, replace=False):
    org = await organization(user, IMPORT)
    data = parse(content, filename, month)
    if data['errors']:
        raise AppException(f"还有{len(data['errors'])}行实发金额无效，请按预览提示修正原表", 422)
    period = month_date(data['month'])
    async with get_session_context() as session:
        await repo.lock_month(session, org, period)
        old = await repo.rows(session, HrPayrollImport, org, month=period)
        if old:
            if old[0].status_code == 'published':
                raise AppException('本月已发布工资条，请先撤回后重新导入', 409)
            if not replace:
                raise AppException('本月已有工资表，请确认替换；原记录会保留为历史版本', 409)
            old[0].deleted_at = utc_now()
            old[0].deleted_by = user.user_id
            await repo.add(session, old[0])
        batch = await repo.add(session, HrPayrollImport(org_id=org, month=period, file_name=filename[:255], file_digest=hashlib.sha256(content).hexdigest(), created_by=user.user_id, updated_by=user.user_id))
        cols = {c['key']: HrPayrollImportColumn(org_id=org, import_id=batch.id, field_key=c['key'], field_label=c['label'], sort_no=n, created_by=user.user_id, updated_by=user.user_id) for n, c in enumerate(data['columns'])}
        await repo.add_all(session, list(cols.values()))
        matches = await match(session, user, org, [r['name'] for r in data['rows']])
        values = []
        slips = []
        for r in data['rows']:
            candidates = matches.get(clean(r['name']), [])
            slip = HrPayrollSlip(org_id=org, import_id=batch.id, employee_name_snapshot=r['name'], personnel_type_code=r['type'], source_sheet_snapshot=r['sheet'], source_row_no=r['row'], user_id=UUID(candidates[0]['id']) if len(candidates) == 1 else None, match_status_code='matched' if len(candidates) == 1 else 'ambiguous' if candidates else 'unmatched', gross_amount=Decimal(r['gross']) if r['gross'] is not None else None, net_amount=Decimal(r['net']), net_field_key=r['net_field'], created_by=user.user_id, updated_by=user.user_id)
            slips.append(slip)
            values.extend((HrPayrollSlipValue(org_id=org, slip_id=slip.id, column_id=cols[key].id, value_text=v[0], value_type_key=v[1], created_by=user.user_id, updated_by=user.user_id) for key, v in r['values'].items()))
        await repo.add_all(session, slips)
        await repo.add_all(session, values)
        await repo.add_all(session, [HrPayrollImportSummary(org_id=org, import_id=batch.id, **s, created_by=user.user_id, updated_by=user.user_id) for s in data['summaries']])
        await session.commit()
        return dict(id=str(batch.id), count=len(slips))

async def list_batches(user, month=None):
    org = await organization(user)
    async with get_session_context() as session:
        batches = await repo.rows(session, HrPayrollImport, org, **{'month': month_date(month)} if month else {})
        slips = await repo.rows(session, HrPayrollSlip, org, import_id=[b.id for b in batches]) if batches else []
        return [dict(id=str(b.id), month=b.month.strftime('%Y-%m'), file_name=b.file_name, status=b.status_code, version_no=b.version_no, published_at=b.published_at, people_count=len({s.employee_name_snapshot for s in slips if s.import_id == b.id}), slip_count=sum((s.import_id == b.id for s in slips)), matched_count=sum((s.import_id == b.id and s.user_id is not None for s in slips)), sent_count=sum((s.import_id == b.id and s.sent_at is not None for s in slips)), net_total=str(sum((s.net_amount for s in slips if s.import_id == b.id), Decimal(0)))) for b in sorted(batches, key=lambda b: b.month, reverse=True)]

async def get_batch(session, org, batch_id, lock=False):
    b = await repo.batch(session, org, batch_id, lock)
    if b is None:
        raise AppException('工资表不存在或不在你的查看范围', 404)
    return b

async def detail(user, batch_id, page=1, page_size=20, keyword='', personnel_type='', match_status=''):
    org = await organization(user)
    async with get_session_context() as session:
        b = await get_batch(session, org, batch_id)
        all_rows = await repo.rows(session, HrPayrollSlip, org, import_id=b.id)
        matches = await match(session, user, org, [s.employee_name_snapshot for s in all_rows])
        by_type = defaultdict(list)
        for slip in all_rows:
            by_type[_display_personnel_type(slip.personnel_type_code)].append(slip)
        filtered = [
            s for s in all_rows
            if (not keyword or keyword in s.employee_name_snapshot)
            and (not personnel_type or personnel_type in (s.personnel_type_code, _display_personnel_type(s.personnel_type_code)))
            and (not match_status or (match_status == 'sent' and s.sent_at is not None)
                 or (match_status == 'unsent' and s.sent_at is None) or s.match_status_code == match_status)
        ]
        overview = [
            dict(type=code, name=label, count=len(by_type[code]),
                 net=str(sum((s.net_amount for s in by_type[code]), Decimal(0))))
            for code, label in TYPES.items()
        ]
        selected = sorted(filtered, key=lambda s: (s.source_sheet_snapshot, s.source_row_no))[(page - 1) * page_size:page * page_size]
        cols = await repo.rows(session, HrPayrollImportColumn, org, import_id=b.id)
        values = await repo.rows(session, HrPayrollSlipValue, org, slip_id=[s.id for s in selected]) if selected else []
        return dict(id=str(b.id), month=b.month.strftime('%Y-%m'), status=b.status_code, version_no=b.version_no, columns=[dict(id=str(c.id), key=c.field_key, label=c.field_label, group=field_group(c.field_label)) for c in sorted(cols, key=lambda c: c.sort_no)], total=len(filtered), overview=overview, summaries=[dict(label=s.label, people_count=str(s.people_count) if s.people_count is not None else None, amount=str(s.amount) if s.amount is not None else None, remark=s.remark) for s in await repo.rows(session, HrPayrollImportSummary, org, import_id=b.id)], rows=[slip_payload(s) | dict(candidates=matches.get(clean(s.employee_name_snapshot), []), values={str(v.column_id): v.value_text for v in values if v.slip_id == s.id}) for s in selected])

async def bind(user, batch_id, slip_id, version_no, user_id):
    org = await organization(user, IMPORT)
    async with get_session_context() as session:
        b = await get_batch(session, org, batch_id, True)
        check_version(b, version_no)
        slips = await repo.rows(session, HrPayrollSlip, org, import_id=b.id, id=slip_id)
        if not slips:
            raise AppException('工资条不存在', 404)
        s = slips[0]
        if s.sent_at:
            raise AppException('工资条已发布，请撤回后再调整接收账号', 409)
        candidates = (await match(session, user, org, [s.employee_name_snapshot])).get(clean(s.employee_name_snapshot), [])
        if user_id is not None and str(user_id) not in {c['id'] for c in candidates}:
            raise AppException('只能选择当前单位有效的同名账号，请先核对账号姓名', 422)
        s.user_id = user_id
        s.match_status_code = 'matched' if user_id else 'unmatched'
        touch(s, user)
        await repo.add(session, s)
        b.version_no += 1
        touch(b, user)
        await repo.add(session, b)
        await session.commit()

async def refresh(user, batch_id, version_no):
    org = await organization(user, IMPORT)
    async with get_session_context() as session:
        b = await get_batch(session, org, batch_id, True)
        check_version(b, version_no)
        slips = await repo.rows(session, HrPayrollSlip, org, import_id=b.id)
        matches = await match(session, user, org, [s.employee_name_snapshot for s in slips])
        for s in slips:
            if s.sent_at:
                continue
            candidates = matches.get(clean(s.employee_name_snapshot), [])
            ids = {c['id'] for c in candidates}
            if s.user_id and str(s.user_id) in ids:
                continue
            s.user_id = UUID(candidates[0]['id']) if len(candidates) == 1 else None
            s.match_status_code = 'matched' if len(candidates) == 1 else 'ambiguous' if candidates else 'unmatched'
            touch(s, user)
            await repo.add(session, s)
        b.version_no += 1
        touch(b, user)
        await repo.add(session, b)
        await session.commit()

async def publish(user, batch_id, version_no, withdraw=False):
    org = await organization(user, SEND)
    async with get_session_context() as session:
        b = await get_batch(session, org, batch_id, True)
        check_version(b, version_no)
        slips = await repo.rows(session, HrPayrollSlip, org, import_id=b.id)
        if withdraw:
            b.status_code = 'draft'
            for s in slips:
                s.sent_at = None
                touch(s, user)
                await repo.add(session, s)
            result = dict(sent=0, skipped=len(slips))
        else:
            matches = await match(session, user, org, [s.employee_name_snapshot for s in slips])
            groups = defaultdict(list)
            for s in slips:
                if s.sent_at or not s.user_id:
                    continue
                if str(s.user_id) not in {c['id'] for c in matches.get(clean(s.employee_name_snapshot), [])}:
                    continue
                groups[s.user_id].append(s)
            if not groups:
                raise AppException('没有可发送的工资条，请核对未发记录的账号匹配状态', 409)
            from app.modules.role.service import ensure_business_role
            await ensure_business_role(session, role_no='payroll_recipient', role_name='工资条接收人', permission_keys=[MINE], actor_id=user.user_id)
            for uid, items in groups.items():
                await assign_roles(session, uid, ['payroll_recipient'], created_by=user.user_id)
                result = await notify(session, scene_code='education.payroll.slip_published', business_type='payroll_import', business_id=b.id, event_key=f'education.payroll.slip_published:{b.id}:{uid}:{b.version_no}', org_id=org, payload=dict(title=f'{b.month:%Y年%m月}工资条已发布', content='本月工资条已发布，请进入我的工资条查看明细。', redirect_url=f'/finance/my-payslips?batch_id={b.id}'), recipients={'recipient': [uid]}, created_by=user.user_id)
                if result is None or result.recipient_count != 1:
                    raise AppException('工资条消息暂时无法发送，本次未发布，请稍后重试', 503)
                for s in items:
                    s.sent_at = utc_now()
                    touch(s, user)
                    await repo.add(session, s)
            b.status_code = 'published'
            b.published_at = utc_now()
            result = dict(sent=sum((len(v) for v in groups.values())), accounts=len(groups), skipped=sum((s.sent_at is None for s in slips)))
        b.version_no += 1
        touch(b, user)
        await repo.add(session, b)
        await session.commit()
        return result

async def mine(user, month=None, batch_id=None, page=1, page_size=10):
    if MINE not in user.permissions:
        raise AppException('没有本人工资条查看权限，请重新登录刷新授权', 403)
    async with get_session_context() as session:
        found, total = await repo.my_slips(session, user, month_date(month) if month else None, batch_id, page, page_size)
        return dict(total=total, rows=[slip_payload(s) | dict(month=b.month.strftime('%Y-%m')) for s, b in found])

async def my_detail(user, slip_id):
    if MINE not in user.permissions:
        raise AppException('没有本人工资条查看权限', 403)
    async with get_session_context() as session:
        found = await repo.own_slip(session, user, slip_id)
        if not found:
            raise AppException('工资条已撤回或不属于本人', 404)
        s, b = found
        cols = await repo.rows(session, HrPayrollImportColumn, s.org_id, import_id=b.id)
        values = await repo.rows(session, HrPayrollSlipValue, s.org_id, slip_id=s.id)
        names = {c.id: c for c in cols}
        return slip_payload(s) | dict(month=b.month.strftime('%Y-%m'), fields=display_fields(names,values))
