import asyncio
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, Response
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth.dependencies import get_current_user
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.modules.education import student_digital_resume_api as api
from app.modules.education import student_digital_resume_archive as archive
from app.modules.education import student_digital_resume_service as service
from app.modules.education import student_digital_resume_video as video
from app.modules.education.student_digital_resume_schemas import (
    EvidenceCreate,
    EvidenceReview,
    EvidenceUpdate,
    ResumeConsentUpdate,
    ResumeGenerationRequest,
    VideoResumeGenerationRequest,
)


def actor(
    *,
    email: str | None,
    party_id=None,
    org_id=None,
    permissions: list[str] | None = None,
):
    return AuthenticatedUser(
        auth_user_id=uuid4(),
        tenant_id=uuid4(),
        tenant_no="unit",
        tenant_schema="t_unit",
        user_id=uuid4(),
        party_id=party_id,
        org_id=org_id or uuid4(),
        email=email,
        permissions=permissions or [],
    )


def test_self_service_rejects_account_without_student_identity():
    user = actor(email="student@example.com")

    with pytest.raises(AppException) as error:
        asyncio.run(service._self_student(object(), user))

    assert error.value.status_code == 403


def test_self_service_resolves_student_by_party_and_org_not_demo_email():
    student = SimpleNamespace(id=uuid4(), party_id=uuid4(), org_id=uuid4())
    user = actor(
        email="another@student.example",
        party_id=student.party_id,
        org_id=student.org_id,
    )

    class ScalarResult:
        def all(self):
            return [student]

    class QueryResult:
        def scalars(self):
            return ScalarResult()

    class Session:
        async def exec(self, _statement):
            return QueryResult()

    assert asyncio.run(service._self_student(Session(), user)) is student


def test_self_service_rejects_ambiguous_student_binding():
    class ScalarResult:
        def all(self):
            return [
                SimpleNamespace(id=uuid4()),
                SimpleNamespace(id=uuid4()),
            ]

    class QueryResult:
        def scalars(self):
            return ScalarResult()

    class Session:
        async def exec(self, _statement):
            return QueryResult()

    with pytest.raises(AppException) as error:
        asyncio.run(
            service._self_student(
                Session(),
                actor(email="student@example.com", party_id=uuid4()),
            )
        )

    assert error.value.status_code == 403


def test_student_project_creation_skips_teacher_review(monkeypatch):
    student = SimpleNamespace(id=uuid4(), org_id=uuid4())
    added = []

    class EvidenceRecord:
        def __init__(self, **values):
            self.__dict__.update(values)
            self.id = uuid4()

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        def begin(self):
            return self

        def add(self, row):
            added.append(row)

        async def flush(self):
            return None

    session = Session()

    async def get_student(_session, _user):
        return student

    async def get_files(*_args, **_kwargs):
        return {}

    monkeypatch.setattr(service, "get_session_context", lambda: session)
    monkeypatch.setattr(service, "_self_student", get_student)
    monkeypatch.setattr(service, "EduStudentDigitalEvidence", EvidenceRecord)
    monkeypatch.setattr(service.file_service, "items_for_business", get_files)

    result = asyncio.run(
        service.create_evidence(
            EvidenceCreate(
                evidence_type_code="project",
                title="学生项目",
                summary="项目内容",
                contribution="本人贡献",
                result="项目成果",
                activity_start_date="2026-01-01",
                activity_end_date="2026-02-01",
                participants=["学生本人"],
                capability_tags=["项目实践"],
                evidence_links=["https://example.com/project"],
            ),
            actor(email="student@example.com"),
        )
    )

    evidence = next(row for row in added if isinstance(row, EvidenceRecord))
    audit = next(row for row in added if getattr(row, "action_code", None))
    assert result["status"] == "self_attested"
    assert evidence.status_code == "self_attested"
    assert audit.action_code == "create_self_attested_project"


@pytest.mark.parametrize("previous_status", ["draft", "returned"])
def test_submitting_existing_student_project_keeps_it_out_of_review(
    monkeypatch, previous_status
):
    student = SimpleNamespace(id=uuid4(), org_id=uuid4())
    row = SimpleNamespace(
        id=uuid4(),
        student_id=student.id,
        org_id=student.org_id,
        deleted_at=None,
        evidence_type_code="project",
        status_code=previous_status,
        title="学生项目",
        submitted_at=date(2026, 1, 1),
        reviewed_at=date(2026, 1, 2),
        reviewed_by=uuid4(),
        reviewer_name_snapshot="教师",
        review_note="请补充",
        updated_by=None,
    )

    class ScalarResult:
        def one_or_none(self):
            return row

    class QueryResult:
        def scalars(self):
            return ScalarResult()

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        def begin(self):
            return self

        async def exec(self, _statement):
            return QueryResult()

        def add(self, _row):
            return None

    async def get_student(_session, _user):
        return student

    monkeypatch.setattr(service, "get_session_context", Session)
    monkeypatch.setattr(service, "_self_student", get_student)
    monkeypatch.setattr(service, "_audit", lambda *_args, **_kwargs: None)

    result = asyncio.run(
        service.submit_evidence(
            row.id,
            actor(email="student@example.com"),
        )
    )

    assert result["status"] == "self_attested"
    assert row.status_code == "self_attested"
    assert row.submitted_at is None
    assert row.reviewed_at is None
    assert row.reviewed_by is None
    assert row.reviewer_name_snapshot is None
    assert row.review_note is None


