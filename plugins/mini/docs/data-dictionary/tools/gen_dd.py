# -*- coding: utf-8 -*-
"""历史教育版设计产物生成器。

mini 的 ER 图不再由本文件生成；请使用同目录的 ``gen_mini_er.py``，它直接
读取当前 PostgreSQL 系统目录。保留本文件是为了兼容仍引用旧设计定义的
模型/测试辅助脚本。
"""
import os, re, sys, json, collections, html
sys.path.insert(0, os.path.dirname(__file__))
import dd_spec as S

OUT = sys.argv[1] if __name__ == "__main__" else None  # 被 gen_models.py 导入时只解析定义，不生成文件
DATE = "2026-10-06"
KIND = {"fact": ("事实", "记录业务事件，度量通常来自这里"), "dimension": ("维度", "用于筛选和分组的公共对象；连接时只作叶子，不作中转"),
        "bridge": ("桥接", "表达多对多或带有效期的归属关系"), "entity": ("实体", "业务对象本身"), "log": ("日志", "只追加的记录")}
SENS = {"P": "个人", "C": "机密"}

# ───────────── 解析 ─────────────
def parse_type(t):
    if t.startswith("ref:"): return ("ref", t[4:])
    if t.startswith("code:"): return ("code", t[5:])
    if t.startswith("str"): return ("str", int(t[3:]))
    return (t, None)

SQLT = {"uuid": "uuid", "no": "varchar(64)", "key": "varchar(128)", "name": "varchar(128)", "title": "varchar(256)", "text": "text",
        "date": "date", "ts": "timestamptz", "money": "numeric(18,2)", "coordinate": "numeric(10,7)", "qty": "numeric(18,3)", "rate": "numeric(9,4)", "int": "integer",
        "bool": "boolean", "json": "jsonb", "time": "time", "url": "varchar(1024)", "ref": "uuid", "code": "varchar(64)", "vector": "vector"}

def col(name, typ, label, flags="", note="", std=False):
    k, arg = parse_type(typ)
    return dict(name=name, kind=k, arg=arg, sql=(f"varchar({arg})" if k == "str" else SQLT[k]), label=label,
                required="R" in flags, unique_t="U" in flags, unique_o="O" in flags,
                sens=("C" if "C" in flags else "P" if "P" in flags else None), snapshot="S" in flags, note=note, std=std)

TENANT_SCHEMA = "t_edu"  # 本地默认租户的 schema；每个租户一个 schema（t_<租户编号>）
NND_TABLES = {"inv_stock_balance"}  # 唯一键含可空维度（批次、货主），空值也参与唯一判断
TABLES = collections.OrderedDict()
for t in S.T_:
    cols = []
    for line in t["cols"].splitlines():
        if not line.strip(): continue
        p = (line.split("|") + ["", "", "", "", ""])[:5]
        cols.append(col(p[0].strip(), p[1].strip(), p[2].strip(), p[3].strip(), p[4].strip()))
    t["bcols"] = cols
    TABLES[t["name"]] = t
LABEL = {n: t["label"] for n, t in TABLES.items()}
PARTY_PK = {"md_person", "md_organization"}

def std_cols(t):
    prof, n = t["profile"], t["name"]
    out = []
    if n in PARTY_PK:
        out.append(col("party_id", "ref:md_party", "主体 ID", "R", "主键兼外键，引用 md_party.id", True))
    else:
        out.append(col("id", "uuid", "主键", "R", "UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底", True))
    if prof in ("auth", "auth_log"):
        out.append(col("created_at", "ts", "创建时间", "R", "", True))
        if prof == "auth":
            out.append(col("created_by", "ref:auth_user", "创建人", "", "引用登录账号；系统任务写入时为空", True))
            out.append(col("updated_at", "ts", "修改时间", "R", "", True))
            out.append(col("updated_by", "ref:auth_user", "修改人", "", "引用登录账号", True))
            out.append(col("flex_form", "json", "扩展字段", "R", "账号级扩展信息，与租户无关；学校自定义的用户字段在 sys_user.flex_form；默认 {}", True))
        return out
    # 每个租户一个 schema，业务表不含 tenant_id
    if t["org"]:
        out.append(col("org_id", "ref:sys_org", "所属组织", "R", "学校或校区；数据范围按它过滤", True))
    out.append(col("created_at", "ts", "创建时间", "R", "", True))
    out.append(col("created_by", "ref:sys_user", "创建人", "", "系统任务创建时为空", True))
    if prof in ("master", "txn"):
        out.append(col("updated_at", "ts", "修改时间", "R", "", True))
        out.append(col("updated_by", "ref:sys_user", "修改人", "", "", True))
    if prof == "master":
        out.append(col("deleted_at", "ts", "删除时间", "", "软删除；有效数据为空", True))
        out.append(col("deleted_by", "ref:sys_user", "删除人", "", "与删除时间同时出现", True))
    if prof in ("master", "txn", "append"):
        out.append(col("flex_form", "json", "扩展字段", "R", "租户自定义字段，结构见动态表单定义；默认 {}", True))
    return out

