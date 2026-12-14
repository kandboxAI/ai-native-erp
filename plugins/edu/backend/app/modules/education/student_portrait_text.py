"""同一画像快照的确定性纯文本，不重新推断，也不读取变化后的档案。"""
import re

from app.core.exceptions import AppException

ITEM_LABELS = {"strength": "已形成优势", "risk": "需关注事项", "task": "下一步成长建议", "highlight": "报告亮点", "advice": "建议"}
REQUIRED_SECTIONS = (ITEM_LABELS["strength"], ITEM_LABELS["task"])
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")
BULLET = re.compile(r"^(?:[-*+]|\d+[.)])[ \t]+(.+)$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
DISCLAIMER = "本报告为基于当时资料的辅助研判；访谈中的自述与观察不作为诊断或已证实结论。"


def render_portrait_text(payload):
    lines = ["# 学生成长画像", "## 综合评价", payload.get("headline") or "", payload.get("report_summary") or ""]
    for kind, label in ITEM_LABELS.items():
        values = [row["content"] for row in payload.get("items", []) if row["item_kind_key"] == kind]
        if values or label in REQUIRED_SECTIONS:
            lines += [f"## {label}", "\n".join(f"- {' '.join(value.splitlines())}" for value in values)]
    if payload.get("advisor_comment"):
        lines += ["## 成长寄语", payload["advisor_comment"]]
    if payload.get("resume_self_intro"):
        lines += ["## 简历自我评价", payload["resume_self_intro"]]
    lines.extend(["## 使用说明", DISCLAIMER])
    return "\n\n".join(str(value) for value in lines if value)


def editable_portrait_text(text: str, items: list[dict]) -> str:
    """只在打开编辑器时整理旧格式，原版本正文保持原样。"""
    headings = {match[2] for line in text.splitlines() if (match := HEADING.match(line))}
    if all(label in headings for label in REQUIRED_SECTIONS):
        return text
    aliases = {"优势": ITEM_LABELS["strength"], "已形成的优势": ITEM_LABELS["strength"],
               "下一步计划": ITEM_LABELS["task"], "下一步成长计划": ITEM_LABELS["task"],
               "成长寄语（生成内容）": "成长寄语", "自我评价": "简历自我评价"}
    sections = {*ITEM_LABELS.values(), "综合评价", "成长寄语", "简历自我评价", "能力维度"}
    lines = []
    present = set()
    for line in text.splitlines():
        match = HEADING.match(line)
        label = match[2] if match else line
        label = aliases.get(label, label)
        if label == "学生成长画像":
            lines.append(f"# {label}")
        elif label in sections and label not in present:
            present.add(label)
            lines.append(f"## {label}")
        elif line == DISCLAIMER:
            lines.extend(["## 使用说明", "", line])
        else:
            lines.append(line)
    for kind, label in ITEM_LABELS.items():
        if label in REQUIRED_SECTIONS and label not in present:
            lines.append(f"\n## {label}\n")
            lines.extend(f"- {' '.join(row['content'].splitlines())}" for row in items if row["item_kind_key"] == kind)
    return "\n".join(lines).strip()


def parse_edited_portrait(text: str) -> dict:
    sections: dict[str, list[str]] = {}
    body = None
    fence = ""
    for line in text.splitlines():
        marker = FENCE.match(line)
        if marker:
            token, rest = marker.groups()
            if not fence:
                fence = token
            elif token.startswith(fence) and not rest.strip():
                fence = ""
        heading = HEADING.match(line) if not fence else None
        if heading:
            label = heading[2].strip()
            if label in REQUIRED_SECTIONS and label in sections:
                raise AppException(f"「{label}」章节只能出现一次", 422)
            body = sections.setdefault(label, [])
        elif body is not None:
            body.append(line)
    items = []
    for kind, label in ITEM_LABELS.items():
        if label in REQUIRED_SECTIONS and label not in sections:
            raise AppException(f"请保留「{label}」章节", 422)
        values = []
        for line in sections.get(label, []):
            if not line.strip():
                continue
            match = BULLET.match(line.strip())
            if not match and label in REQUIRED_SECTIONS:
                raise AppException(f"「{label}」请使用列表，每条内容单独一行", 422)
            if match:
                values.append(match[1].strip())
        items.extend({"item_kind_key": kind, "content": value, "sort_no": i}
                     for i, value in enumerate(values))
    overview = "\n".join(sections.get("综合评价", [])).strip()
    headline, _, summary = overview.partition("\n\n")
    return {
        "plain_text": text,
        "headline": headline,
        "report_summary": summary or overview,
        "advisor_comment": "\n".join(sections.get("成长寄语", [])).strip(),
        "resume_self_intro": "\n".join(sections.get("简历自我评价", [])).strip(),
        "items": items,
    }


def render_legacy_portrait_text(payload):
    """仅用于转换既有版本；保留历史原格式，不作为新画像输出。"""
    lines = ["学生成长画像", "综合评价", payload.get("headline") or "", payload.get("report_summary") or ""]
    if payload.get("score") is not None:
        lines.append(f"综合成长指数：{payload['score']}；等级：{payload.get('level_name', '')}")
    lines.append("能力维度")
    for row in payload.get("dimensions", []):
        lines.append(f"{row['dimension_name']}：{row['score']}")
    labels = {"strength": "优势", "risk": "需关注事项", "task": "下一步计划", "highlight": "报告亮点", "advice": "建议"}
    for kind, label in labels.items():
        values = [row["content"] for row in payload.get("items", []) if row["item_kind_key"] == kind]
        if values:
            lines += [label] + [f"- {value}" for value in values]
    if payload.get("advisor_comment"):
        lines += ["成长寄语（生成内容）", payload["advisor_comment"]]
    lines.append("本报告为基于当时资料的辅助研判；访谈中的自述与观察不作为诊断或已证实结论。")
    return "\n\n".join(str(value) for value in lines if value)
