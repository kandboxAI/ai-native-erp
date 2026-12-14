"""新课次来源的关系基础；引用不等于完整冻结内容，真实批准写入归D3b。"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKeyConstraint, UniqueConstraint, column, func, text
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field, created_at_field, flex_form_field, id_field, org_field, updated_at_field,
)

# Register once for both async TenantSession and ordinary ORM sessions. The
# repository imports model classes lazily, after registry discovery completes.
from .schedule_write_guard_repository import install_guards

install_guards()


class EduScheduleApplicability(SQLModel, table=True):
    __tablename__ = "edu_sched_applicability"
    __table_args__ = (
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="valid_period"),
        CheckConstraint("term_end_date_snapshot >= term_start_date_snapshot", name="term_period"),
        ExcludeConstraint(
            (column("org_id"), "="), (column("term_id"), "="), (column("class_id"), "="),
            (func.daterange(column("valid_from"), column("valid_to"), "[)"), "&&"),
            name="ex_edu_sched_applicability_class_period", using="gist",
        ).ddl_if(dialect="postgresql"),
        {"comment": "课表适用对象：一行为同组织学期行政班的一段显式新流程范围；首版同班范围不得重叠。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    term_id: UUID = Field(foreign_key="edu_term.id", ondelete="RESTRICT", nullable=False,
                          sa_column_kwargs={"comment": "所属真实学期；与班级和组织一致"})
    class_id: UUID = Field(foreign_key="edu_class.id", ondelete="RESTRICT", index=True, nullable=False,
                           sa_column_kwargs={"comment": "适用真实行政班；不是适用对象自身ID"})
    class_major_id: UUID | None = Field(default=None, foreign_key="edu_class_major.id", ondelete="RESTRICT",
                                        sa_column_kwargs={"comment": "可选班级专业；必须属于本组织及本班"})
    term_start_date_snapshot: date = Field(nullable=False, sa_column_kwargs={"comment": "登记时学期开始日期；闭区间依据"})
    term_end_date_snapshot: date = Field(nullable=False, sa_column_kwargs={"comment": "登记时学期结束日期；闭区间依据"})
    valid_from: date = Field(nullable=False, sa_column_kwargs={"comment": "适用起日；含当日"})
    valid_to: date | None = Field(default=None, sa_column_kwargs={"comment": "适用止日；不含当日；空表示本学期内持续有效"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("登记人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user；本能力只读", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduSchedulePlanRevision(SQLModel, table=True):
    __tablename__ = "edu_sched_plan_revision"
    __table_args__ = (
        UniqueConstraint("plan_id"),
        CheckConstraint("version_no_snapshot > 0", name="positive_version"),
        CheckConstraint("term_end_date_snapshot >= term_start_date_snapshot", name="term_period"),
        {"comment": "课表内容修订引用：一行为一个plan唯一冻结内容的引用基础；本表不替代条目、作息和校历快照。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    plan_id: UUID = Field(foreign_key="edu_sched_plan.id", ondelete="RESTRICT", nullable=False,
                          sa_column_kwargs={"comment": "真实课表方案；内容变化必须新plan，不重用本修订"})
    term_id: UUID = Field(foreign_key="edu_term.id", ondelete="RESTRICT", nullable=False,
                          sa_column_kwargs={"comment": "冻结修订所属真实学期；与方案一致"})
    version_no_snapshot: int = Field(nullable=False, sa_column_kwargs={"comment": "冻结时方案版本号；正整数；不按当前最大版本推导"})
    term_start_date_snapshot: date = Field(nullable=False, sa_column_kwargs={"comment": "冻结时学期开始日期；含当日"})
    term_end_date_snapshot: date = Field(nullable=False, sa_column_kwargs={"comment": "冻结时学期结束日期；含当日"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("修订登记人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user；本能力只读", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduSchedulePlanApproval(SQLModel, table=True):
    __tablename__ = "edu_sched_plan_approval"
    __table_args__ = (
        UniqueConstraint("applicability_id", "plan_revision_id"),
        UniqueConstraint("id", "org_id", "applicability_id", "plan_revision_id",
                         name="uk_edu_sched_plan_approval_binding"),
        CheckConstraint("authorization_kind_key = 'initial_publication' OR submitted_by <> approved_by", name="different_reviewer",
            info={"compare_check": True, "check_sql_equivalents": (
                "(((authorization_kind_key)::text = 'initial_publication'::text) OR (submitted_by <> approved_by))",
                "((authorization_kind_key = 'initial_publication'::text) OR (submitted_by <> approved_by))",
                # PG pretty反射可省略括号；SQLAlchemy还会移除整式外层括号。
                "authorization_kind_key::text = 'initial_publication'::text OR submitted_by <> approved_by",
                "((authorization_kind_key)::text = 'initial_publication'::text) OR (submitted_by <> approved_by)",
                "(authorization_kind_key = 'initial_publication'::text) OR (submitted_by <> approved_by)",
            )}),
        {"comment": "课表授权依据：一行为适用对象对一个定稿修订的独立审批或首次发布授权；须核对实际发布或审批证据，不从旧状态生成。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    applicability_id: UUID = Field(foreign_key="edu_sched_applicability.id", ondelete="RESTRICT", nullable=False,
                                   sa_column_kwargs={"comment": "被批准真实适用对象；与修订同组织学期"})
    plan_revision_id: UUID = Field(foreign_key="edu_sched_plan_revision.id", ondelete="RESTRICT", index=True,
                                   nullable=False, sa_column_kwargs={"comment": "被批准的确切内容修订引用"})
    submitted_by: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT", nullable=False,
                               sa_column_kwargs={"comment": "真实提交动作人；引用sys_user；敏感：内部"})
    authorization_kind_key: str = Field(default="review", max_length=32, nullable=False,
        sa_column_kwargs={"server_default": text("'review'"), "comment": "程序标识review或initial_publication；独立审批或有整版首次发布证据的发布授权"})
    approved_by: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT", nullable=False,
                              sa_column_kwargs={"comment": "实际授权人；引用sys_user；独立审批不得自审，首次发布另核对发布证据；敏感：内部"})
    approved_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False,
                                  sa_column_kwargs={"comment": "实际授权时点；带时区；由authorization_kind_key区分独立审批或首次发布，不推造旧历史"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("依据登记人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user；本能力只读", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduSchedulePlanEffectivity(SQLModel, table=True):
    __tablename__ = "edu_sched_plan_effectivity"
    __table_args__ = (
        UniqueConstraint("approval_id"),
        ForeignKeyConstraint(
            ["approval_id", "org_id", "applicability_id", "plan_revision_id"],
            ["edu_sched_plan_approval.id", "edu_sched_plan_approval.org_id",
             "edu_sched_plan_approval.applicability_id", "edu_sched_plan_approval.plan_revision_id"],
            name="fk_edu_sched_plan_effectivity_approval_binding", ondelete="RESTRICT",
        ),
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="valid_period"),
        ExcludeConstraint(
            (column("applicability_id"), "="),
            (func.daterange(column("valid_from"), column("valid_to"), "[)"), "&&"),
            name="ex_edu_sched_plan_effectivity_period", using="gist",
            where=text("status_code = 'active'"),
        ).ddl_if(dialect="postgresql"),
        {"comment": "课表生效关系：一行为真实批准修订在适用对象内的一段生效期；不从published或current推导。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    applicability_id: UUID = Field(foreign_key="edu_sched_applicability.id", ondelete="RESTRICT", index=True,
                                   nullable=False, sa_column_kwargs={"comment": "适用对象；同对象生效区间不得重叠"})
    plan_revision_id: UUID = Field(foreign_key="edu_sched_plan_revision.id", ondelete="RESTRICT", index=True,
                                   nullable=False, sa_column_kwargs={"comment": "确切冻结修订引用；与批准依据一致"})
    approval_id: UUID = Field(foreign_key="edu_sched_plan_approval.id", ondelete="RESTRICT", nullable=False,
                              sa_column_kwargs={"comment": "真实批准依据；复合外键约束同组织适用及修订绑定"})
    valid_from: date = Field(nullable=False, sa_column_kwargs={"comment": "生效起日；含当日；在冻结学期及适用范围内"})
    valid_to: date | None = Field(default=None, sa_column_kwargs={"comment": "生效止日；不含当日；空表示本学期内持续有效"})
    status_code: str = Field(default="active", max_length=64, nullable=False,
        sa_column_kwargs={"server_default": text("'active'"), "comment": "字典 edu_sched_effectivity_status；提前撤回未来版本保留原区间及批准"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("生效登记人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user；本能力只读", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
