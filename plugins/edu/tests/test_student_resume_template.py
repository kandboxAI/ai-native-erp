"""简历可控模板：空模块整段省略（不连业务库）。"""

from app.modules.education.student_resume import (
    build_resume_view,
    profile_to_resume_payload,
    render_resume_html,
    render_resume_pdf,
)


def test_empty_modules_are_omitted_not_placeholder():
    view = build_resume_view(
        {
            "student": {
                "full_name": "张三",
                "gender_code": "male",
                "major_name": "数控技术",
                "class_name": "数控2301",
                "cohort": 2023,
                "org_name": "示例中职",
            },
            "certificate": [],
            "skill": [],
            "honor": [],
            "campus_role": [],
            "experience": [],
        }
    )
    html = render_resume_html(view)
    assert "张三" in html
    assert "教育经历" in html
    assert "数控技术" in html
    for label in ("证书", "技能", "荣誉", "在校职务", "实习与实践", "自我评价"):
        assert label not in html
    assert "暂无" not in html


def test_filled_modules_render_without_empty_neighbors():
    view = build_resume_view(
        {
            "student": {"full_name": "李四", "mobile": "示例手机号"},
            "self_intro": "踏实肯干，能按工艺要求完成实操任务。",
            "certificate": [
                {"title": "车工中级", "level": "中级", "issuer": "人社局", "issue_date": "2025-06-01"}
            ],
            "skill": [],
            "experience": [
                {
                    "company": "某机械厂",
                    "position": "实习操作工",
                    "start_date": "2025-03-01",
                    "end_date": "2025-06-30",
                    "note": "顶岗实习",
                }
            ],
        }
    )
    html = render_resume_html(view)
    assert "自我评价" in html
    assert "证书" in html
    assert "车工中级" in html
    assert "实习与实践" in html
    assert "某机械厂" in html
    assert "技能" not in html
    assert "荣誉" not in html
    assert "暂无" not in html


def test_self_intro_section_omitted_when_empty():
    html = render_resume_html(
        build_resume_view({"student": {"full_name": "赵六"}, "self_intro": "  "})
    )
    assert "自我评价" not in html
    html = render_resume_html(
        build_resume_view(
            {"student": {"full_name": "赵六"}, "self_intro": "我做事踏实，能完成实训任务。"}
        )
    )
    assert "自我评价" in html
    assert "我做事踏实" in html


def test_avatar_only_renders_when_present():
    bare = render_resume_html(build_resume_view({"student": {"full_name": "无头像"}}))
    assert "class='photo'" not in bare and 'class="photo"' not in bare
    with_photo = render_resume_html(
        build_resume_view(
            {"student": {"full_name": "有头像", "avatar_url": "https://example.com/a.jpg"}}
        )
    )
    assert "class='photo'" in with_photo or 'class="photo"' in with_photo
    assert "https://example.com/a.jpg" in with_photo


def test_profile_payload_maps_archive_keys():
    payload = profile_to_resume_payload(
        {
            "student": {"student_name": "王五", "student_group_name": "电商2302"},
            "certificates": [{"title": "电工证"}],
            "skills": [],
            "honors": [{"title": "三好学生"}],
            "posts": [{"title": "班长", "org_name": "电商2302", "valid_from": "2024-09-01"}],
            "employment": [],
        }
    )
    view = build_resume_view(payload)
    html = render_resume_html(view)
    assert "王五" in html
    assert "电商2302" in html
    assert "证书" in html and "电工证" in html
    assert "荣誉" in html and "三好学生" in html
    assert "在校职务" in html and "班长" in html
    assert "技能" not in html
    assert "实习与实践" not in html


def test_resume_pdf_is_generated_for_chinese_resume():
    view = build_resume_view(
        {
            "student": {"full_name": "张三", "major_name": "数控技术"},
            "project": [
                {"title": "校园项目", "detail": "完成核心功能", "meta": "2026-12"}
            ],
        }
    )

    pdf = render_resume_pdf(view)

    assert pdf.startswith(b"%PDF-")
    assert len(pdf) > 500