for n, t in TABLES.items():
    s = std_cols(t)
    head = [c for c in s if c["name"] in ("id", "party_id", "org_id")]
    tail = [c for c in s if c not in head]
    names = {c["name"] for c in t["bcols"]}
    t["all"] = head + [c for c in t["bcols"] if c["name"] not in {h["name"] for h in head}] + [c for c in tail if c["name"] not in names]
    t["pk"] = "party_id" if n in PARTY_PK else "id"
    t["soft"] = t["profile"] == "master"
    t["schema_sql"] = "public" if t["schema"] == "public" else TENANT_SCHEMA

def ref_target(tbl):
    if tbl in PARTY_PK: return "party_id"
    return "id"

# 唯一约束
for n, t in TABLES.items():
    u = []
    for c in t["bcols"]:
        if c["unique_t"]: u.append((c["name"],))
        if c["unique_o"]: u.append(("org_id", c["name"]))
    u += [tuple(x) for x in t["unique"]]
    seen = []
    for x in u:
        if x not in seen: seen.append(x)
    t["uniques"] = seen

# 校验引用与字典
errors = []
for n, t in TABLES.items():
    for c in t["all"]:
        if c["kind"] == "ref" and c["arg"] not in TABLES: errors.append(f"{n}.{c['name']} -> {c['arg']}")
        if c["kind"] == "code" and c["arg"] not in S.DICTS: errors.append(f"{n}.{c['name']} dict {c['arg']}")
        if c["name"].endswith("_code") and c["kind"] != "code" and n not in ("sys_dict", "sys_dict_item"): errors.append(f"{n}.{c['name']} _code not dict")
        if c["name"].endswith("_id") and c["kind"] not in ("ref", "uuid"): errors.append(f"{n}.{c['name']} _id not uuid")
        if c["kind"] == "bool" and not re.match(r"^(is|has|can)_", c["name"]): errors.append(f"{n}.{c['name']} bool name")
if errors:
    print("ERRORS:\n" + "\n".join(errors)); sys.exit(1)

USED_DICTS = collections.OrderedDict()
for n, t in TABLES.items():
    for c in t["all"]:
        if c["kind"] == "code": USED_DICTS.setdefault(c["arg"], []).append(f"{n}.{c['name']}")

def dict_items(code):
    return [tuple(x.split(":", 1)) for x in S.DICTS[code][2].split(";")]

# ───────────── 业务友好的类型 ─────────────
def biz_type(c):
    k = c["kind"]
    if k == "ref": return f"引用：[{LABEL[c['arg']]}](#t-{c['arg']})"
    if k == "code": return f"选项：[{S.DICTS[c['arg']][0]}](#d-{c['arg']})"
    if k == "money": return "金额" if re.search("amount|price", c["name"]) else "数值（2 位小数）"
    return {"uuid": "标识", "no": "编号", "key": "程序标识", "name": "文本", "title": "文本", "text": "长文本", "str": "文本",
            "date": "日期", "ts": "日期时间", "qty": "数量", "coordinate": "坐标（度，7 位小数）", "rate": "比例", "int": "整数", "bool": "是 / 否",
            "json": "结构化数据", "time": "时刻", "url": "链接", "vector": "稠密向量"}[k]

def col_note(c):
    parts = []
    if c["snapshot"]: parts.append("快照：保存当时的值，不随来源变化")
    if c["sens"]: parts.append(f"敏感：{SENS[c['sens']]}")
    if c["note"]: parts.append(c["note"])
    return "；".join(parts)

def anchor(name): return f'<a id="t-{name}"></a>'

