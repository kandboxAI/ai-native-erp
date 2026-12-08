from typing import Literal
from uuid import UUID
from pydantic import BaseModel,Field,model_validator

class Cell(BaseModel):
    column_no: int=Field(ge=1,le=160)
    source_course_path: str=Field(min_length=1,max_length=1000)
    course_id: UUID|None=None
    class_major_id: UUID|None=None
    target_scope_code: Literal['whole_class','major_group']|None=None
    weekly_periods: int=Field(ge=0,le=40)
    expected_student_count: int|None=Field(default=None,ge=0,le=10000)
    teacher_id: UUID|None=None

class ClassRow(BaseModel):
    row_no: int=Field(ge=1,le=2000)
    source_class_name: str=Field(min_length=1,max_length=128)
    class_id: UUID|None=None
    expected_student_count: int|None=Field(default=None,ge=0,le=10000)
    cells: list[Cell]=Field(max_length=160)

class MatrixBody(BaseModel):
    org_id: UUID|None=None
    term_id: UUID
    file_name: str=Field(default='开课安排表',max_length=255)
    sheet_name: str=Field(default='',max_length=128)
    file_digest: str=Field(default='',max_length=64)
    update_mode_key: Literal['merge','replace_imported']='merge'
    classes: list[ClassRow]=Field(min_length=1,max_length=500)
    sync_capabilities: bool=False
    expected_revision: str=Field(default='',max_length=64)
    @model_validator(mode='after')
    def size(self):
        if sum(len(r.cells) for r in self.classes)>5000:raise ValueError('一次最多5000个开课单元格')
        return self

class RoomBody(BaseModel):
    required_room_type_code: str|None=Field(default=None,max_length=64)
    room_ids: list[UUID]=Field(default_factory=list,max_length=500)


class ReversalBody(BaseModel):
    org_id: UUID|None=None
    expected_revision: str=Field(min_length=64,max_length=64)