@pytest.mark.parametrize("previous_status", ["approved", "draft", "returned"])
def test_editing_existing_project_does_not_send_it_back_for_review(
    monkeypatch, previous_status
):
    student = SimpleNamespace(id=uuid4(), org_id=uuid4())
    row = SimpleNamespace(
        id=uuid4(),
        student_id=student.id,
        org_id=student.org_id,
        deleted_at=None,
        evidence_type_code="project",
        status_code=previous_status,
        activity_start_date=date(2026, 1, 1),
        activity_end_date=date(2026, 1, 2),
        submitted_at=date(2026, 1, 1),
        reviewed_at=date(2026, 1, 2),
        reviewed_by=uuid4(),
        reviewer_name_snapshot="教师",
        review_note="请补充",
        updated_by=None,
    )

    class ScalarResult:
        def __init__(self, value):
            self.value = value

        def one_or_none(self):
            return self.value

        def all(self):
            return []

    class QueryResult:
        def __init__(self, value):
            self.value = value

        def scalars(self):
            return ScalarResult(self.value)

    class Session:
        calls = 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        def begin(self):
            return self

        async def exec(self, _statement):
            self.calls += 1
            return QueryResult(row if self.calls == 1 else None)

        def add(self, _row):
            return None

    session = Session()

    async def get_student(_session, _user):
        return student

    monkeypatch.setattr(service, "get_session_context", lambda: session)
    monkeypatch.setattr(service, "_self_student", get_student)
    monkeypatch.setattr(service, "_audit", lambda *_args, **_kwargs: None)

    result = asyncio.run(
        service.update_evidence(
            row.id,
            {"title": "修改后的项目"},
            actor(email="student@example.com"),
        )
    )

    assert result["status"] == "self_attested"
    assert row.status_code == "self_attested"
    assert row.submitted_at is None
    assert row.reviewed_at is None
    assert row.reviewed_by is None
    assert row.reviewer_name_snapshot is None
    assert row.review_note is None


def test_self_attested_student_project_can_be_authorized_for_application(monkeypatch):
    student = SimpleNamespace(id=uuid4(), org_id=uuid4(), party_id=uuid4())
    source_id = uuid4()
    user = actor(
        email="student@example.com",
        party_id=student.party_id,
        org_id=student.org_id,
        permissions=[service.PERM_MOBILE],
    )
    calls = 0
    added = []

    class ScalarResult:
        def all(self):
            return [student]

        def one_or_none(self):
            return None

    class QueryResult:
        def scalars(self):
            return ScalarResult()

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        def begin(self):
            return self

        async def exec(self, _statement):
            nonlocal calls
            calls += 1
            return QueryResult()

        def add(self, _row):
            added.append(_row)

    async def items(_session, _student):
        return [
            {
                "sourceType": "project",
                "sourceId": str(source_id),
                "evidenceId": str(source_id),
                "status": "self_attested",
                "resumeEligible": True,
                "eventComplete": True,
                "title": "学生项目",
            }
        ]

    monkeypatch.setattr(service, "get_session_context", Session)
    monkeypatch.setattr(service, "_items", items)

    result = asyncio.run(
        service.set_consent(
            ResumeConsentUpdate(
                source_type_code="project",
                source_id=source_id,
                purpose_code="application",
                is_granted=True,
            ),
            user,
        )
    )

    assert result["isGranted"] is True
    assert calls == 2
    consents = [row for row in added if getattr(row, "purpose_code", None)]
    assert len(consents) == 1
    assert consents[0].purpose_code == "application"
    assert consents[0].is_granted is True


def test_application_candidate_allows_self_attested_projects_only():
    self_attested_project = {
        "evidenceId": "project-id",
        "eventComplete": True,
        "status": "self_attested",
        "sourceType": "project",
    }
    self_attested_growth = {
        **self_attested_project,
        "sourceType": "growth",
    }
    pending_project = {**self_attested_project, "status": "pending"}

    assert service._is_application_candidate(self_attested_project)
    assert not service._is_application_candidate(self_attested_growth)
    assert not service._is_application_candidate(pending_project)


@pytest.mark.parametrize(
    ("source_type", "verified", "has_evidence", "source_record", "ai_generated", "expected"),
    [
        ("certificate", True, True, True, False, ("A", "高可信")),
        ("skill", True, True, True, False, ("A", "高可信")),
        ("project", True, True, False, False, ("B", "较高可信")),
        ("honor", True, True, True, False, ("B", "较高可信")),
        ("project", False, True, False, False, ("C", "待核验")),
        ("project", False, False, False, True, ("D", "仅作探索线索")),
        ("project", False, False, False, False, (None, "待补证")),
    ],
)
def test_evidence_rating_follows_evidence_strength(
    source_type, verified, has_evidence, source_record, ai_generated, expected
):
    assert service._evidence_rating(
        source_type,
        verified=verified,
        has_original_evidence=has_evidence,
        source_record=source_record,
        ai_generated=ai_generated,
    ) == expected


def test_review_requires_assigned_teacher_even_with_review_permission(monkeypatch):
    user = actor(email="teacher@example.com", party_id=uuid4(), permissions=[service.PERM_REVIEW])
    monkeypatch.setattr(service, "_is_assigned_teacher", lambda *_args: _false())

    async def run():
        return await service._require_assigned_teacher(object(), object(), user)

    with pytest.raises(AppException) as error:
        asyncio.run(run())

    assert error.value.status_code == 403


def test_review_queue_includes_student_resume_consents(monkeypatch):
    student = SimpleNamespace(id=uuid4())
    requested_student_id = uuid4()
    items = [
        {"id": "pending", "status": "pending", "consentGranted": False},
        {"id": "self-attested", "status": "self_attested", "consentGranted": False},
        {"id": "authorized", "status": "verified", "consentGranted": True},
    ]

    class SessionContext:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

    async def get_student(_session, student_id):
        assert student_id == requested_student_id
        return student

    async def authorize_teacher(_session, _student, _user):
        return None

    async def get_items(_session, _student):
        return items

    async def get_student_summary(_session, _student):
        return {"id": str(student.id)}

    async def get_audit_items(_session, _student):
        return []

    monkeypatch.setattr(service, "get_session_context", SessionContext)
    monkeypatch.setattr(service, "_student_by_id", get_student)
    monkeypatch.setattr(service, "_require_assigned_teacher", authorize_teacher)
    monkeypatch.setattr(service, "_items", get_items)
    monkeypatch.setattr(service, "_student_summary", get_student_summary)
    monkeypatch.setattr(service, "_audit_items", get_audit_items)

    result = asyncio.run(
        service.review_queue(
            requested_student_id,
            actor(email="teacher@example.com", party_id=uuid4(), permissions=[service.PERM_REVIEW])
        )
    )

    assert result["records"] == items
    assert result["records"][2]["consentGranted"] is True
    assert result["items"] == [items[0]]