# ───────────── Mermaid ─────────────
def mm_id(n): return n
def er_type(c):
    k = c["kind"]
    if k == "money": return "金额" if re.search("amount|price", c["name"]) else "数值"
    return {"code": "选项", "no": "编号", "key": "标识", "date": "日期", "ts": "时间", "qty": "数量", "int": "整数",
            "bool": "是否", "json": "结构", "time": "时刻", "uuid": "标识"}.get(k, "文本")
def mermaid_domain(dom, compact=True):
    names = [n for n, t in TABLES.items() if t["domain"] == dom]
    rel, ext = [], set()
    for n in names:
        for c in TABLES[n]["all"]:
            if c["kind"] == "ref" and not c["std"]:
                tgt = c["arg"]
                if tgt not in names: ext.add(tgt)
                rel.append((tgt, n, c["label"], c["required"]))
    lines = ["erDiagram"]
    for n in names + sorted(ext):
        t = TABLES[n]
        lab = t["label"] + ("（其他领域）" if n in ext else "")
        if n in ext:
            lines.append(f'    {n}["{lab}"]')
            continue
        attrs = []
        pk = t["pk"]
        attrs.append(f'        主键 {pk} PK "主键"')
        for c in t["bcols"]:
            if c["kind"] == "ref":
                attrs.append(f'        引用 {c["name"]} FK "{c["label"]}"')
            elif not compact or c["unique_t"] or c["unique_o"] or c["kind"] in ("code",) or c["name"] in (t.get("time_field") or "",):
                attrs.append(f'        {er_type(c)} {c["name"]} "{c["label"]}"')
        lines.append(f'    {n}["{lab}"] {{')
        lines += attrs
        lines.append("    }")
    seen = set()
    for tgt, src, lab, req in rel:
        key = (tgt, src, lab)
        if key in seen: continue
        seen.add(key)
        card = "||--o{" if req else "|o--o{"
        lines.append(f'    {tgt} {card} {src} : "{lab}"')
    return "\n".join(lines)

LAYERS = [("业务应用", ["attendance", "score", "guardian", "evaluation", "admission", "fee", "inventory"]),
          ("教学核心", ["student", "class", "teacher", "schedule"]),
          ("主数据", ["person", "calendar", "location"]),
          ("平台底座", ["auth", "org", "rbac", "dict", "workflow", "notify", "audit", "ai"])]
def mermaid_overview():
    layer_of = {d: i for i, (_, ds) in enumerate(LAYERS) for d in ds}
    edges = set()
    for n, t in TABLES.items():
        for c in t["all"]:
            if c["kind"] == "ref" and not c["std"]:
                a, b = TABLES[c["arg"]]["domain"], t["domain"]
                if a != b and layer_of[a] in (1, 2) and layer_of[b] in (0, 1):
                    edges.add((b, a))
    dl = {d[0]: d[1] for d in S.DOMAINS}
    lines = ["flowchart TB"]
    for i, (lab, ds) in enumerate(LAYERS):
        if i == 3:
            items = " · ".join(f"{dl[d]}（{sum(1 for t in TABLES.values() if t['domain'] == d)}）" for d in ds)
            total = sum(1 for t in TABLES.values() if t["domain"] in ds)
            lines.append(f'    d_platform["平台底座 · {total} 张表<br/>{items}"]')
            continue
        lines.append(f'    subgraph L{i}["{lab}"]')
        lines.append("        direction LR")
        for d in ds:
            cnt = sum(1 for t in TABLES.values() if t["domain"] == d)
            lines.append(f'        d_{d}["{dl[d]}<br/>{cnt} 张表"]')
        lines.append("    end")
    for b, a in sorted(edges):
        lines.append(f"    d_{b} --> d_{a}")
    lines.append("    L2 -.所有业务都使用.-> d_platform")
    return "\n".join(lines)

