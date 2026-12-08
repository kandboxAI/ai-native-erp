"""中职学生求职简历：可控模板视图。

规则：模块无有效内容则整段省略，页面与导出都不出现「暂无」。
本文件只定义槽位与渲染；接入档案查询、AI 润色、下载接口时再编排。
不引入 Jinja 依赖，用纯 Python 按同一 HTML 结构渲染，便于条件省略。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from html import escape
from typing import Any

TEMPLATE_NAME = "student_resume_template.html"


@dataclass(slots=True)
class ResumeLine:
    title: str
    detail: str = ""
    meta: str = ""


@dataclass(slots=True)
class ResumeSection:
    key: str
    title: str
    lines: list[ResumeLine] = field(default_factory=list)

    @property
    def visible(self) -> bool:
        return any(line.title.strip() for line in self.lines)


@dataclass(slots=True)
class ResumeView:
    """模板只认本视图；空模块不进入 sections。"""

    full_name: str
    headline: str = ""
    gender: str = ""
    birth_date: str = ""
    mobile: str = ""
    school_name: str = ""
    major_name: str = ""
    class_name: str = ""
    cohort: str = ""
    student_no: str = ""
    self_intro: str = ""
    avatar_url: str = ""
    sections: list[ResumeSection] = field(default_factory=list)

    @property
    def education_bits(self) -> list[str]:
        return [part for part in (self.school_name, self.major_name, self.class_name, self.cohort) if part]

    @property
    def contact_bits(self) -> list[str]:
        bits = []
        if self.gender:
            bits.append(self.gender)
        if self.birth_date:
            bits.append(self.birth_date)
        if self.mobile:
            bits.append(f"手机号 {self.mobile}")
        if self.student_no:
            bits.append(f"学号 {self.student_no}")
        return bits


SECTION_SPECS = (
    ("education", "教育经历"),
    ("campus_role", "在校职务"),
    ("certificate", "证书"),
    ("skill", "技能"),
    ("honor", "荣誉"),
    ("project", "项目作品"),
    ("experience", "实习与实践"),
)


def profile_to_resume_payload(profile: dict[str, Any]) -> dict[str, Any]:
    """档案接口字段 → 简历槽位；空列表保持为空，由 build 阶段整段省略。"""
    student = dict(profile.get("student") or {})
    if not student.get("class_name"):
        student["class_name"] = student.get("student_group_name") or student.get("className") or ""
    if not student.get("full_name"):
        student["full_name"] = student.get("student_name") or ""
    return {
        "student": student,
        "certificate": profile.get("certificates") or [],
        "skill": profile.get("skills") or [],
        "honor": profile.get("honors") or [],
        "campus_role": profile.get("posts") or [],
        "experience": profile.get("employment") or [],
        "self_intro": profile.get("self_intro") or "",
        "headline": profile.get("headline") or "",
    }


def build_resume_view(payload: dict[str, Any]) -> ResumeView:
    """从档案/润色结果组装视图；空列表模块直接丢掉。"""
    profile = payload.get("profile") or {}
    student = profile.get("student") or payload.get("student") or {}
    education_lines = _education_lines(student, profile)
    sections: list[ResumeSection] = []
    for key, title in SECTION_SPECS:
        if key == "education":
            lines = education_lines
        else:
            lines = _section_lines(key, payload.get(key) or profile.get(key) or [])
        section = ResumeSection(key=key, title=title, lines=lines)
        if section.visible:
            sections.append(section)
    intro = str(payload.get("self_intro") or "").strip()
    return ResumeView(
        full_name=str(student.get("full_name") or student.get("student_name") or "").strip() or "学生",
        headline=str(payload.get("headline") or "").strip(),
        gender=_gender(student.get("gender_code") or student.get("gender")),
        birth_date=_text(student.get("birth_date")),
        mobile=_text(student.get("mobile") or student.get("student_mobile_number")),
        school_name=_text(student.get("org_name") or profile.get("org_name")),
        major_name=_text(student.get("major_name") or profile.get("major_name")),
        class_name=_text(student.get("class_name") or profile.get("class_name")),
        cohort=_cohort(student.get("cohort") or profile.get("cohort")),
        student_no=_text(student.get("student_no") or student.get("name")),
        self_intro=intro,
        avatar_url=_text(student.get("avatar_url") or payload.get("avatar_url")),
        sections=sections,
    )


def render_resume_html(view: ResumeView) -> str:
    """按可控模板输出可打印 HTML；空模块、空字段整段不输出。"""
    parts = [
        "<!DOCTYPE html>",
        '<html lang="zh-CN"><head><meta charset="utf-8" />',
        f"<title>{_e(view.full_name)} - 个人简历</title>",
        _STYLE,
        "</head><body><main class='sheet'>",
        f"<header class='header{' header-with-photo' if view.avatar_url else ''}'>",
        "<div class='identity'>",
        f"<h1 class='name'>{_e(view.full_name)}</h1>",
    ]
    if view.headline:
        parts.append(f"<p class='headline'>{_e(view.headline)}</p>")
    if view.education_bits:
        parts.append(
            "<p class='education-inline'>"
            + " · ".join(_e(item) for item in view.education_bits)
            + "</p>"
        )
    if view.contact_bits:
        parts.append(
            "<p class='meta'>"
            + "".join(f"<span>{_e(item)}</span>" for item in view.contact_bits)
            + "</p>"
        )
    parts.append("</div>")
    if view.avatar_url:
        parts.append(
            "<div class='photo'>"
            f"<img src='{_e(view.avatar_url)}' alt='{_e(view.full_name)}' />"
            "</div>"
        )
    parts.append("</header>")
    if view.self_intro:
        parts.extend(
            [
                "<section class='section'><h2>自我评价</h2>",
                f"<p class='intro'>{_e(view.self_intro)}</p></section>",
            ]
        )
    for section in view.sections:
        parts.append(f"<section class='section'><h2>{_e(section.title)}</h2>")
        for line in section.lines:
            parts.append("<div class='line'><div>")
            parts.append(f"<strong>{_e(line.title)}</strong>")
            if line.detail:
                parts.append(f"<div class='detail'>{_e(line.detail)}</div>")
            parts.append("</div>")
            if line.meta:
                parts.append(f"<div class='when'>{_e(line.meta)}</div>")
            parts.append("</div>")
        parts.append("</section>")
    parts.append("</main></body></html>")
    return "".join(parts)


def render_resume_pdf(view: ResumeView) -> bytes:
    """Render a polished, Chinese-capable PDF from the shared resume view."""
    from io import BytesIO
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import (
        KeepTogether,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    if "STSong-Light" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))

    navy = colors.HexColor("#183653")
    blue = colors.HexColor("#2878a8")
    teal = colors.HexColor("#39a6a0")
    ink = colors.HexColor("#34495e")
    muted = colors.HexColor("#7b8da0")
    pale = colors.HexColor("#f1f7fa")
    rule = colors.HexColor("#dce7ed")

    body = ParagraphStyle(
        "ResumeBody",
        fontName="STSong-Light",
        fontSize=10,
        leading=17,
        textColor=ink,
        wordWrap="CJK",
    )
    name_style = ParagraphStyle(
        "ResumeName",
        parent=body,
        fontSize=25,
        leading=32,
        textColor=navy,
        spaceAfter=3,
    )
    headline_style = ParagraphStyle(
        "ResumeHeadline",
        parent=body,
        fontSize=11,
        leading=16,
        textColor=blue,
        spaceAfter=5,
    )
    heading_style = ParagraphStyle(
        "ResumeSection",
        parent=body,
        fontSize=12,
        leading=17,
        textColor=navy,
        spaceAfter=0,
    )
    entry_title_style = ParagraphStyle(
        "ResumeEntryTitle",
        parent=body,
        fontSize=10,
        leading=16,
        textColor=navy,
        spaceAfter=2,
    )
    meta_style = ParagraphStyle(
        "ResumeMeta",
        parent=body,
        fontSize=8.5,
        leading=13,
        textColor=muted,
    )
    badge_style = ParagraphStyle(
        "ResumeBadge",
        parent=body,
        fontSize=11,
        leading=17,
        alignment=1,
        textColor=colors.white,
    )

    def paragraph_text(value: str) -> str:
        return escape(value).replace("\n", "<br/>")

    identity = [Paragraph(paragraph_text(view.full_name), name_style)]
    if view.headline:
        identity.append(Paragraph(paragraph_text(view.headline), headline_style))
    if view.education_bits:
        identity.append(
            Paragraph(paragraph_text(" · ".join(view.education_bits)), meta_style)
        )
    if view.contact_bits:
        identity.append(
            Paragraph(paragraph_text("  |  ".join(view.contact_bits)), meta_style)
        )

    badge = Table(
        [[Paragraph("个人<br/>简历", badge_style)]],
        colWidths=[62],
        rowHeights=[58],
        style=TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), navy),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        ),
    )
    page_width, page_height = A4
    content_width = page_width - 84
    hero = Table(
        [[identity, badge]],
        colWidths=[content_width - 86, 86],
        style=TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), pale),
                ("LINEBEFORE", (0, 0), (0, 0), 4, teal),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (0, 0), 16),
                ("RIGHTPADDING", (0, 0), (0, 0), 8),
                ("LEFTPADDING", (1, 0), (1, 0), 4),
                ("RIGHTPADDING", (1, 0), (1, 0), 12),
                ("TOPPADDING", (0, 0), (-1, -1), 15),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 15),
            ]
        ),
    )

    def draw_page(canvas: Any, document: Any) -> None:
        canvas.saveState()
        canvas.setFillColor(navy)
        canvas.rect(0, page_height - 5, page_width, 5, fill=1, stroke=0)
        canvas.setFillColor(teal)
        canvas.rect(0, page_height - 5, 96, 5, fill=1, stroke=0)
        canvas.setStrokeColor(rule)
        canvas.setLineWidth(0.6)
        canvas.line(document.leftMargin, 30, page_width - document.rightMargin, 30)
        canvas.setFont("STSong-Light", 8)
        canvas.setFillColor(muted)
        canvas.drawString(document.leftMargin, 18, "学生数字分身  |  个人简历")
        canvas.drawRightString(
            page_width - document.rightMargin, 18, f"{document.page:02d}"
        )
        canvas.restoreState()

    story = [hero, Spacer(1, 18)]

    if view.self_intro:
        story.extend(
            [
                _resume_section_heading("自我评价", 0, content_width, heading_style, teal),
                Paragraph(paragraph_text(view.self_intro), body),
                Spacer(1, 12),
            ]
        )

    sections = [section for section in view.sections if section.key != "education"]
    for section_index, section in enumerate(sections, start=1):
        story.append(
            _resume_section_heading(
                section.title, section_index, content_width, heading_style, teal
            )
        )
        story.append(Spacer(1, 5))
        for line in section.lines:
            title = f"<b>{paragraph_text(line.title)}</b>"
            if line.meta:
                title += (
                    f' <font color="{muted.hexval()}">· '
                    f"{paragraph_text(line.meta)}</font>"
                )
            entry = [Paragraph(title, entry_title_style)]
            if line.detail:
                entry.append(Paragraph(paragraph_text(line.detail), body))
            entry.append(Spacer(1, 10))
            if len(line.detail) <= 500:
                story.append(KeepTogether(entry))
            else:
                story.extend(entry)
        story.append(Spacer(1, 5))

    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=42,
        leftMargin=42,
        topMargin=38,
        bottomMargin=44,
    )
    document.build(story, onFirstPage=draw_page, onLaterPages=draw_page)
    return output.getvalue()


def _resume_section_heading(
    title: str,
    index: int,
    width: float,
    style: Any,
    accent: Any,
) -> Any:
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Table, TableStyle

    index_text = f"{index:02d}" if index else ""
    return Table(
        [
            [
                "",
                Paragraph(escape(title), style),
                Paragraph(index_text, style),
            ]
        ],
        colWidths=[4, width - 42, 38],
        style=TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, 0), accent),
                ("BACKGROUND", (1, 0), (-1, -1), colors.HexColor("#f6f9fb")),
                ("LINEBELOW", (1, 0), (-1, -1), 0.6, colors.HexColor("#dce7ed")),
                ("ALIGN", (2, 0), (2, 0), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (0, 0), 0),
                ("RIGHTPADDING", (0, 0), (0, 0), 0),
                ("LEFTPADDING", (1, 0), (1, 0), 9),
                ("RIGHTPADDING", (1, 0), (1, 0), 4),
                ("LEFTPADDING", (2, 0), (2, 0), 4),
                ("RIGHTPADDING", (2, 0), (2, 0), 9),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        ),
    )


def _education_lines(student: dict[str, Any], profile: dict[str, Any]) -> list[ResumeLine]:
    school = _text(student.get("org_name") or profile.get("org_name"))
    major = _text(student.get("major_name") or profile.get("major_name"))
    class_name = _text(student.get("class_name") or profile.get("class_name"))
    cohort = _cohort(student.get("cohort") or profile.get("cohort"))
    if not any((school, major, class_name, cohort)):
        return []
    title = " · ".join(part for part in (school, major) if part) or "在读"
    detail = " · ".join(part for part in (class_name, cohort) if part)
    return [ResumeLine(title=title, detail=detail)]


def _section_lines(key: str, rows: list[Any]) -> list[ResumeLine]:
    lines: list[ResumeLine] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if key == "campus_role":
            title = _text(row.get("title"))
            if not title:
                continue
            org = _text(row.get("org_name") or row.get("org"))
            period = _period(row.get("valid_from") or row.get("start"), row.get("valid_to") or row.get("end"))
            lines.append(ResumeLine(title=title, detail=org, meta=period))
        elif key == "certificate":
            title = _text(row.get("title"))
            if not title:
                continue
            detail = " · ".join(
                part for part in (_text(row.get("level")), _text(row.get("issuer"))) if part
            )
            lines.append(ResumeLine(title=title, detail=detail, meta=_text(row.get("issue_date"))))
        elif key == "skill":
            title = _text(row.get("title"))
            if not title:
                continue
            lines.append(
                ResumeLine(
                    title=title,
                    detail=_text(row.get("level")),
                    meta=_text(row.get("assessment_date")),
                )
            )
        elif key == "honor":
            title = _text(row.get("title"))
            if not title:
                continue
            detail = " · ".join(
                part
                for part in (_text(row.get("honor_level") or row.get("level")), _text(row.get("issuer")))
                if part
            )
            lines.append(
                ResumeLine(title=title, detail=detail, meta=_text(row.get("awarded_date") or row.get("date")))
            )
        elif key == "experience":
            company = _text(row.get("company") or row.get("employer_or_school"))
            position = _text(row.get("position") or row.get("position_major"))
            title = " · ".join(part for part in (company, position) if part)
            if not title:
                continue
            period = _period(row.get("start_date") or row.get("start"), row.get("end_date") or row.get("end"))
            note = _text(row.get("note") or row.get("type") or row.get("status"))
            lines.append(ResumeLine(title=title, detail=note, meta=period))
        elif key == "project":
            title = _text(row.get("title"))
            if not title:
                continue
            detail = _text(row.get("detail") or row.get("summary"))
            if row.get("contribution"):
                contribution = f"本人贡献：{_text(row.get('contribution'))}"
                detail = " · ".join(part for part in (detail, contribution) if part)
            lines.append(ResumeLine(title=title, detail=detail, meta=_text(row.get("meta") or row.get("date"))))
    return lines


def _gender(value: Any) -> str:
    code = str(value or "").strip().lower()
    if code in {"male", "男", "m"}:
        return "男"
    if code in {"female", "女", "f"}:
        return "女"
    return _text(value)


def _cohort(value: Any) -> str:
    text = _text(value)
    if not text:
        return ""
    return text if text.endswith("级") or text.endswith("届") else f"{text}级"


def _period(start: Any, end: Any) -> str:
    left, right = _text(start), _text(end)
    if left and right:
        return f"{left} – {right}"
    if left:
        return f"{left} – 至今"
    return right


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _e(value: str) -> str:
    return escape(value, quote=True)


_STYLE = """
<style>
  @page { size: A4; margin: 16mm 16mm 18mm; }
  * { box-sizing: border-box; }
  body {
    margin: 0; color: #1f2a37; background: #fff;
    font: 12.5px/1.55 "Source Han Sans SC", "Noto Sans SC", "Microsoft YaHei", sans-serif;
  }
  .sheet { max-width: 210mm; margin: 0 auto; padding: 8mm 2mm 4mm; }
  .header {
    display: flex; justify-content: space-between; gap: 20px; align-items: flex-end;
    padding-bottom: 14px; border-bottom: 2px solid #1f4b7a;
  }
  .header-with-photo { align-items: center; }
  .identity { min-width: 0; flex: 1; }
  .name { margin: 0; font-size: 28px; font-weight: 700; letter-spacing: 0.04em; color: #143354; }
  .headline { margin: 6px 0 0; color: #3d4f66; font-size: 13px; }
  .meta { margin: 8px 0 0; color: #526379; font-size: 12px; }
  .meta span + span::before { content: " · "; color: #9aa8b8; }
  .photo {
    flex: 0 0 26mm; width: 26mm; height: 32mm; overflow: hidden;
    border: 1px solid #c5d0dc; background: #f4f7fa;
  }
  .photo img { display: block; width: 100%; height: 100%; object-fit: cover; object-position: center top; }
  .section { margin-top: 18px; }
  .section h2 {
    margin: 0 0 8px; padding-bottom: 4px; border-bottom: 1px solid #d7e0ea;
    color: #1f4b7a; font-size: 14px; letter-spacing: 0.08em;
  }
  .line { display: grid; grid-template-columns: 1fr auto; gap: 8px 16px; padding: 5px 0; }
  .line strong { display: block; font-size: 13px; color: #1f2a37; }
  .line .detail { color: #526379; font-size: 12px; }
  .line .when { color: #6b7c90; white-space: nowrap; font-size: 12px; }
  .intro { margin: 0; color: #314356; white-space: pre-wrap; }
  .education-inline { margin: 10px 0 0; color: #526379; font-size: 12px; }
  @media print {
    .photo { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  }
</style>
"""
