"""班级、教师导入的附属关系：同一行与主资料在同一事务内保存。"""
import re

from app.core.exceptions import AppException
from .import_excel import CAPABILITY_TYPES
from .models import EduCourse, EduMajor
from .repository import ENTITY_SPECS, repository


async def resolve_import_links(session, entity, data, org_id):
    field = {"class": "major_nos", "teacher": "course_capabilities"}.get(entity)
    if not field:
        return []
    value = data.pop(field, None)
    if not value or not str(value).strip():
        return []
    result, seen = [], set()
    for index, token in enumerate(filter(None, (s.strip() for s in re.split(r"[;；,，\n]+", str(value))))):
        no = token
        capability = "primary"
        if entity == "teacher" and (":" in token or "：" in token):
            no, label = token.replace("：", ":").rsplit(":", 1)
            no, label = no.strip(), label.strip()
            capability = CAPABILITY_TYPES.get(label, label)
            if capability not in CAPABILITY_TYPES.values():
                raise AppException(f"课程能力“{label}”无效，请填主讲、可讲或可代课")
        if not no or no in seen:
            raise AppException("专业编号或课程能力中存在空编号或重复编号")
        seen.add(no)
        table, column, label = (EduMajor, "major_no", "专业编号") if entity == "class" else (EduCourse, "course_no", "课程编号")
        target = await repository.lookup_id(session, table, column, no, org_id)
        if target is None:
            raise AppException(f"{label}“{no}”不存在于当前学校")
        result.append({"entity": "classMajor", "major_id": target, "is_primary": index == 0} if entity == "class"
                      else {"entity": "teacherCourse", "course_id": target, "capability_code": capability})
    if not result:
        raise AppException("请填写有效的专业编号或课程能力，或将该单元格留空")
    return result


async def save_import_links(session, user, entity, parent_id, org_id, links):
    from .service import service
    from .base_data_validation import validate_base_entity
    from .master_data_audit import stage_change
    from .master_data_repository import MASTER_DATA, audit_snapshot, singleton_audit_snapshots

    expected = {"class": ("classMajor", "class_id"), "teacher": ("teacherCourse", "teacher_id")}.get(entity)
    if not expected:
        raise AppException("该资料不支持关联导入")
    child_entity, parent_field = expected
    for link in links:
        if link.get("entity") != child_entity:
            raise AppException("关联导入类型不匹配")
        spec = ENTITY_SPECS[child_entity]
        payload = {key: value for key, value in link.items() if key != "entity"}
        payload.update({parent_field: parent_id, "org_id": org_id})
        item_id = await repository.find_existing(session, spec, payload, org_id)
        action = "update" if item_id else "create"
        service.require(user, spec, action)
        if item_id and await repository.editable_record(session, spec, item_id, user) is None:
            raise AppException("关联记录不存在或无权修改", 403)
        # 更新仅修改所填关系的能力/主专业标记，保留首选教师、方向组等未填写字段。
        model = spec.update_model if item_id else spec.create_model
        payload = model.model_validate(payload).model_dump(exclude_unset=bool(item_id))
        missing = await repository.validate_references(session, spec, payload, org_id)
        if missing:
            raise AppException("关联专业或课程不存在或不属于当前学校")
        await validate_base_entity(child_entity, payload, org_id=org_id, item_id=item_id, session=session)
        audited = child_entity in MASTER_DATA
        before = await audit_snapshot(session, spec, item_id) if audited and item_id else {}
        side_effects = await singleton_audit_snapshots(session, spec, payload, item_id) if audited else []
        await repository.prepare_singletons(session, child_entity, payload, org_id, item_id)
        saved = await spec.repository.update(session, str(item_id), payload, user) if item_id else await spec.repository.create(session, payload, user)
        if saved is None:
            raise AppException("关联记录不存在或无权修改", 403)
        if audited:
            await stage_change(session, spec, user, before, await audit_snapshot(session, spec, saved.id), action)
            for previous in side_effects:
                await stage_change(session, spec, user, previous, await audit_snapshot(session, spec, previous["id"]), "update")
