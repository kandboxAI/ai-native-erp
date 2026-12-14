"""课程协作请求契约。"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SpaceSave(Input):
    name: str = Field(min_length=1, max_length=128)
    runner_user_id: UUID
    member_ids: set[UUID] = Field(min_length=1, max_length=30)


class ChatCreate(Input):
    title: str = Field(min_length=1, max_length=128)


class MessageSend(Input):
    command_no: UUID
    content: str = Field(min_length=1, max_length=6000)
    root_message_id: UUID | None = None
    requires_ai: bool = False
    wants_document: bool = False


class Lease(Input):
    lease_no: UUID


class RunnerFinish(Lease):
    result: Literal["completed", "failed", "cancelled"]
    answer: str = Field(default="", max_length=20000)
    candidate_file_id: UUID | None = None


class FeedbackSend(Input):
    command_no: UUID
    category_code: Literal["wrong_answer", "not_resolved", "outdated", "product_issue", "other"]
    description: str = Field(default="", max_length=4000)
