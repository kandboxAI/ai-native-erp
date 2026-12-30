"""银行导入只接受原件、行号和分类，正式确认另行提供账户和匹配决定。"""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Upload(Input):
    org_id: UUID | None = None
    request_no: UUID | None = None
    file_name: str | None = Field(default=None, min_length=1, max_length=255, pattern=r"^[^/\\\x00-\x1f]+\.[xX][lL][sS][xX]$")
    content_type: Literal["application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"] | None = None
    content_base64: str = Field(min_length=8, max_length=2796204)


class KnowledgeUpload(Input):
    org_id: UUID | None = None
    version_id: UUID
    request_no: UUID | None = None


class Change(Input):
    purpose: str | None = Field(default=None, max_length=64)
    row_no: int = Field(ge=1, strict=True)
    category_code: str = Field(min_length=1, max_length=64)


class Revision(Input):
    revision: int = Field(ge=1, strict=True)
    changes: list[Change] = Field(min_length=1, max_length=1000)


class Choice(Change):
    match: UUID | Literal["new"]


class Confirmation(Input):
    revision: int = Field(ge=1, strict=True)
    account_id: UUID | None = None
    account_name: str | None = Field(default=None, min_length=1, max_length=128)
    preview: str = Field(min_length=64, max_length=64)
    choices: list[Choice] = Field(max_length=1000)
    confirmed: StrictBool


class PurposeUpdate(Input):
    entry_ids: list[UUID] = Field(min_length=1, max_length=1000)
    purpose: str | None = Field(max_length=64)


class ProjectMatch(Input):
    target_id: UUID
    existing_id: UUID | None = None
    cost_name: str | None = Field(default=None, min_length=1, max_length=128)
    confirmed: StrictBool
