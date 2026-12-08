"""与单个学生画像版本一起保存的访谈提纲。"""

from pydantic import BaseModel, ConfigDict, Field

INTERVIEW_GUIDE_KIND = "interview_guide"


class GuideQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    focus: str = Field(min_length=1, max_length=40)
    question: str = Field(min_length=1, max_length=200)
    follow_up: str = Field(max_length=200)


class GuideContent(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    opening: str = Field(min_length=1, max_length=200)
    questions: list[GuideQuestion] = Field(min_length=4, max_length=8)
    closing: str = Field(min_length=1, max_length=200)
