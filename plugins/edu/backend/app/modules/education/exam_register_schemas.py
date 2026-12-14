from datetime import date
from decimal import Decimal
from uuid import UUID
from typing import Literal
from .grade_schemas import ScoreLevelRuleItem
from pydantic import BaseModel,Field,model_validator,field_validator

class SubjectWrite(BaseModel):
    subject_name: str = Field(min_length=1,max_length=128)
    sort_no: int = 0
    is_active: bool = True
    @field_validator('subject_name')
    @classmethod
    def name(cls,v):
        v=v.strip()
        if not v:raise ValueError('请填写科目名称')
        return v

class ExamLevelRulesWrite(BaseModel):
    version_no: int
    rules: list[ScoreLevelRuleItem] = Field(min_length=1,max_length=20)
    @model_validator(mode='after')
    def unique_levels(self):
        if len({r.level_code for r in self.rules})!=len(self.rules):raise ValueError('成绩等级不能重复')
        return self

class GradeSubjectsWrite(BaseModel):
    grade_level: int = Field(ge=1,le=3)
    subject_ids: list[UUID] = Field(min_length=1,max_length=30)
    @model_validator(mode='after')
    def unique_subjects(self):
        if len(set(self.subject_ids))!=len(self.subject_ids):raise ValueError('同一年级的考试科目不能重复')
        return self

class ArrangementWrite(BaseModel):
    version_no: int
    grade_subjects: list[GradeSubjectsWrite] = Field(min_length=1,max_length=3)
    confirm_removal: bool = False
    @model_validator(mode='after')
    def unique_grades(self):
        if len({r.grade_level for r in self.grade_subjects})!=len(self.grade_subjects):raise ValueError('考试年级不能重复')
        return self

class ExamWrite(BaseModel):
    term_id: UUID
    exam_name: str = Field(min_length=1,max_length=128)
    exam_type_code: str = Field(min_length=1,max_length=64)
    start_date: date
    end_date: date
    grade_subjects: list[GradeSubjectsWrite] = Field(min_length=1,max_length=3)
    version_no: int | None = None
    @model_validator(mode='after')
    def valid(self):
        self.exam_name=self.exam_name.strip()
        if not self.exam_name:raise ValueError('请填写考试名称')
        if self.end_date<self.start_date:raise ValueError('结束日期不能早于开始日期')
        if len({r.grade_level for r in self.grade_subjects})!=len(self.grade_subjects):raise ValueError('考试年级不能重复')
        return self

class ItemWrite(BaseModel):
    item_name: str = Field(min_length=1,max_length=128)
    full_score: Decimal = Field(gt=0,le=10000,decimal_places=2,allow_inf_nan=False)
    weight_ratio: Decimal = Field(gt=0,le=100,decimal_places=2,allow_inf_nan=False)

class ClassLevelRuleWrite(BaseModel):
    level_code: str = Field(min_length=1,max_length=64)
    level_label: str = Field(min_length=1,max_length=128)
    min_score: Decimal = Field(ge=0,le=10000,decimal_places=1,allow_inf_nan=False)
    max_score: Decimal = Field(ge=0,le=10000,decimal_places=1,allow_inf_nan=False)


class ConfigWrite(BaseModel):
    version_no: int
    full_score: Decimal = Field(default=Decimal('100'),gt=0,le=10000,decimal_places=1,allow_inf_nan=False)
    items: list[ItemWrite] = Field(min_length=1,max_length=20)
    reset_scores: bool = False
    level_rules: list[ClassLevelRuleWrite] | None = Field(default=None,min_length=1,max_length=20)
    @model_validator(mode='after')
    def valid(self):
        names=[i.item_name.strip() for i in self.items]
        if any(not n for n in names) or len(set(names))!=len(names):raise ValueError('评分项名称不能为空或重复')
        if sum((i.weight_ratio for i in self.items),Decimal(0))!=100:raise ValueError('各评分项占比合计必须为100%')
        for i,n in zip(self.items,names):i.item_name=n
        if self.level_rules is not None:
            rules=sorted(self.level_rules,key=lambda r:r.min_score)
            if len({r.level_code for r in rules})!=len(rules):raise ValueError('成绩等级不能重复')
            if rules[0].min_score!=0 or rules[-1].max_score!=self.full_score:raise ValueError('等级范围须从0分完整覆盖至科目满分')
            for index,rule in enumerate(rules):
                if rule.min_score>rule.max_score:raise ValueError('等级最低分不能大于最高分')
                if index and rule.min_score!=rules[index-1].max_score+Decimal('.1'):raise ValueError('等级范围须连续，不能重叠或遗漏分数（成绩精确到0.1分）')
        return self

class MarkWrite(BaseModel):
    can_use_in_portrait: bool | None = None
    mark_id: UUID
    is_absent: bool = False
    values: dict[UUID,Decimal | None] = Field(default_factory=dict)
    @field_validator('values')
    @classmethod
    def valid(cls,values):
        if any(v is not None and (not v.is_finite() or v<0 or v>10000) for v in values.values()):raise ValueError('分项得分必须为0至10000的有效数字')
        if any(v is not None and v!=v.quantize(Decimal('.01')) for v in values.values()):raise ValueError('分项得分最多保留两位小数')
        return values

class MarksWrite(BaseModel):
    version_no: int
    marks: list[MarkWrite] = Field(max_length=10000)
    reason: str = Field(default='录入成绩',min_length=1,max_length=1000)


class PortraitScopeWrite(BaseModel):
    version_no: int
    can_use_in_portrait: bool

class ReasonWrite(BaseModel):
    version_no: int
    reason: str = Field(min_length=1,max_length=1000)
    @field_validator('reason')
    @classmethod
    def valid(cls,v):
        if not v.strip():raise ValueError('请填写原因')
        return v.strip()

from app.framework.db.ids import uuid7

class FollowupWrite(BaseModel):
    request_key: UUID = Field(default_factory=uuid7)
    kind_key: Literal['makeup','retake']
    attempt_date: date
    score_value: Decimal = Field(ge=0,le=10000,decimal_places=2,allow_inf_nan=False)
    explanation: str = Field(min_length=1,max_length=1000)
    @field_validator('explanation')
    @classmethod
    def valid(cls,v):
        if not v.strip():raise ValueError('请填写说明')
        return v.strip()
