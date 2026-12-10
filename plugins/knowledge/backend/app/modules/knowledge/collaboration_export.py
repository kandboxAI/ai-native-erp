"""导出共享聊天已经发布的正文、元信息及发送者。"""

import io
import json
import re
import zipfile
from base64 import b64encode

from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime, local_now, to_local_datetime
from app.framework.db.session import get_session_context

from . import collaboration_repository as repo
from .collaboration_service import chat_participants, message_role, require_visible

_FILENAME_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_WHITESPACE = re.compile(r"\s+")
_MAX_EXPORT_BYTES = 24_000_000


def export_filename_stem(chat, exported_at) -> str:
    cleaned = _WHITESPACE.sub(" ", _FILENAME_INVALID.sub("_", (chat.title or "").strip())).strip(" .")
    stem = cleaned[:60].rstrip(" .") or f"共享会话-{str(chat.id)[:8]}"
    stamp = to_local_datetime(exported_at).strftime("%Y%m%d")
    return f"{stem}-{stamp}"


def render_markdown(chat, base_name: str, participants: list[str], messages, exported_at) -> str:
    participant_text = "、".join(participants) if participants else "暂无"
    exported_text = format_display_datetime(exported_at) or exported_at.isoformat()
    header = "\n".join([
        f"# {chat.title}",
        "",
        f"- 所属知识库：{base_name}",
        f"- 参与者：{participant_text}",
        f"- 导出时间：{exported_text}",
        "- 导出范围：仅包含已发布的共享聊天正文，不包含各成员本机思考过程、工具调用和私有附件。",
    ])
    if not messages:
        return header + "\n"
    blocks = []
    for row in messages:
        timestamp = format_display_datetime(row.created_at) or row.created_at.isoformat()
        blocks.append(f"**{row.author_snapshot}** · {timestamp}\n\n{row.content}")
    return header + "\n\n---\n\n" + "\n\n---\n\n".join(blocks) + "\n"


def messages_payload(chat, base_name: str, participants: list[str], messages, exported_at) -> dict:
    return {
        "session_id": str(chat.id),
        "title": chat.title,
        "knowledge_base_id": str(chat.knowledge_base_id),
        "knowledge_base_name": base_name,
        "participants": participants,
        "exported_at": to_local_datetime(exported_at).isoformat(),
        "scope": "published_messages_only",
        "messages": [
            {
                "id": str(row.id),
                "event_no": row.event_no,
                "role": message_role(row, chat),
                "author": row.author_snapshot,
                "created_at": to_local_datetime(row.created_at).isoformat(),
                "content": row.content,
            }
            for row in messages
        ],
    }


def session_log(chat, messages) -> str:
    header = {"type": "session", "version": 4, "id": str(chat.id),
              "createdAt": int(chat.created_at.timestamp() * 1000), "isSeeded": False, "delegationDepth": 0}
    lines = [json.dumps(header, ensure_ascii=False)]
    for turn, row in enumerate(messages, 1):
        step = {"turn": turn, "step": 1}
        content = [{"type": "text", "text": row.content}]
        assistant = message_role(row, chat) == "assistant"
        message = {"id": str(row.id), "role": "assistant" if assistant else "user", "content": content,
                   "source": {"kind": "model", "provider": "published", "model": "published"}
                   if assistant else {"kind": "user"}}
        events = [
            ("turn/start", {"turn": turn}),
            ("step/start", step),
            ("assistant/message" if assistant else "user/message",
             {**step, "message": message, "stream": []} if assistant else message),
            ("step/end", step),
            ("turn/end", {"turn": turn, "reason": {"kind": "completed"}}),
        ]
        time = int(row.created_at.timestamp() * 1000)
        for offset, (event_type, data) in enumerate(events):
            event = {"type": event_type, "seq": (turn - 1) * 5 + offset, "time": time, "data": data}
            if offset == 2:
                event["surfaceOp"] = "append"
            lines.append(json.dumps(event, ensure_ascii=False))
    return "\n".join(lines) + "\n"


async def export(user, payload):
    async with get_session_context() as db:
        chat = require_visible(await repo.chat(db, user, payload.session_id))
        base = require_visible(await repo.base(db, user, chat.knowledge_base_id))
        exported_at = local_now()
        export_format = getattr(payload, "format", "zip")
        ext = "md" if export_format == "markdown" else "zip"
        filename = f"{export_filename_stem(chat, exported_at)}.{ext}"
        if not getattr(payload, "include_content", True):
            return {"filename": filename}
        messages = await repo.export_messages(db, chat.id)
        participant_rows = await chat_participants(db, chat, user)
        participants = list(dict.fromkeys(row["name"] for row in participant_rows if row.get("name")))
        transcript = render_markdown(chat, base.knowledge_base_name, participants, messages, exported_at)
        if export_format == "markdown":
            if len(transcript.encode("utf-8")) > _MAX_EXPORT_BYTES:
                raise AppException("共享会话文本过大，无法复制", status_code=413)
            return {"markdown": transcript, "filename": filename}
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("session.v4.jsonl", session_log(chat, messages))
            archive.writestr("messages.json", json.dumps(
                messages_payload(chat, base.knowledge_base_name, participants, messages, exported_at),
                ensure_ascii=False, indent=2,
            ) + "\n")
            archive.writestr("共享记录.md", transcript)
        encoded = b64encode(out.getvalue())
        if len(encoded) > _MAX_EXPORT_BYTES:
            raise AppException("共享会话归档过大，无法下载", status_code=413)
        return {"archive": encoded.decode("ascii"), "filename": filename}
