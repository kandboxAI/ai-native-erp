from uuid import UUID
from pydantic import Field
from app.modules.class_log.schemas import Input
from .dormitory_schemas import CheckMark


class MobileCheckSave(Input):
    room_id: UUID
    class_id: UUID | None = None
    duty_id: UUID | None = None
    check_id: UUID | None = None
    version: int | None = Field(default=None, ge=1)
    occupants: list[CheckMark] = Field(min_length=1, max_length=100)
    photo_id: UUID = Field(description="查寝照片：先经 /api/files 直传，提交文件 ID")
    remark: str = Field(default="", max_length=500)