# ───────────── 1. 业务版数据字典 ─────────────
def gen_business():
    L = []
    L.append("# 数据字典（业务版）\n")
    L.append("| 项目 | 内容 |\n|---|---|")
    L.append(f"| 版本 | 设计态 v0.1（{DATE}） |")
    L.append("| 适用 | 按新规范重建后的教育 AI 管理系统数据库 |")
    L.append("| 依据 | [数据库命名与建模规范](../database-naming-convention.md)、[教育领域数据模型](../education-domain-data-model.md)、[MES 领域数据模型](../mes-domain-data-model.md)、[数据库现状差异与整改方案](../database-migration-plan.md) |")
    L.append(f"| 规模 | {len(S.DOMAINS)} 个业务领域、{len(TABLES)} 张表、{len(USED_DICTS)} 个数据字典 |")
    L.append("| 配套 | [写 SQL 指南（AI 与分析人员）](ai-sql-guide.md)、[结构目录 YAML](schema-catalog.yaml)、[建表语句](schema.sql)、[ER 图](er-diagram.html) |\n")
    L.append("> 新数据库尚未建出，本字典由设计文档生成。建库后改为由数据库注释与语义模型重新生成，并以数据库为准。\n")
    L.append("## 怎么读这份字典\n")
    L.append("- **每张表**都写明：用途、**一行代表什么**、表的分类、字段清单。")
    L.append("- **类型**用业务说法表示：“引用：学生”表示这个字段指向某个学生；“选项：请假类型”表示取值来自某个数据字典，点击可看取值。")
    L.append("- **快照**字段保存当时的值，例如请假时的班级名称；之后班级改名，快照不变。")
    L.append("- **敏感**字段标出“个人”或“机密”：个人信息按权限查看；机密信息单独存放、加密，只有少数岗位能看。")
    L.append("- 表的分类：")
    for k, (lab, d) in KIND.items(): L.append(f"  - **{lab}**：{d}。")
    L.append("\n## 通用字段\n")
    L.append("以下字段在大多数表中都有，下文各表不再逐一说明：\n")
    L.append("| 字段 | 中文名 | 说明 |\n|---|---|---|")
    for n_, l_, d_ in [("id", "主键", "每行的唯一标识（学生、教师等角色表也是 `id`；只有人员、外部机构两张表的主键是 `party_id`）"),
                       ("org_id", "所属组织", "属于哪所学校或哪个校区；用户能看到哪些数据按它判断"),
                       ("created_at / created_by", "创建时间 / 创建人", ""), ("updated_at / updated_by", "修改时间 / 修改人", ""),
                       ("deleted_at / deleted_by", "删除时间 / 删除人", "只在主数据和配置表中出现；有值表示已删除，正常查询看不到"),
                       ("（租户）", "", "每个租户（一个教育集团或一所学校）的数据在自己的 schema 中，业务表没有 `tenant_id`；`public` 中的登录认证表与租户目录没有 `org_id`，创建人、修改人引用登录账号"),
                       ("flex_form", "扩展字段", "学校自定义的附加字段，例如请假单上的“是否离校”")]:
        L.append(f"| {n_ if n_.startswith('（') else '`' + n_ + '`'} | {l_} | {d_} |")
    L.append("\n## 目录\n")
    for i, (d, lab, desc) in enumerate(S.DOMAINS, 1):
        names = [n for n, t in TABLES.items() if t["domain"] == d]
        L.append(f"{i}. [{lab}](#dom-{d})：" + "、".join(f"[{LABEL[n]}](#t-{n})" for n in names))
    L.append(f"{len(S.DOMAINS)+1}. [数据字典取值](#dicts)\n")
    for i, (d, lab, desc) in enumerate(S.DOMAINS, 1):
        names = [n for n, t in TABLES.items() if t["domain"] == d]
        L.append(f'<a id="dom-{d}"></a>\n\n## {i}. {lab}\n')
        L.append(desc + "\n")
        L.append("```mermaid\n" + mermaid_domain(d) + "\n```\n")
        for n in names:
            t = TABLES[n]
            schema = "public" if t["schema"] == "public" else TENANT_SCHEMA
            L.append(f"{anchor(n)}\n\n### {t['label']}　`{n}`\n")
            if t["desc"]: L.append(t["desc"] + "\n")
            meta = [f"**一行代表**：{t['grain']}", f"**分类**：{KIND[t['kind']][0]}", f"**位置**：`{schema}.{n}`"]
            if t.get("time_field"): meta.append(f"**默认时间字段**：`{t['time_field']}`")
            if t["soft"]: meta.append("**软删除**：是")
            if t.get("source"): meta.append(f"**来自现有表**：`{t['source']}`")
            L.append("　·　".join(meta) + "\n")
            L.append("| 中文名 | 字段 | 类型 | 必填 | 说明 |\n|---|---|---|---|---|")
            for c in t["all"]:
                if c["std"] and c["name"] not in ("party_id",): continue
                L.append(f"| {c['label']} | `{c['name']}` | {biz_type(c)} | {'是' if c['required'] else ''} | {col_note(c)} |")
            stdn = [c["name"] for c in t["all"] if c["std"] and c["name"] != "party_id"]
            L.append(f"\n通用字段：{'、'.join('`'+x+'`' for x in stdn)}\n")
            if t["uniques"]:
                L.append("**不能重复**：" + "；".join("（" + "、".join(LABEL.get(x, x) if False else next((c['label'] for c in t['all'] if c['name']==x), x) for x in u) + "）" for u in t["uniques"]) + "\n")
            for r in t["rules"]: L.append(f"- 规则：{r}")
            for nt in t["notes"]: L.append(f"- 说明：{nt}")
            if t["rules"] or t["notes"]: L.append("")
    L.append(f'<a id="dicts"></a>\n\n## {len(S.DOMAINS)+1}. 数据字典取值\n')
    L.append("业务表中 `_code` 字段保存的是“取值编码”，界面显示“取值名称”。每个租户一份字典，下列为平台内置的取值；标为“学校可扩展”的字典，学校可以增加自己的取值。\n")
    for code in sorted(USED_DICTS):
        name, scope, _ = S.DICTS[code]
        L.append(f'<a id="d-{code}"></a>\n\n### {name}　`{code}`\n')
        L.append(f"范围：{'平台统一' if scope == 'global' else '学校可扩展'}　·　使用字段：" + "、".join(f"`{x}`" for x in USED_DICTS[code]) + "\n")
        L.append("| 取值编码 | 取值名称 |\n|---|---|")
        for k, v in dict_items(code): L.append(f"| `{k}` | {v} |")
        L.append("")
    open(os.path.join(OUT, "data-dictionary.md"), "w", encoding="utf-8").write("\n".join(L))