async def _false():
    return False


def test_evidence_and_review_payloads_reject_blank_required_text():
    with pytest.raises(ValidationError):
        EvidenceCreate(
            evidence_type_code="project",
            title="  ",
            summary="description",
            contribution="contribution",
            activity_start_date="2026-01-01",
            activity_end_date="2026-01-03",
        )

    with pytest.raises(ValidationError):
        EvidenceReview(decision="return", feedback="  ")

    evidence = EvidenceCreate(
        evidence_type_code="project",
        title="项目",
        summary="项目说明",
        contribution="本人贡献",
        activity_start_date="2026-01-01",
        activity_end_date="2026-03-01",
        participants=[" 学生本人 ", "指导教师"],
        capability_tags=["视频制作", " 内容策划 "],
        evidence_links=[" https://example.com/project "],
    )
    assert evidence.evidence_links == ["https://example.com/project"]
    assert evidence.participants == ["学生本人", "指导教师"]
    assert evidence.capability_tags == ["视频制作", "内容策划"]

    with pytest.raises(ValidationError):
        EvidenceCreate(
            evidence_type_code="project",
            title="项目",
            summary="项目说明",
            contribution="本人贡献",
            activity_start_date="2026-01-01",
            activity_end_date="2026-03-01",
            participants=["学生本人"],
            capability_tags=["视频制作"],
            student_task="不再收集",
            action_process="不再收集",
        )

    updated = EvidenceUpdate(evidence_links=["http://example.com/evidence"])
    assert updated.evidence_links == ["http://example.com/evidence"]

    with pytest.raises(ValidationError, match="结束日期不能早于开始日期"):
        EvidenceUpdate(
            activity_start_date="2026-03-01",
            activity_end_date="2026-01-01",
        )

    with pytest.raises(ValidationError):
        EvidenceCreate(
            evidence_type_code="project",
            title="项目",
            summary="项目说明",
            contribution="本人贡献",
            activity_start_date="2026-01-01",
            activity_end_date="2026-01-01",
            evidence_links=["javascript:alert(1)"],
        )

    with pytest.raises(ValidationError):
        EvidenceUpdate(evidence_links=["https://example.com:invalid/project"])

    with pytest.raises(ValidationError):
        EvidenceCreate(
            evidence_type_code="project",
            title="项目",
            summary="项目说明",
            contribution="本人贡献",
            activity_start_date="2026-01-01",
            activity_end_date="2026-01-01",
            participants=["  "],
            capability_tags=["能力"],
        )

    with pytest.raises(ValidationError):
        EvidenceCreate(
            evidence_type_code="project",
            title="项目",
            summary="项目说明",
            contribution="本人贡献",
            activity_start_date="2026-01-01",
            activity_end_date="2026-01-01",
            evidence_links=[f"https://example.com/{index}" for index in range(11)],
        )

    with pytest.raises(ValidationError, match="结束日期不能早于开始日期"):
        EvidenceCreate(
            evidence_type_code="project",
            title="项目",
            summary="项目说明",
            contribution="本人贡献",
            activity_start_date="2026-03-01",
            activity_end_date="2026-01-01",
            participants=["学生本人"],
            capability_tags=["能力"],
            evidence_links=["https://example.com/project"],
        )

def test_auto_archive_only_analyzes_completed_project_related_turns():
    project_run = SimpleNamespace(
        status="completed",
        finish_reason="completed",
        question="我完成了一个校园项目",
        answer="项目作品已经实现",
    )
    ordinary_run = SimpleNamespace(
        status="completed",
        finish_reason="completed",
        question="天气怎么样",
        answer="今天有阳光",
    )
    in_progress_run = SimpleNamespace(
        status="running",
        finish_reason=None,
        question="我完成了一个校园项目",
        answer="",
    )

    assert archive.should_auto_analyze(project_run)
    assert not archive.should_auto_analyze(ordinary_run)
    assert not archive.should_auto_analyze(in_progress_run)


def test_missing_project_period_stays_blank_in_archive_draft():
    candidate = archive.ArchiveCandidate(
        is_project_candidate=True,
        title="项目",
        summary="完成的项目作品",
        contribution="学生实现了核心功能",
    )

    payload = archive._candidate_payload(candidate, uuid4())

    assert payload["activity_start_date"] is None
    assert payload["activity_end_date"] is None


def test_archive_candidate_parser_accepts_json_code_fences():
    candidate = archive._parse_archive_candidate(
        '```json\n{"is_project_candidate":true,"title":"校园导航","summary":"完成导航作品",'
        '"contribution":"学生实现了路线规划"}\n```',
    )

    assert candidate.title == "校园导航"
    assert candidate.contribution == "学生实现了路线规划"


def test_archive_candidate_parser_accepts_explanatory_text_around_json():
    candidate = archive._parse_archive_candidate(
        '整理结果：{"is_project_candidate":true,"title":"校园导航","summary":"完成导航作品",'
        '"contribution":"学生实现了路线规划"} 请核对草稿。',
    )

    assert candidate.title == "校园导航"


