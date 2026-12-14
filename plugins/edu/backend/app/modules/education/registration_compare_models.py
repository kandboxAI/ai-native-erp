"""学籍对比的最新结果。"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel

from app.framework.db.models import audit_user_field, created_at_field, flex_form_field, id_field, org_field, updated_at_field


class EduStuRegistrationComparison(SQLModel, table=True):
    __tablename__ = "edu_stu_registration_comparison"
    __table_args__ = (
        UniqueConstraint("org_id", name="uk_edu_stu_registration_comparison_org_id"),
        {"comment": "学籍对比：一行是学校或校区最近一次成功对比的汇总。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="CASCADE")
    file_name: str = Field(max_length=255, sa_column_kwargs={"comment": "来源 Excel 文件名"})
    system_count: int = Field(sa_column_kwargs={"comment": "对比时系统在校学生数"})
    excel_count: int = Field(sa_column_kwargs={"comment": "来源 Excel 名单行数，包含待核对行"})
    matched_count: int = Field(sa_column_kwargs={"comment": "身份证号和姓名均匹配的学生数"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("第一次对比的操作人", ondelete="SET NULL")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("最近一次对比的操作人", ondelete="SET NULL")
    flex_form: dict = flex_form_field()


class EduStuRegistrationDifference(SQLModel, table=True):
    __tablename__ = "edu_stu_registration_difference"
    __table_args__ = {"comment": "学籍对比明细：一行是一侧名单中的一条差异或待核对记录。"}

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="CASCADE")
    comparison_id: UUID = Field(foreign_key="edu_stu_registration_comparison.id", ondelete="CASCADE", index=True, sa_column_kwargs={"comment": "所属学籍对比结果"})
    side_key: str = Field(max_length=16, sa_column_kwargs={"comment": "来源标识：system 系统，excel 导入文件"})
    result_key: str = Field(max_length=16, sa_column_kwargs={"comment": "差异标识：missing 仅本侧有，review 待核对"})
    full_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "对比当时姓名；敏感个人信息"})
    student_no_snapshot: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "对比当时来源名单的校内学号"})
    registration_no_snapshot: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "对比当时来源名单的全国学籍号"})
    class_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "对比当时来源名单的班级名称"})
    excel_row_no: int | None = Field(default=None, sa_column_kwargs={"comment": "Excel 原始行号，系统名单无此值"})
    reason: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "待人工核对原因"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("生成该明细的操作人", ondelete="SET NULL")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("更新该明细的操作人", ondelete="SET NULL")
    flex_form: dict = flex_form_field()