# ───────────── 2. YAML 目录 ─────────────
def yq(s):
    if s is None: return "null"
    if isinstance(s, bool): return "true" if s else "false"
    if isinstance(s, int): return str(s)
    s = str(s)
    return json.dumps(s, ensure_ascii=False)

def gen_yaml():
    L = [f"# 结构目录（设计态 v0.1，{DATE}）。由数据字典定义生成，供 AI 与语义模型使用。",
         "version: 1", "tenant_schema: t_edu   # 本地默认租户；每个租户一个 schema（t_<租户编号>），查询前设置 search_path = <租户 schema>, public",
         "conventions:",
         "  tenant: \"每个租户一个 schema，业务表没有 tenant_id；系统执行查询时切换到当前租户的 schema 并注入数据范围\"",
         "  soft_delete: \"含 deleted_at 的表，有效数据为 deleted_at is null\"",
         "  validity: \"valid_from / valid_to 左闭右开，valid_to 为空表示至今有效\"",
         "  codes: \"_code 字段的值是字典 item_code，名称经视图 v_dict_label 获取\"",
         "  timezone: \"timestamptz；按 Asia/Shanghai 换算日期\"",
         "tables:"]
    for n, t in TABLES.items():
        L.append(f"  - name: {n}")
        L.append(f"    schema: {t['schema_sql']}")
        L.append(f"    label: {yq(t['label'])}")
        L.append(f"    domain: {t['domain']}")
        L.append(f"    kind: {t['kind']}")
        L.append(f"    grain: {yq(t['grain'])}")
        if t["desc"]: L.append(f"    description: {yq(t['desc'])}")
        L.append(f"    primary_key: {t['pk']}")
        if t.get("time_field"): L.append(f"    time_field: {t['time_field']}")
        if t["org"] and t["schema"] != "public": L.append("    scope_field: org_id")
        L.append(f"    soft_delete: {yq(t['soft'])}")
        if t["uniques"]: L.append("    unique: [" + ", ".join("[" + ", ".join(u) + "]" for u in t["uniques"]) + "]")
        if t["rules"]: L.append("    rules: [" + ", ".join(yq(r) for r in t["rules"]) + "]")
        L.append("    columns:")
        for c in t["all"]:
            item = [f"name: {c['name']}", f"type: {c['sql']}", f"label: {yq(c['label'])}"]
            if c["required"]: item.append("required: true")
            if c["kind"] == "ref": item.append(f"references: {TABLES[c['arg']]['schema_sql']}.{c['arg']}.{ref_target(c['arg'])}")
            if c["kind"] == "code": item.append(f"dict: {c['arg']}")
            if c["sens"]: item.append(f"sensitivity: {'personal' if c['sens']=='P' else 'confidential'}")
            if c["snapshot"]: item.append("snapshot: true")
            if c["note"]: item.append(f"note: {yq(c['note'])}")
            L.append("      - {" + ", ".join(item) + "}")
    L.append("dictionaries:")
    for code in sorted(USED_DICTS):
        name, scope, _ = S.DICTS[code]
        items = ", ".join("{" + f"code: {k}, name: {yq(v)}" + "}" for k, v in dict_items(code))
        L.append(f"  - {{code: {code}, name: {yq(name)}, scope: {scope}, items: [{items}]}}")
    open(os.path.join(OUT, "schema-catalog.yaml"), "w", encoding="utf-8").write("\n".join(L) + "\n")

