# -*- coding: utf-8 -*-
"""由数据字典定义（dd_spec.py）生成后端 SQLModel 表模型（重建基线用，一次性生成，之后以代码为准手工维护）。

用法（在 data-dictionary 目录）：python3 tools/gen_models.py <backend 目录>
"""
import os, re, sys
from collections import OrderedDict

sys.path.insert(0, os.path.dirname(__file__))
import gen_dd as G  # noqa: E402

BACKEND = sys.argv[1]

# 表 → 模块中的模型文件（相对 backend/app）
def target_file(n, t):
    d = t["domain"]
    if d == "location": return "modules/location/models.py"
    if d == "auth": return "auth/models.py"
    fixed = {
        "sys_org": "organization", "sys_department": "department",
        "sys_setting": "system_setting", "sys_user": "user_profile", "sys_user_org": "user_profile",
        "sys_role": "role", "sys_user_role": "user_role", "sys_permission": "permission",
        "sys_role_permission": "role_permission", "sys_menu": "menu", "sys_user_favorite": "menu", "sys_role_menu": "role_menu",
        "sys_miniapp_menu": "miniapp_menu", "sys_user_miniapp_favorite": "miniapp_menu",
        "sys_role_miniapp_menu": "role_miniapp_menu",
        "sys_dict": "dictionary", "sys_dict_item": "dictionary_item",
        "md_supplier": "supplier", "md_supplier_bank_account": "supplier", "md_supplier_category": "supplier_category",
        "edu_leave_request": "student_leave", "audit_operation_log": "operation_log", "int_outbox_event": "message_bus",
        "ntf_notice": "notice_announcement", "ntf_notice_target": "notice_announcement", "ntf_notice_read": "notice_announcement",
    }
    if n in fixed: return f"modules/{fixed[n]}/models.py"
    if n == "edu_schedule_change": return "modules/education/schedule_change_models.py"
    by_domain = {
        "person": "modules/masterdata/models.py",
        "calendar": "modules/education/models.py", "student": "modules/education/models.py",
        "class": "modules/education/models.py", "teacher": "modules/education/models.py",
        "schedule": "modules/education/models.py", "attendance": "modules/education/models.py",
        "guardian": "modules/education/models.py", "score": "modules/education/grade_models.py",
        "admission": "modules/admission/models.py", "fee": "modules/fee/models.py",
        "inventory": "modules/inventory/models.py", "workflow": "modules/workflow/models.py",
        "notify": "modules/notification_center/models.py",
    }
    if d == "evaluation":
        return "modules/education/lesson_evaluation_models.py" if "lesson_evaluation" in n else "modules/education/satisfaction_models.py"
    return by_domain[d]


def class_name(n):
    return "".join(p.capitalize() for p in n.split("_"))


PY = {"uuid": "UUID", "ref": "UUID", "no": "str", "key": "str", "name": "str", "title": "str", "str": "str", "url": "str",
      "code": "str", "text": "str", "date": "date", "ts": "datetime", "money": "Decimal", "coordinate": "Decimal", "qty": "Decimal", "rate": "Decimal",
      "int": "int", "bool": "bool", "json": "Any", "time": "time"}
LEN = {"no": 64, "key": 128, "name": 128, "title": 256, "url": 1024, "code": 64}
TRUE_BOOLS = ("is_active", "is_visible", "is_enabled_by_user", "is_tenant_extensible")
RESERVED = {"metadata", "registry"}


def col_comment(c):
    return (c["label"] + ("；字典 " + c["arg"] if c["kind"] == "code" else "") + ("；快照" if c["snapshot"] else "")
            + ("；敏感：" + G.SENS[c["sens"]] if c["sens"] else "") + ("；" + c["note"] if c["note"] else ""))


def fk_target(tbl):
    t = G.TABLES[tbl]
    return ("public." if t["schema"] == "public" else "") + f"{tbl}.{G.ref_target(tbl)}"


def gen_field(n, t, c):
    name, k = c["name"], c["kind"]
    prof = t["profile"]
    auth = prof in ("auth", "auth_log")
    # 标准字段
    if name == "id" and t["pk"] == "id": return "UUID", "id_field()"
    covered = any(u and u[0] == name for u in t["uniques"])  # 已被唯一索引前导列覆盖，不再建单列索引
    if name == "org_id" and c["std"]: return "UUID", "org_field(index=False)" if covered else "org_field()"
    if name == "created_at" and c["std"]: return "datetime", "created_at_field()"
    if name == "updated_at" and c["std"]: return "datetime", "updated_at_field()"
    if name == "deleted_at" and c["std"]: return "datetime | None", "deleted_at_field()"
    if name in ("created_by", "updated_by", "deleted_by") and c["std"]:
        target = ', target="public.auth_user.id"' if auth else ""
        return "UUID | None", f'audit_user_field({col_comment(c)!r}{target})'
    if name == "flex_form" and c["std"]:
        return "dict[str, Any]", f"flex_form_field({col_comment(c)!r})"
    # 业务字段
    py = PY[k]
    comment = col_comment(c)
    if k == "bool" and c["required"]:
        return "bool", f"bool_field({comment!r}, default={name in TRUE_BOOLS})"
    args = []
    if t["pk"] == name:
        args.append("primary_key=True")
    if k == "ref":
        args.append(f'foreign_key="{fk_target(c["arg"])}"')
        if t["pk"] != name and name not in G.__dict__.get("AUDIT_COLS", ()) and not any(u and u[0] == name for u in t["uniques"]):
            args.append("index=True")
    if k == "int" and c["required"] and name.endswith("_count"):
        args.insert(0, "default=0")
        kw_default = True
    if k == "str": args.append(f"max_length={c['arg']}")
    elif k in LEN: args.append(f"max_length={LEN[k]}")
    sa_type = {"text": "Text", "ts": "DateTime(timezone=True)", "money": "Numeric(18, 2)", "coordinate": "Numeric(10, 7)", "qty": "Numeric(18, 3)",
               "rate": "Numeric(9, 4)", "json": "JSONB"}.get(k)
    if sa_type: args.append(f"sa_type={sa_type}")
    args.append(f"nullable={not c['required']}")
    if not c["required"]:
        args.insert(0, "default=None")
        py = f"{py} | None"
    kw = {"comment": comment}
    if k == "int" and c["required"] and name.endswith("_count"):
        args.append('sa_column_kwargs={"server_default": text("0"), "comment": ' + repr(comment) + '}')
        return py, "Field(" + ", ".join(args) + ")"
    if name in RESERVED:
        raise SystemExit(f"{n}.{name} 与 SQLModel 保留名冲突")
    args.append(f"sa_column_kwargs={kw!r}")
    return py, "Field(" + ", ".join(args) + ")"


