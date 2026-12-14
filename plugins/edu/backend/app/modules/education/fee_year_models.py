"""按学年组织收费规则，确认后以原个人安排和AR账单保存核定快照。"""
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID
from sqlalchemy import CheckConstraint, DateTime, Index, Numeric, text
from sqlmodel import SQLModel, Field
from app.framework.db.models import id_field, org_field, created_at_field, updated_at_field, audit_user_field, deleted_at_field, flex_form_field, bool_field

class EduFeeYearScheme(SQLModel, table=True):
    __tablename__ = "edu_fee_year_scheme"
    id: UUID = id_field()
    org_id: UUID = org_field(index=False,ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
    __table_args__ = (CheckConstraint("revision >= 1 AND confirmed_revision >= 0 AND confirmed_revision <= revision",name="revisions"), Index("uk_edu_fee_year_scheme_org_year", "org_id", "academic_year_id", unique=True, postgresql_where=text("deleted_at is null")), {"comment": "学年收费安排：一行为一个学校学年的收费规则草稿及确认版本。"})
    academic_year_id: UUID = Field(foreign_key="edu_academic_year.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"收费所属学年；引用edu_academic_year"})
    scheme_name: str = Field(max_length=128, sa_column_kwargs={"comment":"收费安排名称"})
    revision: int = Field(default=1, sa_column_kwargs={"comment":"草稿修订号；乐观并发校验"})
    confirmed_revision: int = Field(default=0, sa_column_kwargs={"comment":"最近确认的草稿版本；0表示未确认"})
    confirmed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment":"最近确认时间；不表示已出账"})
    confirmed_by: UUID | None = audit_user_field("最近确认人；引用sys_user", ondelete="RESTRICT")


class EduFeeYearProject(SQLModel, table=True):
    __tablename__ = "edu_fee_year_project"
    id: UUID = id_field()
    org_id: UUID = org_field(index=False,ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
    __table_args__ = (CheckConstraint("revision >= 1 AND confirmed_revision >= 0 AND confirmed_revision <= revision",name="revisions"), Index("idx_edu_fee_year_project_scheme_id", "scheme_id"), {"comment":"学年收费项目：一行为某学年的一项常规或补充收费。"})
    scheme_id: UUID = Field(foreign_key="edu_fee_year_scheme.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"所属学年收费安排"})
    revision: int = Field(default=1, sa_column_kwargs={"comment":"本项目草稿修订号"})
    confirmed_revision: int = Field(default=0, sa_column_kwargs={"comment":"本项目最近确认版本；独立于其他项目草稿"})
    is_active: bool = bool_field("本项目草稿是否继续收费；确认后才停止未出账部分", default=True)
    confirmed_from: date | None = Field(default=None, sa_column_kwargs={"comment":"最近确认版本开始执行的业务日期；不回算已出账费用"})
    project_name: str = Field(max_length=128, sa_column_kwargs={"comment":"收费项目名称；如学费或职业技能考试费"})
    item_type_code: str = Field(max_length=64, sa_column_kwargs={"comment":"项目分类；字典ar_fee_item_type"})
    fee_item_id: UUID | None = Field(default=None, foreign_key="ar_fee_item.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"确认时关联的AR收费项目；草稿可空"})
    collection_method_key: str = Field(max_length=32, sa_column_kwargs={"comment":"程序定义的收费安排：academic_year/term/month/split/once"})
    collect_term_no: int = Field(default=1, sa_column_kwargs={"comment":"学年一次性或补充收费安排收取的学期序号；1或2"})
    audience_key: str = Field(default="all", max_length=32, sa_column_kwargs={"comment":"程序定义的应收费对象：all/boarding/class/treatment/student"})
    class_id: UUID | None = Field(default=None, foreign_key="edu_class.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"应收费的指定班级；仅class对象使用"})
    treatment_group_id: UUID | None = Field(default=None, foreign_key="edu_fee_treatment_group.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"应收费的特殊待遇名单；仅treatment对象使用"})
    student_id: UUID | None = Field(default=None, foreign_key="edu_student.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"应收费的指定学生；仅student对象使用；个人信息"})
    is_refundable: bool = bool_field("本项目是否允许退款；由AR收费项目承接", default=True)
    is_supplement: bool = bool_field("是否临时补充收费；独立出账事项", default=False)


class EduFeeYearPrice(SQLModel, table=True):
    __tablename__ = "edu_fee_year_price"
    id: UUID = id_field()
    org_id: UUID = org_field(index=False,ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
    __table_args__ = (CheckConstraint("amount >= 0 AND (second_amount IS NULL OR second_amount >= 0) AND (first_installment IS NULL OR first_installment >= 0 AND first_installment <= amount)",name="amounts"), Index("idx_edu_fee_year_price_project_id", "project_id"), Index("idx_edu_fee_year_price_version_id", "version_id"), {"comment":"学年项目价格：一行为某适用范围的固定金额规则。"})
    version_id: UUID | None = Field(default=None, foreign_key="edu_fee_year_version.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"核定收费阶段；草稿为空，确认后绑定，旧草稿行删除不影响已确认规则的历史读取"})
    project_id: UUID = Field(foreign_key="edu_fee_year_project.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"所属收费项目"})
    scope_type_key: str = Field(default="all", max_length=32, sa_column_kwargs={"comment":"程序定义的价格适用范围；小范围优先"})
    grade_level: int | None = Field(default=None, sa_column_kwargs={"comment":"本收费学年的计价年级；1至3"})
    cohort: int | None = Field(default=None, sa_column_kwargs={"comment":"可选入学年份；与年级分别判断"})
    major_id: UUID | None = Field(default=None, foreign_key="edu_major.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"适用专业"})
    class_id: UUID | None = Field(default=None, foreign_key="edu_class.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"适用当前班级"})
    treatment_group_id: UUID | None = Field(default=None, foreign_key="edu_fee_treatment_group.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"适用特殊待遇名单"})
    student_id: UUID | None = Field(default=None, foreign_key="edu_student.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"适用指定学生；个人信息"})
    amount: Decimal = Field(sa_type=Numeric(18,2), sa_column_kwargs={"comment":"学年总额、第一学期金额或第一学期月额；人民币元"})
    second_amount: Decimal | None = Field(default=None, sa_type=Numeric(18,2), sa_column_kwargs={"comment":"第二学期金额或月额；空表示与第一学期相同；人民币元"})
    first_installment: Decimal | None = Field(default=None, sa_type=Numeric(18,2), sa_column_kwargs={"comment":"全年总额分学期收取时的第一期金额；第二期为全年总额减本值；人民币元"})


class EduFeeYearConcession(SQLModel, table=True):
    __tablename__ = "edu_fee_year_concession"
    id: UUID = id_field()
    org_id: UUID = org_field(index=False,ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
    __table_args__ = (CheckConstraint("value >= 0",name="amount"), Index("idx_edu_fee_year_concession_project_id", "project_id"), Index("idx_edu_fee_year_concession_version_id", "version_id"), {"comment":"学年项目减免：一行为按档案或待遇名单核定的每期减免规则。"})
    version_id: UUID | None = Field(default=None, foreign_key="edu_fee_year_version.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"核定收费阶段；草稿为空，确认后绑定，旧草稿行删除不影响已确认规则的历史读取"})
    project_id: UUID = Field(foreign_key="edu_fee_year_project.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"所属收费项目"})
    audience_key: str = Field(max_length=32, sa_column_kwargs={"comment":"程序定义的减免对象：work_study/day/boarding/treatment"})
    treatment_group_id: UUID | None = Field(default=None, foreign_key="edu_fee_treatment_group.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"减免待遇名单；档案对象时为空"})
    method_key: str = Field(max_length=32, sa_column_kwargs={"comment":"程序定义的减免方式：amount/percent/full"})
    value: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18,2), sa_column_kwargs={"comment":"每期减免金额（元）或减免比例（百分数）；全免时为0"})
    reason: str = Field(max_length=500, sa_column_kwargs={"comment":"减免原因；个人信息，不进入AI"})




class EduFeeYearVersion(SQLModel, table=True):
    __tablename__ = "edu_fee_year_version"
    id: UUID = id_field()
    org_id: UUID = org_field(index=False,ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
    __table_args__ = (Index("uk_edu_fee_year_version_project_revision", "project_id", "revision", unique=True),
        CheckConstraint("valid_to > valid_from AND revision >= 1",name="period_revision"),
        {"comment":"已确认收费阶段：一行为某项目一段执行期间的收费方式、对象、价格和减免版本；不从已有学生价格猜测历史规则。"})
    project_id: UUID = Field(foreign_key="edu_fee_year_project.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"所属学年收费项目"})
    revision: int = Field(sa_column_kwargs={"comment":"确认时项目修订号，与项目共同唯一"})
    valid_from: date = Field(sa_column_kwargs={"comment":"本阶段执行开始日；含当日"})
    valid_to: date = Field(sa_column_kwargs={"comment":"本阶段执行结束日；不含当日"})
    is_active: bool = bool_field("本阶段是否继续收费；停止收费阶段为否", default=True)
    project_name: str = Field(max_length=128, sa_column_kwargs={"comment":"收费项目名称；如学费或职业技能考试费"})
    item_type_code: str = Field(max_length=64, sa_column_kwargs={"comment":"项目分类；字典ar_fee_item_type"})
    fee_item_id: UUID | None = Field(default=None, foreign_key="ar_fee_item.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"本阶段核定的AR收费项目；不收费阶段可空"})
    collection_method_key: str = Field(max_length=32, sa_column_kwargs={"comment":"程序定义的收费安排：academic_year/term/month/split/once"})
    collect_term_no: int = Field(default=1, sa_column_kwargs={"comment":"学年一次性或补充收费安排收取的学期序号；1或2"})
    audience_key: str = Field(default="all", max_length=32, sa_column_kwargs={"comment":"程序定义的应收费对象：all/boarding/class/treatment/student"})
    class_id: UUID | None = Field(default=None, foreign_key="edu_class.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"应收费的指定班级；仅class对象使用"})
    treatment_group_id: UUID | None = Field(default=None, foreign_key="edu_fee_treatment_group.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"应收费的特殊待遇名单；仅treatment对象使用"})
    student_id: UUID | None = Field(default=None, foreign_key="edu_student.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"应收费的指定学生；仅student对象使用；个人信息"})
    is_refundable: bool = bool_field("本项目是否允许退款；由AR收费项目承接", default=True)
    is_supplement: bool = bool_field("是否临时补充收费；独立出账事项", default=False)


class EduFeeYearTarget(SQLModel, table=True):
    __tablename__ = "edu_fee_year_target"
    id: UUID = id_field()
    org_id: UUID = org_field(index=False,ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
    __table_args__ = (
        CheckConstraint("num_nonnulls(grade_level,class_id,student_id)=1 AND (grade_level IS NULL OR grade_level BETWEEN 1 AND 3)",name="one_target"),
        Index("idx_edu_fee_year_target_project_version", "project_id", "version_id"),
        Index("idx_edu_fee_year_target_version_id", "version_id"),
        {"comment":"收费对象选择：一行为项目草稿或已确认执行阶段选择的一个年级、班级或学生；同类型多选。"})
    project_id: UUID = Field(foreign_key="edu_fee_year_project.id",ondelete="RESTRICT",sa_column_kwargs={"comment":"所属学年收费项目"})
    version_id: UUID | None = Field(default=None,foreign_key="edu_fee_year_version.id",ondelete="RESTRICT",sa_column_kwargs={"comment":"已确认执行阶段；空表示当前可编辑对象"})
    grade_level: int | None = Field(default=None,sa_column_kwargs={"comment":"本收费学年计价年级；1至3"})
    class_id: UUID | None = Field(default=None,foreign_key="edu_class.id",ondelete="RESTRICT",sa_column_kwargs={"comment":"收费班级；仅班级对象使用"})
    student_id: UUID | None = Field(default=None,foreign_key="edu_student.id",ondelete="RESTRICT",sa_column_kwargs={"comment":"收费学生；仅学生对象使用；个人信息"})
