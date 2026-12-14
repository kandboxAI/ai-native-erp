"""家校回执及二次联系的接口契约。"""

from pydantic import BaseModel, Field, field_validator


class ContactResult(BaseModel):
    note: str = Field(min_length=1, max_length=2000)

    @field_validator("note")
    @classmethod
    def non_empty_note(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("请填写电话联系结果")
        return value.strip()
