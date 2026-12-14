"""专业下稳定培养方向；仅启停，不删除或复用身份。"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field, bool_field, created_at_field, flex_form_field,
    id_field, org_field, updated_at_field,
)


class EduTrainingDirection(SQLModel, table=True):
    __tablename__ = "edu_training_direction"
    __table_args__ = (
        UniqueConstraint("org_id", "major_id", "direction_no"),
        CheckConstraint("revision > 0", name="revision_positive"),
        CheckConstraint("length(trim(direction_no)) > 0", name="direction_no_nonempty"),
        CheckConstraint("length(trim(direction_name)) > 0", name="direction_name_nonempty"),
        {"comment": "培养方向：一行为某组织专业下一个稳定培养方向；仅启停，非方案版本或班级专业。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    major_id: UUID = Field(foreign_key="edu_major.id", ondelete="RESTRICT", index=True,
                           nullable=False, sa_column_kwargs={"comment": "所属专业；引用edu_major，必须与方向同组织"})
    direction_no: str = Field(max_length=64, nullable=False,
                              sa_column_kwargs={"comment": "方向编号；同组织专业内唯一；首版创建后不可改，不因停用复用"})
    direction_name: str = Field(max_length=128, nullable=False,
                                sa_column_kwargs={"comment": "培养方向当前显示名称；改名不改变身份，不覆盖方案历史快照"})
    is_active: bool = bool_field("是否启用；停用禁止新增引用，不消除历史身份", default=True)
    revision: int = Field(default=1, nullable=False,
                           sa_column_kwargs={"comment": "内容修订号；正整数，维护时比较后递增，防止覆盖其他修改"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