def test_archive_candidate_request_disables_thinking_and_respects_gateway_token_limit(monkeypatch):
    user = actor(email="student@example.com", party_id=uuid4())
    request_payload = {}
    candidate_text = (
        '{"is_project_candidate":true,"title":"校园导航","summary":"完成导航作品",'
        '"contribution":"学生实现了路线规划"}'
    )

    class Response:
        status_code = 200

        def json(self):
            return {
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": candidate_text}],
            }

    class Client:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, _url, *, headers, json):
            assert headers["x-api-key"] == "test-credential"
            request_payload.update(json)
            return Response()

    async def issue_credential(*_args):
        return SimpleNamespace(access_token="test-credential")

    async def revoke_credential(_token):
        return None

    monkeypatch.setattr(archive, "get_settings", lambda: SimpleNamespace(
        server_assistant_api_url="http://127.0.0.1:8000",
        server_assistant_model="deepseek-flash",
        llm_gateway_max_output_tokens=4096,
    ))
    monkeypatch.setattr(archive.httpx, "AsyncClient", Client)
    monkeypatch.setattr(archive.gateway_service, "issue_credential", issue_credential)
    monkeypatch.setattr(archive.gateway_repository, "revoke_credential", revoke_credential)

    candidate = asyncio.run(archive._extract_candidate(user, [
        SimpleNamespace(question="我完成了校园导航项目", answer="学生实现了路线规划"),
    ]))

    assert request_payload["thinking"] == {"type": "disabled"}
    assert request_payload["max_tokens"] == 4096
    assert candidate.title == "校园导航"


def test_project_period_is_preserved_in_archive_draft_and_displayed_as_a_range():
    candidate = archive.ArchiveCandidate(
        is_project_candidate=True,
        title="食品短视频",
        summary="完成食品短视频制作",
        contribution="学生负责剪辑",
        activity_start_date=date(2026, 3, 1),
        activity_end_date=date(2026, 5, 1),
    )

    payload = archive._candidate_payload(candidate, uuid4())

    assert payload["activity_start_date"] == date(2026, 3, 1)
    assert payload["activity_end_date"] == date(2026, 5, 1)
    assert service._activity_period_text(
        payload["activity_start_date"],
        payload["activity_end_date"],
    ) == "2026-03-01 – 2026-05-01"


def test_archive_preview_accepts_linked_non_demo_student(monkeypatch):
    user = actor(
        email="other@student.example",
        party_id=uuid4(),
        permissions=[service.PERM_MOBILE],
    )
    student = SimpleNamespace(id=uuid4(), org_id=user.org_id)
    run = SimpleNamespace(
        run_id=uuid4(),
        session_id=uuid4(),
        status="completed",
        finish_reason="completed",
        question="项目已经完成",
        answer="完成调查报告",
    )

    class SessionContext:
        async def __aenter__(self):
            return SimpleNamespace()

        async def __aexit__(self, *_args):
            return False

    async def linked_student(*_args):
        return student

    async def selected_runs(*_args):
        return [run]

    async def extract(*_args):
        return archive.ArchiveCandidate(
            is_project_candidate=True,
            title="午休调查报告",
            summary="完成了调查报告",
            contribution="学生整理调查结果",
        )

    monkeypatch.setattr(archive, "get_session_context", SessionContext)
    monkeypatch.setattr(archive, "_self_student", linked_student)
    monkeypatch.setattr(archive, "_selected_runs", selected_runs)
    monkeypatch.setattr(archive, "_extract_candidate", extract)

    result = asyncio.run(archive.preview_session_archive(run.session_id, user))

    assert result["title"] == "午休调查报告"
    assert result["confirmation_required"] is True


def test_desktop_archive_routes_require_student_permission_and_forward_payloads(monkeypatch):
    session_ref = "dsh-session-1"
    user = actor(
        email="other@student.example",
        party_id=uuid4(),
        permissions=[service.PERM_MOBILE],
    )
    saved_settings = []
    saved_runs = []

    async def setting(ref, current_user, enabled=None):
        assert ref == session_ref and current_user == user and enabled is True
        saved_settings.append(enabled)
        return {"session_ref": ref, "enabled": enabled}

    async def save_run(ref, turn_ref, question, answer, current_user, context=()):
        assert current_user == user
        saved_runs.append((
            ref, turn_ref, question, answer,
            [(item.question, item.answer) for item in context],
        ))
        return {"archive_status": "candidate_created"}

    monkeypatch.setattr(api, "desktop_archive_setting", setting)
    monkeypatch.setattr(api, "save_desktop_archive_run", save_run)
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[get_current_user] = lambda: actor(
        email="other@student.example",
        party_id=uuid4(),
    )
    with TestClient(app) as client:
        assert client.post(
            "/student-digital-resume/desktop/archive-setting",
            json={"session_ref": session_ref, "enabled": True},
        ).status_code == 403

    app.dependency_overrides[get_current_user] = lambda: user
    with TestClient(app) as client:
        setting_response = client.post(
            "/student-digital-resume/desktop/archive-setting",
            json={"session_ref": session_ref, "enabled": True},
        )
        run_response = client.post(
            "/student-digital-resume/desktop/archive-run",
            json={
                "session_ref": session_ref,
                "turn_ref": "turn-3",
                "question": "我完成了项目，帮我归档到数字分身",
                "answer": "",
                "context": [{"question": "我设计了项目原型", "answer": "已经完成第一版"}],
            },
        )

    assert setting_response.json()["data"]["enabled"] is True
    assert run_response.json()["data"]["archive_status"] == "candidate_created"
    assert saved_settings == [True]
    assert saved_runs == [(
        session_ref,
        "turn-3",
        "我完成了项目，帮我归档到数字分身",
        "",
        [("我设计了项目原型", "已经完成第一版")],
    )]


