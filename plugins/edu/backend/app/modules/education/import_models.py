from __future__ import annotations

from pydantic import BaseModel, Field


class EducationImportError(BaseModel):
    row: int
    field: str | None = None
    message: str


class TeacherAccountImportResult(BaseModel):
    row: int
    teacher_no: str
    full_name: str
    status: str
    login_mobile: str | None = None
    initial_password: str | None = None


class EducationImportResult(BaseModel):
    entity: str
    rows: int = 0
    created: int = 0
    updated: int = 0
    failed: int = 0
    skipped: int = 0
    accounts_created: int = 0
    accounts_linked: int = 0
    accounts_existing: int = 0
    account_results: list[TeacherAccountImportResult] = Field(default_factory=list)
    errors: list[EducationImportError] = Field(default_factory=list)


__all__ = ["EducationImportError", "EducationImportResult"]
