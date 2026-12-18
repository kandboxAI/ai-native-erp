"""共享知识库协作的请求参数；身份与组织均来自服务器。"""

from datetime import datetime

from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from .schemas import RequestModel


class CollaborationBrowse(RequestModel):
    base_id: UUID | None = None
    before: UUID | None = None


class CollaborationCreate(RequestModel):
    base_id: UUID
    title: str | None = Field(default=None, min_length=1, max_length=128)
    command_no: UUID


class CollaborationRead(RequestModel):
    session_id: UUID
    before: int | None = Field(default=None, ge=1, le=2_147_483_647)
    after: int | None = Field(default=None, ge=0, le=2_147_483_647)

    @model_validator(mode="after")
    def one_direction(self):
        if self.before is not None and self.after is not None:
            raise ValueError("请选择一个消息翻页方向")
        return self


class CollaborationSend(RequestModel):
    session_id: UUID
    content: str = Field(min_length=1, max_length=6000)
    command_no: UUID


class CollaborationAuthor(RequestModel):
    session_id: UUID
    owner_auth_user_id: UUID
    tenant_id: UUID


class CollaborationAuthorRead(CollaborationAuthor):
    include_participants: bool = False


class CollaborationExport(CollaborationRead):
    format: Literal["zip", "markdown"] = "zip"
    include_content: bool = True


class CollaborationRun(CollaborationRead):
    action: Literal["start", "heartbeat", "stop", "status"] = "status"


class CollaborationSync(CollaborationSend, CollaborationAuthor):
    author: Literal["user", "assistant"]


class CollaborationTitle(CollaborationAuthor):
    title: str = Field(min_length=1, max_length=128)
    source_kind: Literal["fallback", "provider", "user"] = "provider"


class ModelCallUsage(RequestModel):
    call_no: UUID
    provider: str = Field(min_length=1, max_length=128)
    model: str = Field(min_length=1, max_length=256)
    turn_no: int = Field(ge=0, le=2147483647)
    step_no: int = Field(ge=0, le=2147483647)
    occurred_at: datetime
    outcome: Literal["message", "attempt", "interrupted"]
    duration_ms: int | None = Field(default=None, ge=0, le=2147483647)
    input_tokens: int | None = Field(default=None, ge=0, le=2147483647)
    output_tokens: int | None = Field(default=None, ge=0, le=2147483647)
    cache_read_tokens: int | None = Field(default=None, ge=0, le=2147483647)
    cache_write_tokens: int | None = Field(default=None, ge=0, le=2147483647)
    reasoning_tokens: int | None = Field(default=None, ge=0, le=2147483647)


class CollaborationUsage(CollaborationAuthor):
    command_no: UUID
    calls: list[ModelCallUsage] = Field(min_length=1, max_length=100)