def gen_table(n, t):
    L = [f"class {class_name(n)}(SQLModel, table=True):",
         f'    """{t["label"]}：一行为{t["grain"]}。"""', "",
         f'    __tablename__ = "{n}"']
    targs = []
    for u in t["uniques"]:
        nm = f"uk_{n}_" + "_".join(u)
        if len(nm) > 63: nm = nm[:63]
        where = ', postgresql_where=text("deleted_at is null")' if t["soft"] else ""
        nnd = ", postgresql_nulls_not_distinct=True" if n in G.NND_TABLES else ""
        targs.append(f'Index("{nm}", ' + ", ".join(f'"{x}"' for x in u) + f", unique=True{nnd}{where})")
    tcomment = t["label"] + "：一行为" + t["grain"] + "。" + (t["desc"] or "")
    opts = {"comment": tcomment}
    if t["schema"] == "public": opts["schema"] = "public"
    L.append("    __table_args__ = (" + "".join(f"\n        {x}," for x in targs) + f"\n        {opts!r},\n    )")
    L.append("")
    for c in t["all"]:
        py, fld = gen_field(n, t, c)
        L.append(f"    {c['name']}: {py} = {fld}")
    return "\n".join(L)


G.AUDIT_COLS = ("created_by", "updated_by", "deleted_by")
files = OrderedDict()
for n, t in G.TABLES.items():
    files.setdefault(target_file(n, t), []).append(n)

for rel, names in files.items():
    body = [gen_table(n, G.TABLES[n]) for n in names]
    src = "\n\n\n".join(body)
    imports = ["from datetime import date, datetime, time", "from decimal import Decimal", "from typing import Any",
               "from uuid import UUID", "", "from sqlalchemy import DateTime, Index, Numeric, Text, text",
               "from sqlalchemy.dialects.postgresql import JSONB", "from sqlmodel import Field, SQLModel", "",
               "from app.framework.db.models import (", "    audit_user_field,", "    bool_field,", "    created_at_field,",
               "    deleted_at_field,", "    flex_form_field,", "    id_field,", "    org_field,",
               "    updated_at_field,", ")"]
    header = ('"""表模型（' + "、".join(names) + '）。\n\n'
              '初始版本由 docs/foundation-platform/data-dictionary/tools/gen_models.py 按数据字典生成，之后以本文件为准维护。\n"""\n\n')
    content = header + "\n".join(imports) + "\n\n\n" + src + "\n"
    # 去掉未使用的导入，保持 ruff 干净
    used = lambda sym: re.search(r"\b" + re.escape(sym) + r"\b", src) is not None
    for sym in ["date", "time", "Decimal", "Any", "DateTime", "Index", "Numeric", "Text", "text", "JSONB",
                "audit_user_field", "bool_field", "created_at_field", "deleted_at_field", "flex_form_field", "id_field",
                "org_field", "updated_at_field"]:
        if not used(sym):
            content = re.sub(rf"^    {sym},\n", "", content, flags=re.M)
            content = re.sub(rf"(^from [^\n]* import [^\n]*?)\b{sym}, ", r"\1", content, flags=re.M)
            content = re.sub(rf"(^from [^\n]* import [^\n]*?), {sym}\b", r"\1", content, flags=re.M)
            content = re.sub(rf"^from [^\n]* import {sym}\n", "", content, flags=re.M)
    path = os.path.join(BACKEND, "app", rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w", encoding="utf-8").write(content)
    print(f"{rel}: {len(names)}")


# ───────── 内置字典（全局字典开库导入；租户字典开通租户时复制） ─────────
L = ['"""内置字典：所有 `_code` 字段的取值。',
     "",
     "初始版本由 docs/foundation-platform/data-dictionary/tools/gen_models.py 按数据字典生成，之后以本文件为准维护。",
     "每个租户 schema 一份完整字典，开通租户时生成、升级时同步内置项（is_builtin）。",
     "- scope=global：平台统一维护，学校不可扩展（is_tenant_extensible = false）；",
     "- scope=tenant：学校可以增加自己的字典项（is_tenant_extensible = true）。",
     '"""',
     "",
     "BUILTIN_DICTS: list[dict] = ["]
for code, (name, scope, items) in G.S.DICTS.items():
    pairs = ", ".join(f"({k!r}, {v!r})" for k, v in (x.split(":", 1) for x in items.split(";")))
    L.append(f"    {{'dict_code': {code!r}, 'dict_name': {name!r}, 'scope': {scope!r}, 'items': [{pairs}]}},")
L.append("]")
path = os.path.join(BACKEND, "app", "modules", "dictionary", "builtin_dicts.py")
open(path, "w", encoding="utf-8").write("\n".join(L) + "\n")
print("modules/dictionary/builtin_dicts.py:", len(G.S.DICTS))