def test_desktop_archive_run_does_not_extract_without_opt_in(monkeypatch):
    user = actor(
        email="other@student.example",
        party_id=uuid4(),
        permissions=[service.PERM_MOBILE],
    )

    async def eligible_student(_user):
        return SimpleNamespace(id=uuid4(), org_id=uuid4())

    class Redis:
        async def get(self, _key):
            return None

    async def unexpected_extract(*_args):
        raise AssertionError("an opted-out desktop turn must not be sent for extraction")

    monkeypatch.setattr(archive, "_require_desktop_archive_student", eligible_student)
    monkeypatch.setattr(archive, "get_redis", lambda: Redis())
    monkeypatch.setattr(archive, "_extract_candidate", unexpected_extract)

    result = asyncio.run(archive.save_desktop_archive_run(
        "desktop-session", "turn-1", "我完成了一个项目", "作品已经完成", user,
    ))

    assert result == {"archive_status": "not_requested"}


def test_desktop_archive_rejects_empty_answer_without_explicit_request(monkeypatch):
    user = actor(
        email="other@student.example",
        party_id=uuid4(),
        permissions=[service.PERM_MOBILE],
    )

    async def eligible_student(_user):
        return SimpleNamespace(id=uuid4(), org_id=uuid4())

    monkeypatch.setattr(archive, "_require_desktop_archive_student", eligible_student)

    with pytest.raises(AppException) as error:
        asyncio.run(archive.save_desktop_archive_run(
            "desktop-session", "turn-1", "我完成了一个项目", "", user,
        ))

    assert error.value.status_code == 400


def test_desktop_archive_explicit_request_uses_recent_context_without_opt_in(monkeypatch):
    user = actor(
        email="other@student.example",
        party_id=uuid4(),
        permissions=[service.PERM_MOBILE],
    )
    student = SimpleNamespace(id=uuid4(), org_id=uuid4())
    added = []

    class AsyncContext:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

    class Session:
        def begin(self):
            return AsyncContext()

        async def exec(self, _statement):
            return SimpleNamespace(first=lambda: None)

        def add(self, value):
            added.append(value)

        async def flush(self):
            return None

    class SessionContext:
        async def __aenter__(self):
            return Session()

        async def __aexit__(self, *_args):
            return False

    class Redis:
        async def get(self, _key):
            return None

    async def eligible_student(*_args):
        return student

    async def extract(_user, runs):
        assert len(runs) == 2
        assert runs[0].question == "我完成了乡土文化短视频脚本"
        assert runs[-1].question == "当前项目已经完成，帮我归档到数字分身"
        return archive.ArchiveCandidate(
            is_project_candidate=True,
            title="乡土文化短视频",
            summary="完成了关于乡土文化的短视频项目",
            contribution="学生修改脚本并参与视频精修",
        )

    monkeypatch.setattr(archive, "_require_desktop_archive_student", eligible_student)
    monkeypatch.setattr(archive, "_self_student", eligible_student)
    monkeypatch.setattr(archive, "get_redis", lambda: Redis())
    monkeypatch.setattr(archive, "get_session_context", SessionContext)
    monkeypatch.setattr(archive, "_extract_candidate", extract)
    monkeypatch.setattr(archive, "_audit", lambda *_args: None)

    result = asyncio.run(archive.save_desktop_archive_run(
        "new-dsh-session",
        "turn-2",
        "当前项目已经完成，帮我归档到数字分身",
        "",
        user,
        context=[SimpleNamespace(
            question="我完成了乡土文化短视频脚本",
            answer="我们完成了脚本修改和视频生成方向校正。",
        )],
    ))

    evidence = next(item for item in added if isinstance(item, service.EduStudentDigitalEvidence))
    assert result == {"archive_status": "candidate_created"}
    assert evidence.title == "乡土文化短视频"
    assert evidence.status_code == "draft"


def test_desktop_archive_creates_private_draft_for_an_opted_in_project_turn(monkeypatch):
    user = actor(
        email="other@student.example",
        party_id=uuid4(),
        permissions=[service.PERM_MOBILE],
    )
    student = SimpleNamespace(
        id=uuid4(),
        org_id=uuid4(),
    )
    added = []
    audited = []

    class AsyncContext:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

    class Session:
        def begin(self):
            return AsyncContext()

        async def exec(self, _statement):
            return SimpleNamespace(first=lambda: None)

        def add(self, value):
            added.append(value)

        async def flush(self):
            return None

    class SessionContext:
        async def __aenter__(self):
            return Session()

        async def __aexit__(self, *_args):
            return False

    class Redis:
        async def get(self, _key):
            return "1"

    async def get_student(_session, _user):
        return student

    async def extract(_user, runs):
        assert len(runs) == 1
        return archive.ArchiveCandidate(
            is_project_candidate=True,
            title="校园作品",
            summary="完成了一个可运行的校园作品",
            contribution="学生实现了主要功能",
        )

    monkeypatch.setattr(archive, "_self_student", get_student)
    monkeypatch.setattr(archive, "get_redis", lambda: Redis())
    monkeypatch.setattr(archive, "get_session_context", SessionContext)
    monkeypatch.setattr(archive, "_extract_candidate", extract)
    monkeypatch.setattr(archive, "_audit", lambda *_args: audited.append(True))

    result = asyncio.run(archive.save_desktop_archive_run(
        "desktop-session", "turn-4", "我完成了项目作品", "作品已成功实现", user,
    ))

    evidence = next(item for item in added if isinstance(item, service.EduStudentDigitalEvidence))
    assert result == {"archive_status": "candidate_created"}
    assert evidence.status_code == "draft"
    assert evidence.archive_origin_code == "assistant"
    assert evidence.ai_session_ref == "desktop-session"
    assert evidence.ai_run_ref is not None
    assert evidence.ai_used is True
    assert audited == [True]


def test_linked_student_can_read_own_evidence_attachment():
    student_id = uuid4()
    party_id = uuid4()
    org_id = uuid4()
    evidence = SimpleNamespace(student_id=student_id)
    student = SimpleNamespace(
        id=student_id,
        party_id=party_id,
        org_id=org_id,
    )
    user = actor(
        email="other@student.example",
        party_id=party_id,
        org_id=org_id,
        permissions=[service.PERM_MOBILE],
    )

    class Result:
        def scalars(self):
            return self

        def one_or_none(self):
            return evidence

    class Session:
        async def exec(self, _statement):
            return Result()

        async def get(self, _model, _student_id):
            return student

    assert asyncio.run(service._can_read_evidence_file(Session(), user, uuid4()))
    other_student_user = user.model_copy(update={"party_id": uuid4()})
    assert not asyncio.run(
        service._can_read_evidence_file(Session(), other_student_user, uuid4())
    )


