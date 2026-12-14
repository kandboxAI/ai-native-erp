"""以学年和学期为日期来源的收费录入协议。"""
from datetime import date
from decimal import Decimal,ROUND_HALF_UP
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field, model_validator, field_validator
from .fee_management_schemas import PlanWaiverRule,IssueDeferralRule

Money = Decimal

class YearSchemeCreate(BaseModel):
    org_id: UUID
    academic_year_id: UUID
    scheme_name: str = Field(min_length=1,max_length=128)
    copy_from_id: UUID | None = None

    @field_validator('scheme_name')
    @classmethod
    def name(cls,value):
        if not value.strip():raise ValueError('请填写学年收费安排名称')
        return value.strip()


class YearPrice(BaseModel):
    scope_type_key: Literal['all','grade','major','grade_major','class','treatment','student'] = 'all'
    grade_level: int | None = Field(default=None, ge=1,le=3)
    cohort: int | None = Field(default=None,ge=1900,le=2200)
    major_id: UUID | None = None
    class_id: UUID | None = None
    treatment_group_id: UUID | None = None
    student_id: UUID | None = None
    amount: Money = Field(ge=0,max_digits=18,decimal_places=2)
    second_amount: Money | None = Field(default=None,ge=0,max_digits=18,decimal_places=2)
    first_installment: Money | None = Field(default=None,ge=0,max_digits=18,decimal_places=2)

    @model_validator(mode='after')
    def scope(self):
        required = {'all':set(),'grade':{'grade_level'},'major':{'major_id'},'grade_major':{'grade_level','major_id'},
            'class':{'class_id'},'treatment':{'treatment_group_id'},'student':{'student_id'}}[self.scope_type_key]
        present = {key for key in ['grade_level','major_id','class_id','treatment_group_id','student_id'] if getattr(self,key) is not None}
        if required != present:
            raise ValueError('价格适用范围与填写对象不一致，请按所选范围填写')
        if self.first_installment is not None and self.first_installment > self.amount:
            raise ValueError('第一期金额不能超过全年总额')
        return self

class YearConcession(BaseModel):
    audience_key: Literal['work_study','day','boarding','treatment']
    treatment_group_id: UUID | None = None
    method_key: Literal['amount','percent','full']
    value: Money = Field(default=Decimal('0'),ge=0,max_digits=18,decimal_places=2)
    reason: str = Field(min_length=1,max_length=500)

    @model_validator(mode='after')
    def concession(self):
        PlanWaiverRule(fee_item_id=UUID(int=0),**self.model_dump())
        return self

class YearProjectSave(BaseModel):
    expected_revision: int = Field(ge=1)
    project_name: str = Field(min_length=1,max_length=128)
    item_type_code: Literal['tuition','accommodation','textbook','agency','meal','living','deposit','other']
    collection_method_key: Literal['academic_year','term','month','split','once']
    collect_term_no: int = Field(default=1,ge=1,le=2)
    audience_key: Literal['all','boarding','grade','class','treatment','student'] = 'all'
    class_id: UUID | None = None
    treatment_group_id: UUID | None = None
    student_id: UUID | None = None
    grade_levels: list[int] = Field(default_factory=list,max_length=3)
    class_ids: list[UUID] = Field(default_factory=list,max_length=5000)
    student_ids: list[UUID] = Field(default_factory=list,max_length=5000)
    is_refundable: bool = True
    is_supplement: bool = False
    is_active: bool = True
    prices: list[YearPrice] = Field(min_length=1,max_length=200)
    concessions: list[YearConcession] = Field(default_factory=list,max_length=100)

    @model_validator(mode='after')
    def project(self):
        # 单选旧请求转成多选，兼容原页面；持久化只保留规范化对象关系。
        for old,new in [('class_id','class_ids'),('student_id','student_ids')]:
            value=getattr(self,old)
            if value is not None:
                if getattr(self,new) and getattr(self,new)!=[value]:raise ValueError('新旧收费对象不一致')
                setattr(self,new,[value]);setattr(self,old,None)
        for key in ['grade_levels','class_ids','student_ids']:
            values=getattr(self,key)
            if len(values)!=len(set(values)):raise ValueError('收费对象不能重复选择')
        if any(v not in (1,2,3) for v in self.grade_levels):raise ValueError('年级只支持1、2、3')
        required={'grade':'grade_levels','class':'class_ids','student':'student_ids','treatment':'treatment_group_id'}.get(self.audience_key)
        present={key for key in ['grade_levels','class_ids','student_ids','treatment_group_id'] if getattr(self,key)}
        if present!=({required} if required else set()):raise ValueError('请按所选收费对象选择年级、班级、学生或待遇名单，至少选择一项')
        if not self.project_name.strip():
            raise ValueError('请填写收费项目名称')
        if self.is_supplement != (self.collection_method_key == 'once'):
            raise ValueError('补充收费使用一次性收取，常规收费请选择学年、学期、月或分学期收取')
        if self.collection_method_key == 'split':
            for price in self.prices:
                if price.first_installment is None:price.first_installment=(price.amount/Decimal(2)).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
        keys=[(p.scope_type_key,p.grade_level,p.major_id,p.class_id,p.treatment_group_id,p.student_id,p.cohort) for p in self.prices]
        if len(keys)!=len(set(keys)):
            raise ValueError('同一适用范围不能重复设置价格')
        groups=[(p.audience_key,p.treatment_group_id) for p in self.concessions]
        if len(groups)!=len(set(groups)):
            raise ValueError('同一减免对象不能重复设置')
        return self

class YearConfirm(BaseModel):
    preview_hash: str | None = Field(default=None,pattern=r"^[0-9a-f]{64}$")
    expected_revision: int = Field(ge=1)
    project_id: UUID | None = None
    apply_period_key: str | None = Field(default=None,max_length=64)
    only_new_students: bool = False
    is_preview: bool = True

class YearIssue(BaseModel):
    deferrals: list[IssueDeferralRule] = Field(default_factory=list,max_length=100)
    preview_hash: str | None = Field(default=None,pattern=r"^[0-9a-f]{64}$")
    period_key: str = Field(min_length=1,max_length=64)
    bill_date: date
    due_date: date
    is_preview: bool = True

    @model_validator(mode='after')
    def dates(self):
        if self.due_date < self.bill_date:
            raise ValueError('缴费截止日不能早于账单日期')
        if any(rule.deferred_until<self.due_date for rule in self.deferrals):raise ValueError('缓缴截止日不能早于本次缴费截止日')
        keys=[(r.audience_key,r.treatment_group_id) for r in self.deferrals]
        if len(keys)!=len(set(keys)):raise ValueError('同一缓缴对象不能重复设置')
        return self
