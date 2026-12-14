from pydantic import BaseModel, Field
from uuid import UUID

from app.db.pagination import PageParams


class StudentWorkQuery(PageParams):
    keyword: str | None = Field(default=None, max_length=128)
    class_id: str | None = None
    status: str | None = None


class StudentWorkScore(BaseModel):
    score: float = Field(ge=0, le=100)
    comment: str = Field(min_length=1, max_length=2000)


class StudentWorkMobileQuery(StudentWorkQuery):
    student_id: str | None = None


class StudentWorkMobileCreate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    student_id: str
    instructor_id: str
    description: str = Field(min_length=1, max_length=5000)
    cover_file_id: UUID
    material_file_ids: list[UUID] = Field(default_factory=list, max_length=10)