def test_auto_archive_creates_resume_draft_for_any_linked_student(monkeypatch):
    user = actor(
        email="other@student.example",
        party_id=uuid4(),
        permissions=[service.PERM_MOBILE],
    )
    student = SimpleNamespace(id=uuid4(), org_id=user.org_id)
    run = SimpleNamespace(
        run_id=uuid4(),
        session_id=uuid4(),
        status="completed",
        finish_reason="completed",
        question="当前项目已经完成，帮我归档",
        answer="整理了午休调查报告",
    )
    added = []

    class AsyncContext:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

    class Session:
        def begin(self):
            return AsyncContext()

        async def exec(self, _statement):
            return SimpleNamespace(first=lambda: None)

        def add(self, value):
            added.append(value)

        async def flush(self):
            return None

    class SessionContext:
        async def __aenter__(self):
            return Session()

        async def __aexit__(self, *_args):
            return False

    async def linked_student(*_args):
        return student

    async def selected_runs(*_args, **_kwargs):
        return [run]

    async def extract(*_args):
        return archive.ArchiveCandidate(
            is_project_candidate=True,
            title="午休调查报告",
            summary="完成了关于中小学午休时间不足问题的调查报告",
            contribution="学生整理调查结果并撰写报告",
        )

    monkeypatch.setattr(archive, "get_session_context", SessionContext)
    monkeypatch.setattr(archive, "_self_student", linked_student)
    monkeypatch.setattr(archive, "_selected_runs", selected_runs)
    monkeypatch.setattr(archive, "_extract_candidate", extract)
    monkeypatch.setattr(archive, "_audit", lambda *_args: None)

    created = asyncio.run(archive.auto_archive_completed_run(user, run))

    evidence = next(
        item for item in added
        if isinstance(item, service.EduStudentDigitalEvidence)
    )
    assert created is True
    assert evidence.student_id == student.id
    assert evidence.status_code == "draft"
    assert evidence.archive_origin_code == "assistant"


def test_growth_event_must_be_complete_and_have_original_evidence():
    event = SimpleNamespace(
        activity_start_date="2026-01-01",
        activity_end_date="2026-01-03",
        participants=["学生本人"],
        result="完成三条视频",
        capability_tags=["视频制作"],
    )
    service._require_complete_growth_event(event)

    with pytest.raises(AppException) as error:
        service._require_original_evidence(event, [])

    assert error.value.status_code == 422
    with pytest.raises(AppException) as error:
        service._require_complete_growth_event(
            SimpleNamespace(
                activity_start_date=None,
                activity_end_date=None,
                participants=[],
                result="",
                capability_tags=[],
            )
        )

    assert error.value.status_code == 422
    service._require_original_evidence(event, [{"name": "project.pdf"}])
    service._require_original_evidence(event, [], ["https://example.com/project"])


def test_resume_eligibility_explains_missing_evidence_fields():
    event = SimpleNamespace(
        activity_start_date=date(2026, 1, 1),
        activity_end_date=date(2026, 1, 3),
        participants=[],
        result="成果",
        capability_tags=[],
        evidence_links=[],
    )

    assert service._resume_eligibility_issues(event, False) == [
        "参与者",
        "能力标签",
        "原始佐证材料",
    ]
    event.participants = ["学生本人"]
    event.capability_tags = ["视频剪辑"]
    assert service._resume_eligibility_issues(event, True) == []


def test_target_resume_requires_explicit_job_application_consent():
    request = ResumeGenerationRequest(
        destination_code="manufacturing",
        target_position="数控设备操作员",
    )
    assert request.target_position == "数控设备操作员"
    with pytest.raises(ValidationError):
        ResumeGenerationRequest(
            destination_code="manufacturing",
            target_position="  ",
        )
    with pytest.raises(ValidationError):
        ResumeConsentUpdate(
            source_type_code="growth",
            source_id=uuid4(),
            purpose_code="public",
            is_granted=True,
        )


def test_targeted_resume_plan_cannot_reference_unapproved_events():
    valid_id = str(uuid4())
    with pytest.raises(AppException) as error:
        service._validate_selected_resume_events(
            [valid_id, str(uuid4())],
            {valid_id},
        )
    assert error.value.status_code == 502
    assert service._validate_selected_resume_events([valid_id], {valid_id}) == [valid_id]
    with pytest.raises(AppException):
        service._validate_resume_story_sections(
            [{"focus": "不允许的重点", "event_ids": [valid_id]}],
            ["操作能力"],
            {valid_id},
        )
    assert service._validate_resume_story_sections(
        [{"focus": "操作能力", "event_ids": [valid_id]}],
        ["操作能力"],
        {valid_id},
    ) == [valid_id]


@pytest.mark.parametrize(
    "response",
    [
        '{"competency_needs":["操作能力"],"story_sections":[{"focus":"操作能力","event_ids":["event-1"]}]}',
        '```json\n{"competency_needs":["操作能力"],"story_sections":[{"focus":"操作能力","event_ids":["event-1"]}]}\n```',
    ],
)
def test_target_resume_plan_parser_accepts_json_and_json_fences(response):
    plan = service._parse_resume_generation_plan(response)

    assert plan.competency_needs == ["操作能力"]
    assert plan.story_sections[0].event_ids == ["event-1"]


