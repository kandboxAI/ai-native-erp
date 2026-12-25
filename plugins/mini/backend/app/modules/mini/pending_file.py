"""经营插件读取待绑定原件；完整性校验沿用底座已有的待绑定读取。"""
from app.core.exceptions import AppException
from app.modules.file.service import service as files


async def described_pending(session, file_ids, *, user, scene_code):
    """返回与准备清单相同的文件名字段；原件内容只用于核对，不进入结果。"""
    if user.org_id is None:
        raise AppException("当前账号未关联组织", status_code=403)
    items = []
    for file_id in file_ids:
        row, _content = await files.read_pending_for_ingest(
            session, file_id, user=user, org_id=user.org_id, scene_code=scene_code,
        )
        items.append({
            "id": str(row.id),
            "file_name": row.original_file_name,
            "content_type": row.content_type,
            "file_size": row.file_size,
            "content_md5": row.content_md5,
        })
    return items
