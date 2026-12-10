from datetime import date
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.framework.datetime_local import local_now

LEAGUE_INTERVIEW = "团委谈心谈话"
INTERVIEW_TYPES = {"访谈", LEAGUE_INTERVIEW}
LOG_TYPES = ["访谈", LEAGUE_INTERVIEW, "催促缴费", "家访", "主题班会", "催促早起", "陪同跑操", "带领早读", "自习课守堂", "管理午休", "校园安全巡查", "寝室卫生检查", "违禁物品清查", "安全教育", "安全隐患排查", "其他"]
LogType = Literal["访谈", "团委谈心谈话", "催促缴费", "家访", "主题班会", "催促早起", "陪同跑操", "带领早读", "自习课守堂", "管理午休", "校园安全巡查", "寝室卫生检查", "违禁物品清查", "安全教育", "安全隐患排查", "其他"]
class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RecordingInput(Input):
    file_id: UUID
    duration_ms: int = Field(gt=0, le=3600000)

class InterviewSummaryEdit(Input):
    content: str = Field(min_length=1, max_length=10000)
    expected_version: int = Field(ge=1)


class LogSave(Input):
    can_use_in_portrait: bool | None = None
    todo_id: UUID | None = None
    class_id: UUID
    student_id: UUID | None = None
    date: date
    log_type: LogType
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(default="", max_length=10000)
    parent_summary: str = Field(default="", max_length=5000)
    parent_visible: bool = False
    photo_ids: list[UUID] = Field(default_factory=list, max_length=6, description="照片选填：先经 /api/files 直传，提交文件 ID")
    expected_version: int | None = Field(default=None, ge=1)
    recordings: list[RecordingInput] | None = Field(default=None, max_length=3)

    @model_validator(mode="after")
    def valid_date(self):
        if self.log_type in INTERVIEW_TYPES and self.student_id is None:
            raise ValueError("请选择访谈学生")
        if not self.expected_version and not self.content and not self.recordings:
            raise ValueError("请填写内容或上传访谈录音")
        if self.recordings and self.parent_visible and not self.parent_summary:
            raise ValueError("发布录音访谈时请单独填写家长可见摘要")
        if self.recordings and self.log_type not in INTERVIEW_TYPES:
            raise ValueError("录音仅支持访谈类型")
        if self.recordings and len({r.file_id for r in self.recordings}) != len(self.recordings):
            raise ValueError("录音不能重复提交")
        if self.date > local_now().date():
            raise ValueError("不能记录未来日期的班务日志")
        return self


class TranscriptSegmentInput(Input):
    id: UUID
    speaker_key: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    speaker_label: str = Field(min_length=1, max_length=64)
    speaker_role_key: Literal["", "student", "homeroom_teacher", "teacher", "guardian", "counselor", "school_staff"] = ""
    text: str = Field(min_length=1, max_length=10000)


class TranscriptReview(Input):
    expected_version: int = Field(ge=1)
    segments: list[TranscriptSegmentInput] = Field(min_length=1, max_length=10000)


class Publish(Input):
    parent_visible: bool
    parent_summary: str | None = Field(default=None, max_length=5000)
    expected_version: int = Field(ge=1)


class LogQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    keyword: str = Field(default="", max_length=128)
    class_id: UUID | None = None
    log_type: LogType | None = None
    date_from: date | None = None
    date_to: date | None = None
    include_todos: bool = False
    status_code: Literal["pending", "completed", "cancelled"] | None = None

    @model_validator(mode="after")
    def dates(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("开始日期不能晚于结束日期")
        return self


class PortraitUpdate(Input):
    summary_source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class SpeakerIdentityInput(Input):
    speaker_key: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    speaker_label: str = Field(min_length=1, max_length=64)
    speaker_role_key: Literal["student", "homeroom_teacher", "teacher", "guardian", "counselor", "school_staff"]


class SpeakerIdentities(Input):
    expected_version: int = Field(ge=1)
    speakers: list[SpeakerIdentityInput] = Field(min_length=1, max_length=20)