def test_target_resume_planner_imports_gateway_from_modules(monkeypatch):
    from app.core import config

    monkeypatch.setattr(
        config,
        "get_settings",
        lambda: SimpleNamespace(server_assistant_enabled=False),
    )
    with pytest.raises(AppException) as error:
        asyncio.run(
            service._plan_targeted_resume(
                actor(email="student@student.example"),
                "manufacturing",
                "数控设备操作员",
                "",
                [],
            )
        )

    assert error.value.status_code == 503


def test_video_resume_uses_verified_and_self_attested_personal_authorizations():
    rows = [
        {
            "id": "allowed",
            "status": "verified",
            "resumeEligible": True,
            "consentScopes": ["resume"],
        },
        {
            "id": "application-only",
            "status": "verified",
            "resumeEligible": True,
            "consentScopes": ["application"],
        },
        {
            "id": "incomplete",
            "status": "verified",
            "resumeEligible": False,
            "consentScopes": ["resume"],
        },
        {
            "id": "self-attested-project",
            "status": "self_attested",
            "resumeEligible": True,
            "consentScopes": ["resume"],
        },
        {
            "id": "self-attested-application",
            "status": "self_attested",
            "resumeEligible": True,
            "consentScopes": ["application"],
        },
    ]

    assert [row["id"] for row in video.select_authorized_items(rows)] == [
        "allowed",
        "self-attested-project",
    ]


def test_video_script_does_not_mark_student_submitted_content_unverified():
    script = video.build_video_script(
        {"name": "学生甲", "majorName": "电子商务"},
        "new_media",
        "新媒体运营",
        [
            {
                "status": "self_attested",
                "resumeEligible": True,
                "consentScopes": ["resume"],
                "sourceType": "project",
                "title": "校园短视频项目",
                "date": "2026-03-01 – 2026-04-01",
                "contribution": "完成视频剪辑",
                "result": "发布作品一项",
                "capabilityTags": ["视频剪辑"],
            }
        ],
    )

    combined_script = " ".join(
        section["caption"] + section["narration"]
        for section in script["sections"]
    )
    assert "校园短视频项目" in combined_script
    assert "未核验" not in combined_script
    assert "未经教师核验" not in combined_script


def test_video_resume_script_uses_verified_facts_and_fixed_sections():
    script = video.build_video_script(
        {
            "name": "学生甲",
            "majorName": "电子商务",
        },
        "new_media",
        "新媒体运营",
        [
            {
                "status": "verified",
                "resumeEligible": True,
                "consentScopes": ["resume"],
                "sourceType": "project",
                "title": "校园短视频项目",
                "date": "2026-03-01 – 2026-04-01",
                "contribution": "完成视频剪辑",
                "result": "发布作品一项",
                "capabilityTags": ["视频剪辑", "内容策划"],
            }
        ],
    )

    assert script["duration_seconds"] == 120
    assert [section["title"] for section in script["sections"]] == [
        "我是谁",
        "我的成长",
        "我的三项核心能力",
        "我的真实实践",
        "我的发展方向",
    ]
    assert "校园短视频项目" in script["sections"][3]["caption"]
    assert "视频剪辑" in script["sections"][2]["caption"]
    assert "新媒体运营" in script["sections"][0]["caption"]


def test_video_speech_uses_configured_edge_tts_voice(monkeypatch, tmp_path):
    calls = []

    class FakeCommunicate:
        def __init__(self, text, voice):
            calls.append((text, voice))

        def save_sync(self, path):
            Path(path).write_bytes(b"audio")

    monkeypatch.setitem(
        sys.modules,
        "edge_tts",
        SimpleNamespace(Communicate=FakeCommunicate),
    )
    monkeypatch.setattr(
        video,
        "get_settings",
        lambda: SimpleNamespace(
            student_digital_resume_video_tts_voice="zh-CN-XiaoxiaoNeural",
        ),
    )
    audio_path = tmp_path / "voice.mp3"

    video._synthesize_speech("项目旁白", audio_path)

    assert calls == [("项目旁白", "zh-CN-XiaoxiaoNeural")]
    assert audio_path.read_bytes() == b"audio"


def test_video_resume_destination_prioritizes_relevant_verified_practice():
    items = [
        {
            "status": "verified",
            "resumeEligible": True,
            "consentScopes": ["resume"],
            "sourceType": "project",
            "title": "校园短视频内容策划作品",
            "date": "2026-03-01",
            "contribution": "完成视频创作与运营",
            "result": "发布作品一项",
            "capabilityTags": ["内容策划", "视频创作"],
        },
        {
            "status": "verified",
            "resumeEligible": True,
            "consentScopes": ["resume"],
            "sourceType": "internship",
            "title": "生产设备操作与质量巡检",
            "date": "2026-03-01",
            "contribution": "按流程完成设备操作",
            "result": "完成质量检查",
            "capabilityTags": ["安全操作", "质量意识"],
        },
    ]

    media_script = video.build_video_script(
        {"name": "学生甲", "majorName": "电子商务"},
        "new_media",
        "新媒体运营",
        items,
    )
    manufacturing_script = video.build_video_script(
        {"name": "学生甲", "majorName": "电子商务"},
        "manufacturing",
        "设备操作员",
        items,
    )

    assert "校园短视频内容策划作品" in media_script["sections"][3]["caption"]
    assert "生产设备操作与质量巡检" in manufacturing_script["sections"][3]["caption"]
    assert (
        "创作作品、内容策划与真实业务反馈"
        in media_script["sections"][4]["caption"]
    )
    assert (
        "操作能力、质量意识与实际任务成果"
        in manufacturing_script["sections"][4]["caption"]
    )


def test_video_resume_generation_payload_normalizes_optional_position():
    payload = VideoResumeGenerationRequest(
        destination_code="new_media",
        target_position="  新媒体运营  ",
    )

    assert payload.target_position == "新媒体运营"
    assert VideoResumeGenerationRequest(
        destination_code="new_media",
    ).target_position == ""


def test_evidence_update_cannot_rewrite_ai_session_provenance():
    with pytest.raises(ValidationError):
        EvidenceUpdate(ai_session_ref=None)


