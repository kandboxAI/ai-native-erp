"""教育主数据留痕编排：完整业务动作结束后，与字段日志一起一次提交。"""
from uuid import UUID
from .master_data_repository import MASTER_DATA
from app.modules.operation_log.service import append_entity_change
from app.core.exceptions import AppException
from sqlalchemy.exc import IntegrityError, SQLAlchemyError


async def commit_changes(transaction):
    try:
        await transaction.commit()
    except IntegrityError as exc:
        await transaction.rollback()
        raise AppException('编号或关联关系已存在，不能重复保存', status_code=409) from exc
    except SQLAlchemyError as exc:
        await transaction.rollback()
        raise AppException('变更记录未能完整保存，本次操作未生效，请联系管理员检查后重试', status_code=409) from exc


class PendingCommitSession:
    """旧仓储的中间commit改为flush，由拥有者在业务和留痕齐备后提交。

    保留原session租户、锁、回滚及refresh；不创建独立事务/连接。
    """
    def __init__(self, session):
        self.session = session

    def __getattr__(self, key):
        return getattr(self.session, key)

    async def commit(self):
        await self.session.flush()


PRIVATE_FIELDS = {'birth_date', 'id_card_no', 'mobile', 'phone', 'email', 'address', 'flex_form'}
SKIP_FIELDS = {'id', 'created_at', 'updated_at', 'created_by', 'updated_by', 'deleted_by'}
EXTRA_LABELS = {'full_name': '姓名', 'gender_code': '性别', 'department_id': '所属部门',
                'hire_date': '入职日期', 'employment_status_code': '任职状态',
                'education_level_code': '学历', 'title_level_code': '职称',
                'head_teacher_id': '班主任', 'lead_teacher_id': '主讲教师',
                'head_teacher_category_code': '班主任类别',
                'assistant_teacher_id': '助教', 'deleted_at': '删除时间',
                'birth_date': '出生日期', 'mobile': '联系电话', 'phone': '联系电话', 'email': '邮箱',
                'id_card_no': '证件信息', 'address': '联系地址', 'flex_form': '扩展信息'}


def changes_for(spec, before, after):
    columns = spec.repository.table_model.__table__.c
    fields = set(spec.repository.writable_columns) | set(EXTRA_LABELS) | PRIVATE_FIELDS | {'org_id', 'deleted_at'}
    result = []
    for key in sorted(fields - SKIP_FIELDS):
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        if key in PRIVATE_FIELDS and old in (None, '', {}, []) and new in (None, '', {}, []):
            continue
        column = columns.get(key)
        label = EXTRA_LABELS.get(key) or ((column.comment or key).split('；')[0] if column is not None else key)
        if key in PRIVATE_FIELDS:
            old = new = '敏感内容不留存'
        result.append({'field': key, 'label': label, 'before': old, 'after': new})
    if spec.key == 'room':
        labels = {'lab_no': '实训室编号', 'building_name': '楼栋', 'manager_name': '负责人',
                  'planned_machine_count': '规划机器数', 'open_status_code': '实训室使用状态', 'remark': '实训室备注'}
        old_details, new_details = before.get('lab_details') or {}, after.get('lab_details') or {}
        for key, label in labels.items():
            old, new = old_details.get(key), new_details.get(key)
            if old != new:
                result.append({'field': f'lab_details.{key}', 'label': label, 'before': old, 'after': new})
    return result


async def stage_change(session, spec, user, before, after, action, *, extra_changes=None):
    target = after or before
    label = next((target.get(key) for key in ('academic_year_no', 'term_name', 'major_name',
        'course_name', 'room_name', 'class_name', 'full_name', 'slot_name', 'offering_no',
        'group_name', 'student_no', 'teacher_no') if target.get(key)), MASTER_DATA[spec.key])
    changes = [*changes_for(spec, before, after), *(extra_changes or [])]
    for change in changes:
        if change['field'] == 'party_id':
            for edge, snapshot in (('before', before), ('after', after)):
                if change[edge]:
                    change[f'{edge}_display'] = snapshot.get('full_name') or '关联人员资料'
    from .master_data_repository import display_references
    await display_references(session, spec, changes, user, f'{spec.permission_prefix}:{action}')
    append_entity_change(session, module_code='education', entity_key=spec.key,
        target_owner_id=target.get('created_by'),
        target_id=UUID(str(target['id'])), org_id=UUID(str(target['org_id'])), user=user,
        action=action, target_label=str(label), changes=changes)