# ───────────── 3. DDL ─────────────
def sqlq(s): return "'" + s.replace("'", "''") + "'"
AUDIT_COLS = ("created_by", "updated_by", "deleted_by")
def gen_ddl():
    L = [f"-- 建表语句（设计态 v0.1，{DATE}），由数据字典定义生成。",
         "-- 每个租户一个 schema（t_<租户编号>），此处以本地默认租户 t_edu 为例；本文件仅用于评审与 AI 理解结构，正式基线由 Alembic 生成。", "",
         f"create schema if not exists {TENANT_SCHEMA};", "create extension if not exists btree_gist;", "",
         "-- 目标版本 PostgreSQL 18：主键默认值使用内置 uuidv7()。", ""]
    fks, idx, comments = [], [], []
    for n, t in TABLES.items():
        sch = t["schema_sql"]
        cl = []
        for c in t["all"]:
            nn = " not null" if c["required"] else ""
            dflt = ""
            if c["name"] in ("created_at", "updated_at"): dflt = " default now()"
            if c["name"] == "id": dflt = " default uuidv7()"
            if c["name"] == "flex_form": dflt = " default '{}'"
            if c["kind"] == "int" and c["required"] and c["name"].endswith("_count"): dflt = " default 0"
            if c["kind"] == "bool" and c["required"]:
                dflt = " default true" if c["name"] in ("is_active", "is_visible", "is_enabled_by_user", "is_tenant_extensible") else " default false"
            cl.append(f"    {c['name']:<28} {c['sql']}{dflt}{nn}")
            if c["kind"] == "ref" and not (n in PARTY_PK and c["name"] == "party_id" and False):
                tgt = c["arg"]
                delete = t["on_delete"].get(c["name"])
                fks.append(f"alter table {sch}.{n} add constraint fk_{n}_{c['name']} foreign key ({c['name']}) references {TABLES[tgt]['schema_sql']}.{tgt} ({ref_target(tgt)})" + (f" on delete {delete}" if delete else "") + ";")
                # 审计字段外键不建索引；主键和已被唯一索引前导列覆盖的外键不重复建单列索引（规范 §12）
                if c["name"] not in AUDIT_COLS and c["name"] != t["pk"] and not any(u and u[0] == c["name"] for u in t["uniques"]):
                    idx.append(f"create index idx_{n}_{c['name']} on {sch}.{n} ({c['name']});")
            comments.append(f"comment on column {sch}.{n}.{c['name']} is {sqlq(c['label'] + ('；字典 ' + c['arg'] if c['kind']=='code' else '') + ('；快照' if c['snapshot'] else '') + ('；敏感：' + SENS[c['sens']] if c['sens'] else '') + ('；' + c['note'] if c['note'] else ''))};")
        cl.append(f"    constraint pk_{n} primary key ({t['pk']})")
        for rule, expression in t["checks"]:
            cl.append(f"    constraint ck_{n}_{rule} check ({expression})")
        if t["unique_constraints"]:
            for u in t["uniques"]:
                cl.append(f"    constraint uk_{n}_{'_'.join(u)} unique ({', '.join(u)})")
        L.append(f"create table {sch}.{n} (\n" + ",\n".join(cl) + "\n);")
        comments.insert(len(comments) - len(t["all"]), f"comment on table {sch}.{n} is {sqlq(t['label'] + '：一行为' + t['grain'] + '。' + (t['desc'] or ''))};")
        for u in t["uniques"]:
            if t["unique_constraints"]:
                continue
            nm = f"uk_{n}_" + "_".join(u)
            if len(nm) > 63: nm = nm[:63]
            where = " where deleted_at is null" if t["soft"] else ""
            nnd = " nulls not distinct" if n in NND_TABLES else ""
            idx.append(f"create unique index {nm} on {sch}.{n} ({', '.join(u)}){nnd}{where};")
        L.append("")
    L.append("-- 外键"); L += fks; L.append("")
    L.append("-- 索引与唯一约束（软删除表使用部分唯一索引）"); L += idx; L.append("")
    L.append("-- 有效期不重叠（排除约束）")
    for tb, keycols in [("edu_class_head_teacher", ["class_id"]), ("edu_registration", ["student_id"])]:
        L.append(f"alter table {TENANT_SCHEMA}.{tb} add constraint ex_{tb}_period exclude using gist (" + ", ".join(f"{k} with =" for k in keycols) + ", daterange(valid_from, valid_to, '[)') with &&)" + (" where (deleted_at is null)" if TABLES[tb]["soft"] else "") + ";")
    L.append("-- 说明：行政班成员“同一时间只在一个行政班”需判断班级类型，由触发器或应用校验")
    L.append("")
    L.append("-- 注释"); L += comments; L.append("")
    L.append(f"""-- 字典名称视图：字典编码 + 取值编码 → 取值名称
create view {TENANT_SCHEMA}.v_dict_label as
select d.dict_code, i.item_code, i.item_name
from {TENANT_SCHEMA}.sys_dict d
join {TENANT_SCHEMA}.sys_dict_item i on i.dict_id = d.id
where d.deleted_at is null and i.deleted_at is null and i.is_active;
comment on view {TENANT_SCHEMA}.v_dict_label is '字典名称：字典编码与取值编码对应的取值名称（本租户）';""")
    open(os.path.join(OUT, "schema.sql"), "w", encoding="utf-8").write("\n".join(L) + "\n")