def test_consent_map_returns_both_resume_and_application_scopes():
    student = SimpleNamespace(id=uuid4(), org_id=uuid4())
    source_id = uuid4()
    rows = [
        SimpleNamespace(
            source_type_code="project",
            source_id=source_id,
            purpose_code=purpose,
            is_granted=True,
        )
        for purpose in ("resume", "application")
    ]
    statements = []

    class ScalarResult:
        def scalars(self):
            return self

        def all(self):
            return rows

    class Session:
        async def exec(self, statement):
            statements.append(statement)
            return ScalarResult()

    result = asyncio.run(service._consent_map(Session(), student))

    assert result[("project", str(source_id))] == {"resume", "application"}
    params = statements[0].compile().params.values()
    assert any(
        isinstance(value, (tuple, list))
        and set(value) == {"resume", "application"}
        for value in params
    )


def test_updating_approved_project_revokes_consent_and_self_attests(monkeypatch):
    student = SimpleNamespace(id=uuid4(), org_id=uuid4())
    row = SimpleNamespace(
        id=uuid4(),
        student_id=student.id,
        org_id=student.org_id,
        status_code="approved",
        evidence_type_code="project",
        title="原项目",
        activity_start_date="2026-01-01",
        activity_end_date="2026-02-01",
        submitted_at=object(),
        reviewed_at=object(),
        reviewed_by=uuid4(),
        reviewer_name_snapshot="指导教师",
        review_note="核验通过",
        updated_by=None,
    )
    consent = SimpleNamespace(
        is_granted=True,
        revoked_at=None,
        updated_by=None,
    )
    actions = []

    class ScalarResult:
        def __init__(self, value):
            self.value = value

        def one_or_none(self):
            return self.value

        def all(self):
            return self.value

    class QueryResult:
        def __init__(self, value):
            self.value = value

        def scalars(self):
            return ScalarResult(self.value)

    class SessionContext:
        def __init__(self):
            self.results = [row, [consent]]

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        def begin(self):
            return self

        async def exec(self, _statement):
            return QueryResult(self.results.pop(0))

        def add(self, _value):
            return None

    async def get_student(_session, _user):
        return student

    monkeypatch.setattr(service, "get_session_context", SessionContext)
    monkeypatch.setattr(service, "_self_student", get_student)
    monkeypatch.setattr(
        service,
        "_audit",
        lambda _session, _student, _user, action, *_args: actions.append(action),
    )

    result = asyncio.run(
        service.update_evidence(
            row.id,
            {"title": "修改后的项目"},
            actor(
                email="other@student.example",
                party_id=uuid4(),
                permissions=[service.PERM_MOBILE],
            ),
        )
    )

    assert result == {"id": str(row.id), "status": "self_attested"}
    assert row.title == "修改后的项目"
    assert row.status_code == "self_attested"
    assert row.submitted_at is None
    assert row.reviewed_at is None
    assert row.reviewed_by is None
    assert row.reviewer_name_snapshot is None
    assert row.review_note is None
    assert consent.is_granted is False
    assert consent.revoked_at is not None
    assert actions == ["revoke_resume_consent", "revise_approved_evidence"]


def test_student_mobile_permission_can_export_resume(monkeypatch):
    user = actor(
        email="other@student.example",
        party_id=uuid4(),
        permissions=[service.PERM_MOBILE],
    )

    async def html(_user, _student_id=None):
        return HTMLResponse(
            "<html>resume</html>",
            headers={"Content-Disposition": 'attachment; filename="digital-resume.html"'},
        )

    monkeypatch.setattr(api, "resume_html", html)
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[get_current_user] = lambda: user

    with TestClient(app) as client:
        response = client.get("/student-digital-resume/resume")

    assert response.status_code == 200
    assert response.text == "<html>resume</html>"
    assert "attachment" in response.headers["content-disposition"]


def test_student_mobile_can_export_resume_as_pdf(monkeypatch):
    user = actor(
        email="other@student.example",
        party_id=uuid4(),
        permissions=[service.PERM_MOBILE],
    )

    async def pdf(_user):
        return Response(
            content=b"%PDF-1.4",
            media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="digital-resume.pdf"'},
        )

    monkeypatch.setattr(api, "resume_pdf", pdf)
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[get_current_user] = lambda: user

    with TestClient(app) as client:
        response = client.get("/student-digital-resume/resume/pdf")

    assert response.status_code == 200
    assert response.content.startswith(b"%PDF-")
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == 'attachment; filename="digital-resume.pdf"'


def test_student_can_generate_and_download_targeted_resume(monkeypatch):
    user = actor(
        email="other@student.example",
        party_id=uuid4(),
        permissions=[service.PERM_MOBILE],
    )
    version_id = uuid4()

    async def generate(payload, current_user):
        assert current_user == user
        assert payload.destination_code == "manufacturing"
        return {
            "id": str(version_id),
            "destination_code": payload.destination_code,
            "target_position": payload.target_position,
            "story_sections": [],
        }

    async def download(requested_id, current_user):
        assert requested_id == version_id
        assert current_user == user
        return Response(
            content=b"%PDF-1.4",
            media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="targeted-digital-resume.pdf"'},
        )

    monkeypatch.setattr(api, "generate_targeted_resume", generate)
    monkeypatch.setattr(api, "targeted_resume_pdf", download)
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[get_current_user] = lambda: user

    with TestClient(app) as client:
        generated = client.post(
            "/student-digital-resume/resume/generate",
            json={
                "destination_code": "manufacturing",
                "target_position": "数控设备操作员",
                "job_description": "负责设备操作和质量检查",
            },
        )
        downloaded = client.get(
            f"/student-digital-resume/resume/generated/{version_id}/pdf"
        )

    assert generated.status_code == 200
    assert generated.json()["data"]["id"] == str(version_id)
    assert downloaded.status_code == 200
    assert downloaded.content.startswith(b"%PDF-")
