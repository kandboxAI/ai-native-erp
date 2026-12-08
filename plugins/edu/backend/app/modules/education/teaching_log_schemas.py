from datetime import date
from uuid import UUID
from pydantic import BaseModel,Field,model_validator
class TeachingLogContent(BaseModel):
    teaching_content:str=Field(min_length=1,max_length=5000)
    teaching_situation:str=Field(min_length=1,max_length=5000)
    expected_count:int=Field(ge=0,le=10000,strict=True)
    actual_count:int=Field(ge=0,le=10000,strict=True)
    leave_count:int=Field(ge=0,le=10000,strict=True)
    absent_count:int=Field(ge=0,le=10000,strict=True)
    leave_details:str=Field(default='',max_length=4000)
    absence_details:str=Field(default='',max_length=4000)
    classroom_incidents:str=Field(default='',max_length=4000)
    equipment_usage:str=Field(default='',max_length=4000)
    @model_validator(mode='after')
    def validate_content(self):
        if not self.teaching_content.strip() or not self.teaching_situation.strip():raise ValueError('请填写授课内容和授课情况')
        if self.expected_count!=self.actual_count+self.leave_count+self.absent_count:raise ValueError('应到人数必须等于实到、请假和缺勤人数之和')
        if self.leave_count and not self.leave_details.strip():raise ValueError('有请假学生时请填写请假情况')
        if self.absent_count and not self.absence_details.strip():raise ValueError('有缺勤学生时请填写缺勤情况')
        return self
class TeachingLogCreate(TeachingLogContent):
    teacher_id: UUID | None = None
    lesson_date:date
    lesson_key:str=Field(min_length=1,max_length=128)
class TeachingLogUpdate(TeachingLogContent):
    expected_version_no:int=Field(ge=1)
    change_reason:str=Field(min_length=1,max_length=2000)
    @model_validator(mode='after')
    def reason(self):
        if not self.change_reason.strip():raise ValueError('请填写修改原因')
        return self
