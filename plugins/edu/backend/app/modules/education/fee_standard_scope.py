"""收费标准适用范围：新范围使用对象关系表，旧多专业 JSON 仅作读取兼容。"""
from __future__ import annotations

from uuid import UUID

from .fee_models import EduFeeStandardScope

MAJOR_IDS_KEY = "major_ids"


def applicable_major_ids(scope: EduFeeStandardScope | None) -> frozenset[UUID] | None:
    """返回适用专业集合；``None`` 表示不限。"""
    if scope is None:
        return None
    ids: list[UUID] = []
    targets = getattr(scope, "_targets", None)
    if targets is not None:
        relational = [row.major_id for row in targets if row.major_id is not None]
        # 兼容未转换的旧标准，只读旧 JSON；新写入只保存关系表。
        if relational:
            return frozenset(relational)
    raw = (scope.flex_form or {}).get(MAJOR_IDS_KEY)
    if isinstance(raw, list):
        for item in raw:
            try:
                ids.append(UUID(str(item)))
            except (TypeError, ValueError):
                continue
    if not ids and scope.major_id:
        ids = [scope.major_id]
    return frozenset(ids) if ids else None


def major_in_scope(scope: EduFeeStandardScope | None, major_id: UUID | None) -> bool:
    allowed = applicable_major_ids(scope)
    if allowed is None:
        return True
    if major_id is None:
        return False
    return major_id in allowed


def major_sets_overlap(left: EduFeeStandardScope | None, right_ids: frozenset[UUID] | None) -> bool:
    """判断已有范围与拟写入的专业集合是否交叉（任一方不限则交叉）。"""
    left_ids = applicable_major_ids(left)
    if left_ids is None or right_ids is None:
        return True
    return bool(left_ids & right_ids)


def scope_major_payload(major_ids: list[UUID] | None) -> tuple[UUID | None, dict]:
    """规范化写入：返回 (major_id 冗余列, flex_form 片段)。"""
    cleaned: list[UUID] = []
    seen: set[UUID] = set()
    for ident in major_ids or []:
        if ident in seen:
            continue
        seen.add(ident)
        cleaned.append(ident)
    if not cleaned:
        return None, {MAJOR_IDS_KEY: []}
    return cleaned[0], {MAJOR_IDS_KEY: [str(ident) for ident in cleaned]}


def target_ids(scope, field):
    return {getattr(row, field) for row in getattr(scope, "_targets", []) if getattr(row, field) is not None}


SCOPE_LABELS = {"all": "全体学生", "grade": "按年级", "major": "按专业", "grade_major": "按年级与专业",
                "class": "按班级", "treatment": "按特殊待遇名单", "student": "按指定学生"}


def scope_type(scope):
    if scope is None:
        return "all"
    if target_ids(scope, "student_id"):
        return "student"
    if getattr(scope, "treatment_group_id", None):
        return "treatment"
    if target_ids(scope, "class_id"):
        return "class"
    if scope.grade_level is not None and applicable_major_ids(scope):
        return "grade_major"
    if applicable_major_ids(scope):
        return "major"
    if scope.grade_level is not None or scope.cohort is not None:
        return "grade"
    return "all"


def specificity(scope):
    return {"all": 0, "grade": 1, "major": 2, "grade_major": 3,
            "class": 4, "treatment": 5, "student": 6}[scope_type(scope)]


def scope_rank(scope):
    """同类范围中，指定届别比不限届别更具体；最后保留原同级优先级。"""
    return (specificity(scope), int(bool(scope and scope.cohort is not None)), scope.priority if scope else 0)