# ───────────── 4. ER 页面 ─────────────
def gen_html():
    raise RuntimeError("mini ER 图已迁移到 tools/gen_mini_er.py；不要用旧教育版定义生成 er-diagram.html")
    doms = []
    for d, lab, desc in S.DOMAINS:
        names = [n for n, t in TABLES.items() if t["domain"] == d]
        rows = "".join(f'<tr><td>{html.escape(TABLES[n]["label"])}</td><td><code>{n}</code></td><td>{html.escape(KIND[TABLES[n]["kind"]][0])}</td><td>{html.escape(TABLES[n]["grain"])}</td></tr>' for n in names)
        doms.append(dict(id=d, label=lab, desc=desc, mm=mermaid_domain(d, compact=True), rows=rows, count=len(names)))
    tabs = "".join(f'<button class="tab" data-id="{x["id"]}">{html.escape(x["label"])}<span>{x["count"]}</span></button>' for x in doms)
    panels = "".join(f'''<section class="panel" id="p-{x["id"]}" hidden>
<h2>{html.escape(x["label"])}</h2><p class="desc">{html.escape(x["desc"])}</p>
<div class="tools"><button class="fit-btn">原始大小</button></div><div class="diagram fit"><pre class="mermaid">{html.escape(x["mm"])}</pre></div>
<table><thead><tr><th>中文名</th><th>表名</th><th>分类</th><th>一行代表</th></tr></thead><tbody>{x["rows"]}</tbody></table></section>''' for x in doms)
    overview = html.escape(mermaid_overview())
    page = f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>教育系统 ER 图</title>
