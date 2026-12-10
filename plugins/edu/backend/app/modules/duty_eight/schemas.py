from datetime import date as Date
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field, model_validator
from app.modules.class_log.schemas import Input

SLOTS = [
    dict(key="wake", seq=1, title="催促早起", time="06:30", start="06:15", end="06:50", place="学生寝室", desc="督促按时起床、洗漱、整理内务", mode="punch"),
    dict(key="exercise", seq=2, title="陪同跑操", time="07:00", start="06:50", end="07:25", place="操场", desc="组织集合，全程陪同，规范纪律", mode="punch"),
    dict(key="reading", seq=3, title="带领早读", time="08:00", start="07:50", end="08:25", place="教室", desc="管理早读秩序", mode="punch"),
    dict(key="rollcall", seq=4, title="上课清点人数", time="上下课", start="08:00", end="21:00", place="教室", desc="读取当天已确认的课堂考勤，草稿、跑操不计入", mode="biz", linkUrl="/pages/attendance/index", linkLabel="去登记考勤"),
    dict(key="nap", seq=5, title="管理午休", time="午休", start="12:00", end="14:10", place="教室", desc="组织午休，结束叫醒", mode="punch"),
    dict(key="study", seq=6, title="自习守堂", time="自习课", start="16:00", end="21:00", place="教室", desc="到班值守，维护自习秩序", mode="punch"),
    dict(key="dorm", seq=7, title="巡查晚就寝", time="21:30", start="21:20", end="22:40", place="宿舍", desc="读取当天查寝记录；工作日覆盖本班在住学生，周末仅覆盖已留宿学生；未归也计为已检查", mode="biz", linkUrl="/pages/dorm-check/index", linkLabel="去查寝"),
    dict(key="hygiene", seq=8, title="全域卫生检查", time="早 / 午 / 晚", start="07:40", end="18:00", place="指定公共区", desc="读取当天早、午、晚三次公共区卫生报备", mode="biz", linkUrl="/pages/hygiene/index", linkLabel="去卫生报备"),
]


class PunchSave(Input):
    class_id: UUID
    slot_key: Literal["wake", "exercise", "reading", "study", "nap"]
    photo_id: UUID = Field(description="现场照片：先经 /api/files 直传，提交文件 ID")
    remark: str = Field(default="", max_length=1000)


class BoardQuery(BaseModel):
    date: Date | None = None
    class_id: UUID | None = None
    keyword: str = Field(default="", max_length=128)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class ReviewTaskQuery(BaseModel):
    class_id: UUID | None = None
    task_id: UUID | None = None
    status_code: Literal["pending", "recorded", "explained", "exempt", "expired", "all"] = "pending"
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class ReviewTaskHandle(Input):
    action: Literal["recheck", "explain", "exempt"]
    note: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def require_note(self):
        if self.action != "recheck" and not self.note:
            raise ValueError("请填写核实说明或不适用原因")
        return self
