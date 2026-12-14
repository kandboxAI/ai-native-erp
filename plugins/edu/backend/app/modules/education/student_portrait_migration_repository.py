"""环境迁移显式调用的数据回填；仅兼容旧知识版本结构，不参与运行期画像读写。"""
from sqlalchemy import inspect, text


def restore_local_versions(connection):
    """新增可空 version_no/plain_text 后、删除 knowledge_version_id 前调用。

    由 Alembic op.get_bind() 提供当前租户连接；事务及 search_path 归迁移管理。
    原画像 ID、条目及来源外键不变；完整复制正文，按学生历史生成顺序编号。
    """
    columns = {c["name"] for c in inspect(connection).get_columns("edu_stu_portrait")}
    if not {"version_no", "plain_text"} <= columns:
        raise RuntimeError("请先新增可空的画像 version_no、plain_text 字段，再回填历史")
    if "knowledge_version_id" not in columns:
        return 0
    rows = connection.execute(text("""
        SELECT p.id, p.student_id, p.org_id, v.org_id AS version_org_id,
               v.content, d.org_id AS document_org_id, d.owner_key, d.owner_entity_id,
               row_number() OVER (PARTITION BY p.student_id
                   ORDER BY COALESCE(v.business_generated_at, p.created_at),
                            v.version_no NULLS FIRST, p.id) AS local_version_no
        FROM edu_stu_portrait p
        LEFT JOIN kb_document_version v ON v.id = p.knowledge_version_id
        LEFT JOIN kb_document d ON d.id = v.document_id
        ORDER BY p.student_id, local_version_no
    """)).mappings().all()
    # 先核对全部行，禁止缺失/跨学校/错误绑定时生成空白历史或删除原数据。
    for row in rows:
        if (not (row["content"] or "").strip()
                or row["version_org_id"] != row["org_id"]
                or row["document_org_id"] != row["org_id"]
                or row["owner_key"] != "student_portrait"
                or row["owner_entity_id"] != row["student_id"]):
            raise RuntimeError(f"画像 {row['id']} 的原知识版本缺失或归属不一致；停止迁移，请先核对")
    for row in rows:
        connection.execute(text("""
            UPDATE edu_stu_portrait SET version_no=:version_no, plain_text=:plain_text
            WHERE id=:id
        """), {"id": row["id"], "version_no": row["local_version_no"], "plain_text": row["content"]})
    return len(rows)