<style>
:root {{ --bg:#f7f7f5; --panel:#ffffff; --text:#1f2328; --muted:#5f6368; --line:#dcdcd7; --accent:#2f6fb5; --accent-soft:#e8f0fa; }}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{ --bg:#16181b; --panel:#1e2125; --text:#e6e6e3; --muted:#a2a6ab; --line:#33373c; --accent:#7fb0e8; --accent-soft:#22303f; }} }}
:root[data-theme="dark"] {{ --bg:#16181b; --panel:#1e2125; --text:#e6e6e3; --muted:#a2a6ab; --line:#33373c; --accent:#7fb0e8; --accent-soft:#22303f; }}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--bg); color:var(--text); font:15px/1.6 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif; }}
header {{ padding:20px 16px 8px; max-width:1400px; margin:0 auto; }}
h1 {{ font-size:22px; margin:0 0 4px; }} header p {{ margin:0; color:var(--muted); }}
nav {{ position:sticky; top:0; z-index:2; background:var(--bg); border-bottom:1px solid var(--line); }}
.tabs {{ display:flex; gap:6px; overflow-x:auto; padding:10px 16px; max-width:1400px; margin:0 auto; }}
.tab {{ flex:none; border:1px solid var(--line); background:var(--panel); color:var(--text); border-radius:999px; padding:5px 12px; cursor:pointer; font-size:14px; }}
.tab span {{ margin-left:6px; color:var(--muted); font-size:12px; }}
.tab[aria-selected="true"] {{ background:var(--accent-soft); border-color:var(--accent); color:var(--accent); }}
main {{ max-width:1400px; margin:0 auto; padding:16px; }}
.panel {{ background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:16px; }}
.panel h2 {{ margin:0 0 4px; font-size:18px; }} .desc {{ color:var(--muted); margin:0 0 12px; }}
.diagram {{ overflow:auto; border:1px solid var(--line); border-radius:8px; padding:12px; background:var(--bg); }}
.diagram svg {{ max-width:none !important; height:auto; }}
.diagram.fit svg {{ max-width:100% !important; }}
.tools {{ display:flex; justify-content:flex-end; margin:-4px 0 8px; }}
.tools button {{ border:1px solid var(--line); background:var(--panel); color:var(--text); border-radius:6px; padding:3px 10px; cursor:pointer; font-size:13px; }}
table {{ width:100%; border-collapse:collapse; margin-top:16px; font-size:14px; }}
th,td {{ text-align:left; padding:6px 8px; border-bottom:1px solid var(--line); vertical-align:top; }}
th {{ color:var(--muted); font-weight:600; }} code {{ font-size:13px; }}
.legend {{ color:var(--muted); font-size:13px; margin-top:8px; }}
</style></head><body>
<header><h1>教育系统 ER 图</h1><p>{len(TABLES)} 张表 · {len(S.DOMAINS)} 个业务领域 · 设计态 v0.1（{DATE}）。实体显示中文名；图中的“其他领域”实体表示跨领域引用。</p></header>
<nav><div class="tabs"><button class="tab" data-id="overview" aria-selected="true">总览</button>{tabs}</div></nav>
<main>
<section class="panel" id="p-overview"><h2>业务领域总览</h2>
<p class="desc">分四层：业务应用 → 教学核心 → 主数据 → 平台底座。箭头表示“引用了哪个领域的数据”；所有业务都使用平台底座（组织、用户、字典、审批、通知），图中省略这些连线。</p>
<div class="tools"><button class="fit-btn">原始大小</button></div><div class="diagram fit"><pre class="mermaid">{overview}</pre></div>
<p class="legend">读各领域的 ER 图：每个方框是一张表，第一列是字段类型（主键、引用、选项、编号、日期等），第二列是字段名，最后一列是中文名；只列出主键、引用和关键字段，完整字段见业务版数据字典。连线两端：一条竖线表示“一个”，叉形表示“多个”，圆圈表示“可以没有”；连线上的文字是引用字段的中文名。</p></section>
{panels}
</main>
<script type="module">
import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs";
const dark = matchMedia("(prefers-color-scheme: dark)").matches && document.documentElement.dataset.theme !== "light";
mermaid.initialize({{ startOnLoad:false, theme: dark ? "dark" : "default", securityLevel:"strict", er:{{ useMaxWidth:false }}, flowchart:{{ useMaxWidth:false }} }});
const rendered = new Set();
async function show(id) {{
  document.querySelectorAll(".panel").forEach(p => p.hidden = p.id !== "p-" + id);
  document.querySelectorAll(".tab").forEach(t => t.setAttribute("aria-selected", t.dataset.id === id));
  if (!rendered.has(id)) {{ rendered.add(id); await mermaid.run({{ nodes: document.querySelectorAll("#p-" + id + " .mermaid") }}); }}
  try {{ localStorage.setItem("er-tab", id); }} catch (e) {{}}
}}
document.querySelectorAll(".tab").forEach(t => t.addEventListener("click", () => show(t.dataset.id)));
document.querySelectorAll(".fit-btn").forEach(b => b.addEventListener("click", () => {{
  const d = b.parentElement.nextElementSibling; const fit = d.classList.toggle("fit");
  b.textContent = fit ? "原始大小" : "适应宽度";
}}));
let start = "overview"; try {{ start = localStorage.getItem("er-tab") || "overview"; }} catch (e) {{}}
show(document.getElementById("p-" + start) ? start : "overview");
</script></body></html>'''
    open(os.path.join(OUT, "er-diagram.html"), "w", encoding="utf-8").write(page)

if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    gen_business(); gen_yaml(); gen_ddl()
    print("legacy design artifacts only; ER diagram: run tools/gen_mini_er.py")
