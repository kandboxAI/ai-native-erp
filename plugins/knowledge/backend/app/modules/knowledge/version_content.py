"""版本内容指纹；引擎基线与 ERP 草稿使用同一冻结规则。"""

import hashlib
import json


def digest(values):
    return hashlib.sha256(json.dumps(values, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def version_hash(row):
    values = {key: getattr(row, key) for key in (
        "document_name", "content", "source_kind_key", "file_id", "file_hash_snapshot", "change_reason", "base_source_hash_snapshot",
    )}
    # 旧版本保持原指纹；恢复产生的新版本同时冻结恢复来源。
    restored_from = getattr(row, "restored_from_version_id", None)
    if restored_from is not None:
        values["restored_from_version_id"] = restored_from
    return digest(values)
