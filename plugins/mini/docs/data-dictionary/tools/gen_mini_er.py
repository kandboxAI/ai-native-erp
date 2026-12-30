#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从当前 PostgreSQL 目录生成 mini 的 ER 图。

这个脚本只读取 PostgreSQL 系统目录，不读取旧的教育版 dd_spec.py。默认通过
Docker 中的 PostgreSQL 容器读取本地开发库；生产或其他环境可以用同样的参数
指定容器、数据库和租户 schema。
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import shutil
import subprocess
from pathlib import Path


AUDIT_FIELDS = {
    "created_at",
    "created_by",
    "updated_at",
    "updated_by",
    "deleted_at",
    "deleted_by",
    "operator_id",
    "flex_form",
}
EXCLUDED_TABLES = {
    "auth_alembic_version",
    "auth_model_version",
    "alembic_version",
}

# 领域是 mini 当前数据库的语义边界。顺序同时决定页面导航顺序。
DOMAIN_DEFS = [
    ("auth", "登录认证与租户目录"),
    ("org", "组织"),
    ("rbac", "用户与权限"),
    ("dict", "数据字典"),
    ("person", "人员与主体"),
    ("hr", "人事与工资"),
    ("project", "项目与回款"),
    ("finance", "资金与费用"),
    ("expense", "员工报销与软件费用"),
    ("workflow", "审批流程"),
    ("notify", "通知与公告"),
    ("ai", "AI 资源检索"),
    ("platform", "平台底座"),
]
DOMAIN_LABELS = dict(DOMAIN_DEFS)

ORG_TABLES = {"sys_org", "sys_department", "sys_position", "sys_setting"}
RBAC_PREFIXES = (
    "sys_menu",
    "sys_miniapp_",
    "sys_permission",
    "sys_role",
    "sys_user",
)
DICT_TABLES = {"sys_dict", "sys_dict_item"}
HR_TABLES = {
    "mini_attendance",
    "mini_employee",
    "mini_employee_user",
    "mini_pay_setting",
    "mini_payroll",
    "mini_payroll_allocation",
    "mini_payslip",
    "mini_salary",
    "mini_social_basis",
    "mini_social_plan",
    "mini_tax_bracket",
}
PROJECT_TABLES = {
    "mini_daily_report",
    "mini_milestone_task",
    "mini_requirement_task",
    "mini_task_dependency",
    "mini_material_version",
    "mini_contract",
    "mini_project",
    "mini_project_task",
    "mini_project_task_tag",
    "mini_project_task_participant",
    "mini_project_cost",
    "mini_receipt",
    "mini_receipt_plan",
}
FINANCE_TABLES = {
    "mini_account",
    "mini_bank_binding",
    "mini_bank_draft",
    "mini_bank_line",
    "mini_account_balance",
    "mini_cash_entry",
    "mini_fixed_cost",
    "mini_fixed_cost_charge",
    "mini_loan",
    "mini_loan_repayment",
    "mini_reimbursement",
}
EXPENSE_PREFIXES = (
    "mini_employee_expense_",
    "mini_software_claim",
)
PLATFORM_TABLES = {
    "audit_operation_log",
    "file_attachment",
    "int_outbox_event",
    "sys_job",
    "sys_todo",
    "sys_todo_assignee",
}


def classify_table(schema: str, table: str) -> str:
    if schema == "public" and table.startswith("auth_"):
        return "auth"
    if table in ORG_TABLES:
        return "org"
    if table in DICT_TABLES:
        return "dict"
    if table == "md_party" or table.startswith("md_"):
        return "person"
    if table in HR_TABLES:
        return "hr"
    if table in PROJECT_TABLES or table.startswith(("mini_project_", "mini_daily_report_")):
        return "project"
    if table in FINANCE_TABLES:
        return "finance"
    if table.startswith(EXPENSE_PREFIXES) or table == "mini_flex_field":
        return "expense"
    if table.startswith("wf_"):
        return "workflow"
    if table.startswith("ntf_"):
        return "notify"
    if table.startswith("ai_"):
        return "ai"
    if table in PLATFORM_TABLES:
        return "platform"
    if any(table.startswith(prefix) for prefix in RBAC_PREFIXES):
        return "rbac"
    raise ValueError(f"未归类的 mini 表：{schema}.{table}；请先补充领域映射")


def sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def load_catalog(args: argparse.Namespace) -> dict:
    tenant = args.tenant_schema
    excluded = ", ".join(sql_literal(x) for x in sorted(EXCLUDED_TABLES))
    tenant_literal = sql_literal(tenant)
    sql = f"""
WITH included AS (
    SELECT n.nspname AS schema_name,
           c.oid AS table_oid,
           c.relname AS table_name,
           COALESCE(obj_description(c.oid, 'pg_class'), '') AS table_comment
      FROM pg_class c
      JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE c.relkind = 'r'
       AND n.nspname IN ('public', {tenant_literal})
       AND c.relname <> ALL(ARRAY[{excluded}])
       AND c.relname NOT LIKE 'sys_model_%_version'
),
columns AS (
    SELECT i.schema_name,
           i.table_name,
           a.attnum AS ordinal_position,
           a.attname AS column_name,
           pg_catalog.format_type(a.atttypid, a.atttypmod) AS pg_type,
           NOT a.attnotnull AS is_nullable,
           COALESCE(col_description(i.table_oid, a.attnum), '') AS column_comment
      FROM included i
      JOIN pg_attribute a ON a.attrelid = i.table_oid
                         AND a.attnum > 0
                         AND NOT a.attisdropped
),
primary_keys AS (
    SELECT i.schema_name, i.table_name, a.attname AS column_name
      FROM included i
      JOIN pg_index x ON x.indrelid = i.table_oid AND x.indisprimary
      JOIN LATERAL unnest(x.indkey) WITH ORDINALITY k(attnum, position) ON TRUE
      JOIN pg_attribute a ON a.attrelid = i.table_oid AND a.attnum = k.attnum
),
foreign_keys AS (
    SELECT src.schema_name AS source_schema,
           src.table_name AS source_table,
           sa.attname AS source_column,
           dst.schema_name AS target_schema,
           dst.table_name AS target_table,
           da.attname AS target_column,
           c.conname AS constraint_name,
           NOT sa.attnotnull AS source_nullable,
           CASE c.confdeltype
             WHEN 'a' THEN 'NO ACTION'
             WHEN 'r' THEN 'RESTRICT'
             WHEN 'c' THEN 'CASCADE'
             WHEN 'n' THEN 'SET NULL'
             WHEN 'd' THEN 'SET DEFAULT'
             ELSE 'UNKNOWN'
           END AS on_delete
      FROM pg_constraint c
      JOIN included src ON src.table_oid = c.conrelid
      JOIN included dst ON dst.table_oid = c.confrelid
      JOIN LATERAL unnest(c.conkey) WITH ORDINALITY sk(attnum, position) ON TRUE
      JOIN LATERAL unnest(c.confkey) WITH ORDINALITY tk(attnum, position)
        ON tk.position = sk.position
      JOIN pg_attribute sa ON sa.attrelid = c.conrelid AND sa.attnum = sk.attnum
      JOIN pg_attribute da ON da.attrelid = c.confrelid AND da.attnum = tk.attnum
     WHERE c.contype = 'f'
)
SELECT json_build_object(
    'tables', COALESCE((SELECT json_agg(json_build_object(
        'schema', schema_name,
        'name', table_name,
        'comment', table_comment
    ) ORDER BY schema_name, table_name) FROM included), '[]'::json),
    'columns', COALESCE((SELECT json_agg(json_build_object(
        'schema', schema_name,
        'table', table_name,
        'ordinal', ordinal_position,
        'name', column_name,
        'type', pg_type,
        'nullable', is_nullable,
        'comment', column_comment
    ) ORDER BY schema_name, table_name, ordinal_position) FROM columns), '[]'::json),
    'primary_keys', COALESCE((SELECT json_agg(json_build_object(
        'schema', schema_name,
        'table', table_name,
        'column', column_name
    ) ORDER BY schema_name, table_name, column_name) FROM primary_keys), '[]'::json),
    'foreign_keys', COALESCE((SELECT json_agg(json_build_object(
        'source_schema', source_schema,
        'source_table', source_table,
        'source_column', source_column,
        'target_schema', target_schema,
        'target_table', target_table,
        'target_column', target_column,
        'constraint_name', constraint_name,
        'source_nullable', source_nullable,
        'on_delete', on_delete
    ) ORDER BY source_schema, source_table, source_column, target_schema, target_table)
        FROM foreign_keys), '[]'::json)
)
"""
    if args.database_url:
        raise SystemExit("--database-url 暂不支持；请使用 Docker PostgreSQL 参数")
    docker = shutil.which("docker") or "docker"
    command = [
        docker,
        "exec",
        args.container,
        "psql",
        "-U",
        args.db_user,
        "-d",
        args.database,
        "-At",
        "-q",
        "-v",
        "ON_ERROR_STOP=1",
        "-c",
        sql,
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return json.loads(result.stdout)


def short_text(value: str, fallback: str) -> str:
    value = re.sub(r"\s+", " ", (value or "")).strip()
    if not value:
        value = fallback
    value = re.split(r"[:：;；,，。.!！？]", value, maxsplit=1)[0].strip()
    return value[:8] or fallback[:8]


def map_type(pg_type: str) -> str:
    normalized = pg_type.lower()
    if normalized.startswith(("character varying", "character(", "character ", "varchar", "char(", "text")):
        return "text"
    if normalized.startswith("timestamp"):
        return "timestamp"
    if normalized.startswith(("numeric", "decimal")):
        return "numeric"
    if normalized.startswith(("double precision", "real")):
        return "number"
    if normalized.startswith(("smallint", "integer", "bigint", "smallserial", "serial", "bigserial")):
        return "integer"
    if normalized in {"boolean", "bool"}:
        return "boolean"
    if normalized.startswith(("json", "jsonb")):
        return "json"
    if normalized.startswith("date"):
        return "date"
    if normalized.startswith("time"):
        return "time"
    if normalized.startswith("uuid"):
        return "uuid"
    return re.sub(r"\s+", "_", normalized.split("(", 1)[0].replace('"', ""))[:24]


def mermaid_quote(value: str) -> str:
    return value.replace('"', "'").replace("\n", " ")


def make_model(catalog: dict, tenant_schema: str) -> dict:
    table_rows = catalog["tables"]
    column_rows = catalog["columns"]
    pk_set = {(x["schema"], x["table"], x["column"]) for x in catalog["primary_keys"]}
    tables = {}
    for row in table_rows:
        schema, name = row["schema"], row["name"]
        key = f"{schema}.{name}"
        domain = classify_table(schema, name)
        tables[key] = {
            "key": key,
            "schema": schema,
            "name": name,
            "domain": domain,
            "comment": row["comment"] or "",
            "label": short_text(row["comment"], name),
            "columns": [],
        }
    columns_by_table = {key: [] for key in tables}
    for row in column_rows:
        key = f"{row['schema']}.{row['table']}"
        if key not in columns_by_table:
            continue
        col = {
            "name": row["name"],
            "pgType": row["type"],
            "type": map_type(row["type"]),
            "nullable": bool(row["nullable"]),
            "comment": row["comment"] or "",
            "shortComment": short_text(row["comment"], row["name"]),
            "pk": (row["schema"], row["table"], row["name"]) in pk_set,
        }
        columns_by_table[key].append(col)
    for key, cols in columns_by_table.items():
        tables[key]["columns"] = cols

    fks = []
    for row in catalog["foreign_keys"]:
        source = f"{row['source_schema']}.{row['source_table']}"
        target = f"{row['target_schema']}.{row['target_table']}"
        if source not in tables or target not in tables:
            continue
        is_audit = row["source_column"] in AUDIT_FIELDS
        fk = {
            "source": source,
            "target": target,
            "sourceColumn": row["source_column"],
            "targetColumn": row["target_column"],
            "nullable": bool(row["source_nullable"]),
            "onDelete": row["on_delete"],
            "constraint": row["constraint_name"],
            "audit": is_audit,
        }
        fks.append(fk)
        if not is_audit:
            for col in tables[source]["columns"]:
                if col["name"] == row["source_column"]:
                    col["fk"] = True

    graph_fks = [fk for fk in fks if not fk["audit"]]
    for table in tables.values():
        for col in table["columns"]:
            col.setdefault("fk", False)
            col["visible"] = col["name"] not in AUDIT_FIELDS

    domains = []
    for domain_id, label in DOMAIN_DEFS:
        own = sorted(table["key"] for table in tables.values() if table["domain"] == domain_id)
        initial = set(own)
        for fk in graph_fks:
            if fk["source"] not in own:
                continue
            target = tables[fk["target"]]
            # sys_org、sys_user、md_party 的归属领域固定，非归属领域不自动带入。
            if target["name"] in {"sys_org", "sys_user", "md_party"} and target["domain"] != domain_id:
                continue
            initial.add(fk["target"])
        domains.append({
            "id": domain_id,
            "label": label,
            "tables": own,
            "initial": sorted(initial),
        })

    neighbors = {key: [] for key in tables}
    for fk in graph_fks:
        neighbors[fk["source"]].append({"table": fk["target"], "column": fk["sourceColumn"], "direction": "引用"})
        neighbors[fk["target"]].append({"table": fk["source"], "column": fk["sourceColumn"], "direction": "被引用"})
    for key in neighbors:
        unique = {(x["table"], x["column"], x["direction"]): x for x in neighbors[key]}
        neighbors[key] = sorted(unique.values(), key=lambda x: (x["table"], x["column"], x["direction"]))

    overview_edges = sorted({(tables[fk["source"]]["domain"], tables[fk["target"]]["domain"]) for fk in graph_fks if tables[fk["source"]]["domain"] != tables[fk["target"]]["domain"]})
    return {
        "database": "erp_foundation",
        "tenantSchema": tenant_schema,
        "generatedAt": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "auditFields": sorted(AUDIT_FIELDS),
        "stats": {
            "tableCount": len(tables),
            "publicTableCount": sum(1 for t in tables.values() if t["schema"] == "public"),
            "tenantTableCount": sum(1 for t in tables.values() if t["schema"] == tenant_schema),
            "foreignKeyCount": len(catalog["foreign_keys"]),
            "visibleForeignKeyCount": len(graph_fks),
            "domainCount": len(DOMAIN_DEFS),
        },
        "domains": domains,
        "tables": tables,
        "foreignKeys": graph_fks,
        "neighbors": neighbors,
        "overviewEdges": [list(edge) for edge in overview_edges],
    }


def mermaid_entity(table: dict, expanded: bool, domain_id: str) -> list[str]:
    cross = table["domain"] != domain_id
    suffix = "，其他领域" if cross else ""
    label = mermaid_quote(f"{table['name']}（{table['label']}{suffix}）")
    lines = [f'    {table["name"]}["{label}"]']
    if not expanded:
        return lines
    visible = [col for col in table["columns"] if col["visible"]]
    if not visible:
        return lines
    lines = [f'    {table["name"]}["{label}"] {{']
    for col in visible:
        flags = []
        if col.get("pk"):
            flags.append("PK")
        elif col.get("fk"):
            flags.append("FK")
        flag_text = " ".join(flags)
        note = mermaid_quote(col["shortComment"])
        lines.append(f'        {col["type"]} {col["name"]}{(" " + flag_text) if flag_text else ""} "{note}"')
    lines.append("    }")
    return lines


def mermaid_source(model: dict, domain_id: str, visible: set[str], expanded: set[str]) -> str:
    tables = model["tables"]
    lines = ["erDiagram"]
    for key in sorted(visible):
        lines.extend(mermaid_entity(tables[key], key in expanded, domain_id))
    for fk in model["foreignKeys"]:
        if fk["source"] not in visible or fk["target"] not in visible:
            continue
        parent = tables[fk["target"]]["name"]
        child = tables[fk["source"]]["name"]
        child_cardinality = "o{" if fk["nullable"] else "|{"
        lines.append(f'    {parent} ||--{child_cardinality} {child} : "{mermaid_quote(fk["sourceColumn"])}"')
    return "\n".join(lines)


def mermaid_overview(model: dict) -> str:
    lines = ["flowchart LR"]
    for domain_id, label in DOMAIN_DEFS:
        count = next(x["label"] for x in model["domains"] if x["id"] == domain_id)
        table_count = len(next(x["tables"] for x in model["domains"] if x["id"] == domain_id))
        lines.append(f'    d_{domain_id}["{mermaid_quote(count)}<br/>{table_count} 张表"]')
    for source, target in model["overviewEdges"]:
        lines.append(f"    d_{source} -.-> d_{target}")
    return "\n".join(lines)


def render_html(model: dict) -> str:
    data_json = json.dumps(model, ensure_ascii=False, separators=(",", ":"))
    stats = model["stats"]
    tabs = ['<button class="tab" data-id="overview" aria-selected="true">总览</button>']
    panels = ['<section class="panel" id="p-overview"><h2>业务领域总览</h2><p class="desc">按 mini 当前数据库的领域拆分；箭头表示跨领域外键依赖。总览不展开实体字段。</p><div class="tools"><button class="fit-btn">原始大小</button></div><div class="diagram fit"><pre class="mermaid" data-kind="overview"></pre></div></section>']
    for domain in model["domains"]:
        tabs.append(f'<button class="tab" data-id="{domain["id"]}">{html.escape(domain["label"])}<span>{len(domain["tables"])}</span></button>')
        panels.append(
            f'''<section class="panel" id="p-{domain["id"]}" hidden>
<h2>{html.escape(domain["label"])}</h2>
<p class="desc">初始图包含本领域表及规则允许的直接跨领域引用；“其他领域”实体默认只显示节点，加入后展开字段。</p>
<div class="expand-tools"><span class="expand-status"></span><button class="remove-selected" disabled>删除选中表</button><button class="reset-btn" data-domain="{domain["id"]}">恢复初始视图</button></div>
<div class="relation-picker" hidden><div class="picker-header"><strong>直接关联表</strong><button class="close-picker" data-domain="{domain["id"]}">关闭</button></div><p class="picker-desc"></p><div class="relation-list"></div></div>
<div class="field-detail" hidden></div>
<div class="tools"><button class="fit-btn">原始大小</button></div><div class="diagram fit"><pre class="mermaid"></pre></div>
</section>'''
        )
    css = r'''
:root { --bg:#f7f7f5; --panel:#fff; --text:#1f2328; --muted:#5f6368; --line:#dcdcd7; --accent:#2f6fb5; --accent-soft:#e8f0fa; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { --bg:#16181b; --panel:#1e2125; --text:#e6e6e3; --muted:#a2a6ab; --line:#33373c; --accent:#7fb0e8; --accent-soft:#22303f; } }
* { box-sizing:border-box; } body { margin:0; background:var(--bg); color:var(--text); font:15px/1.6 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif; }
header { width:100%; padding:20px 24px 8px; } h1 { font-size:22px; margin:0 0 4px; } header p { margin:0; color:var(--muted); }
nav { position:sticky; top:0; z-index:2; background:var(--bg); border-bottom:1px solid var(--line); } .tabs { display:flex; gap:6px; overflow-x:auto; width:100%; padding:10px 24px; }
.tab { flex:none; border:1px solid var(--line); background:var(--panel); color:var(--text); border-radius:999px; padding:5px 12px; cursor:pointer; font-size:14px; } .tab span { margin-left:6px; color:var(--muted); font-size:12px; } .tab[aria-selected="true"] { background:var(--accent-soft); border-color:var(--accent); color:var(--accent); }
main { width:100%; padding:16px 24px; } .panel { background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:16px; } .panel h2 { margin:0 0 4px; font-size:18px; } .desc { color:var(--muted); margin:0 0 12px; }
.diagram { overflow:auto; border:1px solid var(--line); border-radius:8px; padding:8px; background:var(--bg); min-height:120px; } .diagram svg { max-width:none !important; height:auto; font-size:11px !important; } .diagram.fit svg { max-width:100% !important; } .diagram .entity-clickable { cursor:pointer; }
.tools { display:flex; justify-content:flex-end; gap:8px; margin:-4px 0 8px; } button { border:1px solid var(--line); background:var(--panel); color:var(--text); border-radius:6px; padding:3px 10px; cursor:pointer; font-size:13px; } button:hover { border-color:var(--accent); color:var(--accent); } button:disabled { cursor:not-allowed; opacity:.55; }
.expand-tools { display:flex; gap:8px; align-items:center; margin:0 0 8px; color:var(--muted); font-size:13px; } .expand-status { flex:1; } .relation-picker,.field-detail { border:1px solid var(--accent); background:var(--accent-soft); border-radius:8px; padding:10px; margin:8px 0 12px; } .picker-header,.field-detail-header { display:flex; align-items:center; justify-content:space-between; gap:8px; } .picker-desc,.field-detail-note { color:var(--muted); font-size:13px; margin:4px 0 8px; }
.relation-list { display:flex; flex-direction:column; gap:5px; max-height:260px; overflow:auto; } .relation-row { display:flex; align-items:center; justify-content:space-between; gap:8px; background:var(--panel); border:1px solid var(--line); border-radius:6px; padding:5px 8px; } .relation-label { color:var(--muted); font-size:12px; } .field-detail-table { overflow:auto; max-height:420px; border:1px solid var(--line); border-radius:6px; } table { width:100%; border-collapse:collapse; margin-top:8px; font-size:14px; min-width:720px; } th,td { text-align:left; padding:6px 8px; border-bottom:1px solid var(--line); vertical-align:top; } th { color:var(--muted); font-weight:600; } code { font-size:13px; }
'''
    js = r'''
import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs";
const ER_DATA = __ER_DATA__;
const dark = matchMedia("(prefers-color-scheme: dark)").matches;
mermaid.initialize({ startOnLoad:false, theme: dark ? "dark" : "default", securityLevel:"strict", maxTextSize:300000, maxEdges:5000, er:{ useMaxWidth:false }, flowchart:{ useMaxWidth:false } });
const states = new Map();
const rendered = new Set();
for (const domain of ER_DATA.domains) states.set(domain.id, { visible:new Set(domain.initial), expanded:new Set(domain.tables), selected:null });
const table = key => ER_DATA.tables[key];
const label = key => `${table(key).name}（${table(key).label}）`;
function esc(value) { return String(value ?? "").replaceAll('"', "'").replaceAll("\n", " "); }
function entitySource(t, expanded, domainId) {
  const suffix = t.domain !== domainId ? "，其他领域" : "";
  const lines = [`    ${t.name}["${esc(t.name)}（${esc(t.label)}${suffix}）"]`];
  if (!expanded) return lines;
  const columns = t.columns.filter(c => c.visible);
  if (!columns.length) return lines;
  lines[0] += " {";
  for (const c of columns) {
    const flags = c.pk ? " PK" : c.fk ? " FK" : "";
    lines.push(`        ${c.type} ${c.name}${flags} "${esc(c.shortComment)}"`);
  }
  lines.push("    }");
  return lines;
}
function domainSource(domainId) {
  const state = states.get(domainId); const lines = ["erDiagram"];
  for (const key of [...state.visible].sort()) lines.push(...entitySource(table(key), state.expanded.has(key), domainId));
  for (const fk of ER_DATA.foreignKeys) {
    if (!state.visible.has(fk.source) || !state.visible.has(fk.target)) continue;
    const card = fk.nullable ? "o{" : "|{";
    lines.push(`    ${table(fk.target).name} ||--${card} ${table(fk.source).name} : "${esc(fk.sourceColumn)}"`);
  }
  return lines.join("\n");
}
function overviewSource() {
  const lines = ["flowchart LR"];
  for (const d of ER_DATA.domains) lines.push(`    d_${d.id}["${esc(d.label)}<br/>${d.tables.length} 张表"]`);
  for (const [source, target] of ER_DATA.overviewEdges) lines.push(`    d_${source} -.-> d_${target}`);
  return lines.join("\n");
}
function findEntityName(group) {
  const id = group.getAttribute("id") || "";
  const names = Object.values(ER_DATA.tables).map(t => t.name);
  const fromId = names.find(name => id.includes(name)); if (fromId) return Object.keys(ER_DATA.tables).find(k => table(k).name === fromId);
  const text = group.textContent || ""; return Object.keys(ER_DATA.tables).find(k => text.includes(table(k).name)) || null;
}
function wireEntityActions(panel, domainId) {
  const svg = panel.querySelector(".diagram svg"); if (!svg || domainId === "overview") return;
  svg.querySelectorAll("g").forEach(group => { const key = findEntityName(group); if (key) group.classList.add("entity-clickable"); });
  svg.addEventListener("click", event => { let node = event.target; while (node && node !== svg) { if (node.tagName?.toLowerCase() === "g") { const key = findEntityName(node); if (key) { inspectTable(domainId, key); return; } } node = node.parentElement; } });
}
function updateStatus(domainId) {
  const panel = document.getElementById(`p-${domainId}`); const state = states.get(domainId); const domain = ER_DATA.domains.find(d => d.id === domainId);
  panel.querySelector(".expand-status").textContent = `当前显示 ${state.visible.size} 张表；本领域 ${domain.tables.length} 张，点击实体可查看字段和直接关联表。`;
  const remove = panel.querySelector(".remove-selected"); remove.disabled = !state.selected || !state.visible.has(state.selected); remove.onclick = () => { if (state.selected) { state.visible.delete(state.selected); state.expanded.delete(state.selected); renderPanel(domainId); } };
}
function updateDetail(domainId) {
  const panel = document.getElementById(`p-${domainId}`); const state = states.get(domainId); const box = panel.querySelector(".field-detail"); const key = state.selected;
  if (!key) { box.hidden = true; return; }
  const t = table(key); box.hidden = false; box.replaceChildren();
  const header = document.createElement("div"); header.className = "field-detail-header"; header.innerHTML = `<strong>${esc(t.name)}（${esc(t.label)}）</strong><span class="field-detail-note">${esc(t.schema)} · ${esc(t.comment || "无表注释")}</span>`; box.append(header);
  const wrap = document.createElement("div"); wrap.className = "field-detail-table"; const tbl = document.createElement("table"); tbl.innerHTML = "<thead><tr><th>字段</th><th>数据库类型</th><th>约束</th><th>可空</th><th>数据库注释</th></tr></thead>";
  const body = document.createElement("tbody"); for (const c of t.columns) { const tr = document.createElement("tr"); const flags = [c.pk ? "PK" : "", c.fk ? "FK" : ""].filter(Boolean).join(" "); tr.innerHTML = `<td><code>${esc(c.name)}</code></td><td>${esc(c.pgType)}</td><td>${flags || "—"}</td><td>${c.nullable ? "是" : "否"}</td><td>${esc(c.comment || "")}</td>`; body.append(tr); } tbl.append(body); wrap.append(tbl); box.append(wrap);
}
function updatePicker(domainId) {
  const panel = document.getElementById(`p-${domainId}`); const state = states.get(domainId); const picker = panel.querySelector(".relation-picker"); const list = panel.querySelector(".relation-list"); list.replaceChildren();
  if (!state.selected) { picker.hidden = true; return; } picker.hidden = false; const selected = table(state.selected); panel.querySelector(".picker-desc").textContent = `${selected.name} 的直接数据库外键关系；操作只影响当前领域图。`;
  const neighbors = ER_DATA.neighbors[state.selected] || []; if (!neighbors.length) { const p = document.createElement("p"); p.className = "relation-label"; p.textContent = "没有可显示的业务外键关系。"; list.append(p); return; }
  for (const n of neighbors) { const row = document.createElement("div"); row.className = "relation-row"; const text = document.createElement("span"); text.innerHTML = `<strong>${esc(table(n.table).name)}</strong>（${esc(table(n.table).label)}） <span class="relation-label">${esc(n.direction)} · ${esc(n.column)} · ${esc(table(n.table).domain)}</span>`; const action = document.createElement("button"); const inGraph = state.visible.has(n.table); action.textContent = inGraph ? "从图中删除" : "加入图"; action.onclick = () => { if (inGraph) { state.visible.delete(n.table); state.expanded.delete(n.table); } else { state.visible.add(n.table); state.expanded.add(n.table); } renderPanel(domainId); }; row.append(text, action); list.append(row); }
}
function inspectTable(domainId, key) { const state = states.get(domainId); state.selected = key; updateStatus(domainId); updateDetail(domainId); updatePicker(domainId); document.getElementById(`p-${domainId}`).querySelector(".field-detail").scrollIntoView({ behavior:"smooth", block:"nearest" }); }
async function renderPanel(id) {
  const panel = document.getElementById(`p-${id}`); if (!panel) return; const pre = panel.querySelector(".mermaid"); pre.textContent = id === "overview" ? overviewSource() : domainSource(id); await mermaid.run({ nodes:[pre] }); rendered.add(id); wireEntityActions(panel, id); if (id !== "overview") { updateStatus(id); updateDetail(id); updatePicker(id); }
}
document.querySelectorAll(".tab").forEach(tab => tab.addEventListener("click", () => show(tab.dataset.id)));
document.querySelectorAll(".reset-btn").forEach(btn => btn.addEventListener("click", () => { const d = ER_DATA.domains.find(x => x.id === btn.dataset.domain); states.set(d.id, { visible:new Set(d.initial), expanded:new Set(d.tables), selected:null }); renderPanel(d.id); }));
document.querySelectorAll(".close-picker").forEach(btn => btn.addEventListener("click", () => { document.getElementById(`p-${btn.dataset.domain}`).querySelector(".relation-picker").hidden = true; }));
document.querySelectorAll(".fit-btn").forEach(btn => btn.addEventListener("click", () => { const d = btn.parentElement.nextElementSibling; const fit = d.classList.toggle("fit"); btn.textContent = fit ? "原始大小" : "适应宽度"; }));
async function show(id) { document.querySelectorAll(".panel").forEach(p => p.hidden = p.id !== `p-${id}`); document.querySelectorAll(".tab").forEach(t => t.setAttribute("aria-selected", t.dataset.id === id)); if (!rendered.has(id)) await renderPanel(id); try { localStorage.setItem("er-tab", id); } catch (e) {} }
let start = "overview"; try { start = localStorage.getItem("er-tab") || "overview"; } catch (e) {} show(document.getElementById(`p-${start}`) ? start : "overview");
'''.replace("__ER_DATA__", data_json)
    header = f"<header><h1>mini 数据模型 ER 图</h1><p>{stats['tableCount']} 张表（{html.escape(model['tenantSchema'])}：{stats['tenantTableCount']}，public 认证：{stats['publicTableCount']}）· {stats['domainCount']} 个业务领域 · 外键 {stats['foreignKeyCount']} 条（业务关系 {stats['visibleForeignKeyCount']} 条）· 目录快照 {html.escape(model['generatedAt'])}。图中保留数据库物理表名；新库业务表统一使用 `mini_*` 前缀。点击实体查看完整字段。</p></header>"
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>mini 数据模型 ER 图</title><style>{css}</style></head><body>{header}<nav><div class="tabs">{"".join(tabs)}</div></nav><main>{"".join(panels)}</main><script type="module">{js}</script></body></html>'''


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parent.parent / "er-diagram.html")
    parser.add_argument("--tenant-schema", default=os.environ.get("MINI_ER_TENANT_SCHEMA", "t_mini"))
    parser.add_argument("--container", default=os.environ.get("MINI_ER_DOCKER_CONTAINER", "ai-native-erp-postgres-1"))
    parser.add_argument("--database", default=os.environ.get("MINI_ER_DATABASE", "erp_foundation"))
    parser.add_argument("--db-user", default=os.environ.get("MINI_ER_DB_USER", "erp"))
    parser.add_argument("--database-url", help="保留参数位；当前生成器使用 Docker PostgreSQL")
    args = parser.parse_args()
    catalog = load_catalog(args)
    model = make_model(catalog, args.tenant_schema)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render_html(model), encoding="utf-8")
    print(json.dumps({"output": str(args.output), **model["stats"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
