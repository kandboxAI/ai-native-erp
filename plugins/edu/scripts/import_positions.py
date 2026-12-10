"""读取 backend/.env 直连数据库初始化岗位及知识库；参数模式默认仅预览。"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import json
import sys
from pathlib import Path
from urllib.parse import quote

import httpx


def read_json(path):
    value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError("JSON 顶层必须是对象")
    return value


def text_field(row, key, limit=128):
    value = row.get(key)
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise ValueError(f"{key} 必须是 1～{limit} 字的文本")
    return value.strip()


def indexed(rows, key):
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"{key} 所在数据段必须是对象数组")
    result = {}
    for row in rows:
        number = text_field(row, key, 64)
        if number in result:
            raise ValueError(f"重复的 {key}：{number}")
        result[number] = row
    return result


def validate_date(value):
    if not isinstance(value, str):
        raise ValueError("生效日期须使用 YYYY-MM-DD 文本格式")
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("生效日期须使用 YYYY-MM-DD 文本格式")


def load_bundle(path):
    bundle = read_json(path)
    if type(bundle.get("format_version")) is not int or bundle["format_version"] != 2:
        raise ValueError("仅支持 format_version=2 的单层岗位 JSON，请将知识配置直接放入 positions")
    positions = indexed(bundle.get("positions"), "position_no")
    departments = indexed(bundle.get("departments", []), "department_name")
    department_numbers = [text_field(row, "department_no", 64) for row in departments.values() if "department_no" in row]
    if len(department_numbers) != len(set(department_numbers)):
        raise ValueError("部门初始化编号不能重复")
    for department in departments.values():
        if "department_no" in department:
            text_field(department, "department_no", 64)
    for position in positions.values():
        text_field(position, "position_name")
        text_field(position, "department_name")
        if type(position.get("is_knowledge_enabled", True)) is not bool:
            raise ValueError("is_knowledge_enabled 必须是布尔值")
        if "knowledge_base_name" in position:
            text_field(position, "knowledge_base_name")
            text_field(position, "knowledge_scope", 1500)
        if position.get("review_status") not in {"名称明确", "待核对"}:
            raise ValueError(f"{position['position_no']} 的 review_status 无效")
        if (position.get("is_active", True) is not True or position.get("is_department_head", False) is not False
                or position.get("parent_position_no") is not None or position.get("headcount") is not None):
            raise ValueError("本脚本仅初始化启用岗位；负责人、汇报线和编制请在岗位管理维护")
    base_names = [text_field(row, "knowledge_base_name") for row in positions.values() if "knowledge_base_name" in row]
    if len(base_names) != len(set(base_names)):
        raise ValueError("不同岗位不能使用相同的知识库名称")
    candidates = bundle.get("assignment_candidates", [])
    indexed(candidates, "assignment_no")
    seen = set()
    for item in candidates:
        if item.get("position_no") not in positions:
            raise ValueError("人员任职引用了不存在的岗位")
        text_field(item, "source_person_ref")
        text_field(item, "employee_name")
        if item.get("is_primary") is not None and type(item["is_primary"]) is not bool:
            raise ValueError("is_primary 只能是布尔值或 null")
        if item.get("valid_from") is not None:
            validate_date(item["valid_from"])
        key = (item["source_person_ref"], item["position_no"])
        if key in seen:
            raise ValueError("同一人员重复关联同一岗位")
        seen.add(key)
    return bundle


def mapping_template(bundle):
    people = dict.fromkeys(item["source_person_ref"] for item in bundle.get("assignment_candidates", []))
    return {"departments": dict.fromkeys(item["department_name"] for item in bundle["positions"]),
            "confirmed_positions": [], "employees": dict.fromkeys(people),
            "primary_positions": dict.fromkeys(people), "effective_date": None,
            "knowledge": {"connection_name": None, "embedding_model_no": None, "summary_model_no": None}}


def load_mapping(path, bundle):
    mapping = read_json(path) if path else mapping_template(bundle)
    allowed = {"departments", "confirmed_positions", "employees", "primary_positions", "effective_date", "knowledge"}
    if set(mapping) - allowed:
        raise ValueError("映射文件含未知字段：" + "、".join(sorted(set(mapping) - allowed)))
    for key in ("departments", "employees", "primary_positions"):
        values = mapping.setdefault(key, {})
        if not isinstance(values, dict) or any(not isinstance(k, str) or (v is not None and (not isinstance(v, str) or not v.strip())) for k, v in values.items()):
            raise ValueError(f"{key} 必须将文本名称映射为非空编号或 null")
        mapping[key] = {k: v.strip() if isinstance(v, str) else v for k, v in values.items()}
    confirmed = mapping.setdefault("confirmed_positions", [])
    if not isinstance(confirmed, list) or not all(isinstance(item, str) for item in confirmed):
        raise ValueError("confirmed_positions 必须是岗位编号数组")
    positions = {item["position_no"] for item in bundle["positions"]}
    people = {item["source_person_ref"] for item in bundle.get("assignment_candidates", [])}
    departments = {item["department_name"] for item in bundle["positions"]}
    if set(confirmed) - positions or set(mapping["departments"]) - departments:
        raise ValueError("映射文件包含原数据中不存在的岗位或部门")
    if (set(mapping["employees"]) | set(mapping["primary_positions"])) - people:
        raise ValueError("映射文件包含原数据中不存在的人员来源标识")
    if mapping.get("effective_date") is not None:
        validate_date(mapping["effective_date"])
    knowledge = mapping.setdefault("knowledge", {})
    if (not isinstance(knowledge, dict) or set(knowledge) - {"connection_name", "embedding_model_no", "summary_model_no"}
            or any(value is not None and (not isinstance(value, str) or not value.strip()) for value in knowledge.values())):
        raise ValueError("knowledge 只能配置连接名称、向量模型编号和可选摘要模型编号")
    return mapping


def one(rows, label):
    if len(rows) != 1:
        raise ValueError(f"{label} 无法唯一匹配（命中 {len(rows)} 条）")
    return rows[0]


def existing(rows, no_key, number, identity, label):
    by_no = [row for row in rows if row[no_key] == number]
    name_keys = ("position_name", "department_id")
    by_identity = [row for row in rows if all(row.get(key) == identity[key] for key in name_keys)]
    row = one(by_no, label) if by_no else one(by_identity, label) if by_identity else None
    if row and (not row.get("is_active") or any(row.get(key) != value for key, value in identity.items())):
        raise ValueError(f"{label} 已存在但停用或定义不同，保留原数据，不覆盖")
    if row and any(item["id"] != row["id"] for item in by_identity):
        raise ValueError(f"{label} 存在同名的其他记录，请先核对")
    return row


def catalog_plan(bundle, mapping, snapshot):
    plan = {"departments": [], "positions": [], "knowledge": [], "assignments": [], "skipped": [], "errors": []}
    source_departments = {row["department_name"]: row for row in bundle.get("departments", [])}
    departments_by_name = {}
    for item in bundle["positions"]:
        number = item["position_no"]
        if item["review_status"] == "待核对" and number not in mapping["confirmed_positions"]:
            plan["skipped"].append(f"{number} {item['position_name']}：待核对，未导入")
            continue
        try:
            department_name = item["department_name"]
            mapped_no = mapping["departments"].get(department_name)
            if department_name not in departments_by_name:
                candidates = [row for row in snapshot["departments"] if row["org_id"] == snapshot["org"]["id"]
                              and (row["department_no"] == mapped_no if mapped_no else row["department_name"] == department_name)]
                if candidates:
                    department = one(candidates, f"部门 {department_name}")
                    if not department["is_active"]:
                        raise ValueError(f"部门 {department_name} 已停用，请人工核对")
                    entry = {"source_no": department_name, "id": department["id"], "payload": department}
                else:
                    source = source_departments.get(department_name, {})
                    if mapped_no or not source.get("department_no"):
                        raise ValueError(f"部门 {department_name} 无法匹配，请在 departments 填实际部门编号")
                    if any(row["department_no"] == source["department_no"] for row in snapshot["departments"]):
                        raise ValueError(f"部门编号 {source['department_no']} 已被其他部门使用")
                    entry = {"source_no": department_name, "id": None, "payload": {
                        "org_id": snapshot["org"]["id"], "department_no": source["department_no"],
                        "department_name": department_name, "is_active": True}}
                departments_by_name[department_name] = entry
                plan["departments"].append(entry)
            department = departments_by_name[department_name]
            match = existing(snapshot["positions"], "position_no", number,
                {"position_name": item["position_name"], "department_id": department["id"]}, f"岗位 {number}")
            plan["positions"].append({"source_no": number, "id": match["id"] if match else None,
                "department_name": department_name, "payload": {"org_id": snapshot["org"]["id"], "position_no": number,
                    "position_name": item["position_name"], "department_id": department["id"], "is_active": True}})
        except ValueError as error:
            plan["errors"].append(str(error))
    return plan


def assignment_action(existing_rows, position_id, primary, today):
    # 不调整已有主岗、既有任职性质或未来排程；只有无冲突的新增才调用分配接口。
    live = [row for row in existing_rows if row.get("valid_to") is None or row["valid_to"] > today]
    matches = [row for row in live if row.get("position_id") == position_id]
    if matches:
        row = one(matches, "已有岗位任职")
        if row["valid_from"] <= today and row["is_primary"] is primary:
            return "skip"
        raise ValueError("已有同岗任职性质不同或存在未来任职，请人工核对")
    if primary and any(row["is_primary"] for row in live):
        raise ValueError("已有其他未结束主岗，请先在员工任职中确认调整")
    return "create"


def match_employee(item, mapping, employees):
    employee_no = mapping["employees"].get(item["source_person_ref"])
    employee = one([row for row in employees if row["employment_status_code"] not in {"resigned", "retired"}
        and (row["employee_no"] == employee_no if employee_no else row["employee_name"] == item["employee_name"])],
        "员工，请在 employees 填实际工号")
    if employee["employee_name"] != item["employee_name"]:
        raise ValueError("所填工号对应的员工姓名与源数据不符，请核对人员映射")
    return employee


def add_assignments(plan, bundle, mapping, employees, histories, today):
    if any(not row["id"] for row in plan["positions"]):
        plan["errors"].append("人员任职导入前，请先完成岗位档案导入")
        return
    positions = {row["source_no"]: row for row in plan["positions"]}
    seen = set()
    primaries = set()
    for item in bundle.get("assignment_candidates", []):
        if item["position_no"] not in positions:
            plan["skipped"].append(f"{item['assignment_no']}：关联岗位未确认，本次跳过")
            continue
        try:
            person_ref = item["source_person_ref"]
            employee = match_employee(item, mapping, employees)
            primary_no = mapping["primary_positions"].get(person_ref)
            available = {row["position_no"] for row in bundle["assignment_candidates"] if row["source_person_ref"] == person_ref}
            if primary_no is not None and (primary_no not in available or primary_no not in positions):
                raise ValueError("primary_positions 指定的主岗不属于该人员或尚未确认")
            primary = item.get("is_primary")
            if primary is None:
                if primary_no is None:
                    raise ValueError("缺少主岗标记，请填写 primary_positions 或该行 is_primary")
                primary = item["position_no"] == primary_no
            elif primary_no is not None and primary != (item["position_no"] == primary_no):
                raise ValueError("原数据 is_primary 与 primary_positions 冲突")
            effective = item.get("valid_from") or mapping.get("effective_date")
            if effective != today:
                raise ValueError(f"现有分配接口仅今日生效，请明确填写生效日期 {today}")
            position_id = positions[item["position_no"]]["id"]
            key = (employee["id"], position_id)
            if key in seen:
                raise ValueError("不同来源行匹配到同一员工同一岗位，请核对人员映射")
            seen.add(key)
            if primary:
                if employee["id"] in primaries:
                    raise ValueError("同一员工被设置了多个主岗")
                primaries.add(employee["id"])
            action = assignment_action(histories[employee["id"]], position_id, primary, today)
            if action == "skip":
                plan["skipped"].append(f"{item['assignment_no']}：已有相同有效任职，保留")
            else:
                plan["assignments"].append({"source_no": item["assignment_no"], "employee_no": employee["employee_no"],
                    "payload": {"employee_id": employee["id"], "position_id": position_id, "is_primary": primary}})
        except ValueError as error:
            plan["errors"].append(f"{item['assignment_no']}（{item['source_person_ref']}）：{error}")


class ErpApi:
    def __init__(self, client):
        self.client = client

    def request(self, method, path, **kwargs):
        response = self.client.request(method, path, **kwargs)
        if response.status_code != 200:
            raise ValueError(f"{method} {path} 返回 HTTP {response.status_code}；请核对服务、登录状态、权限及数据库升级")
        try:
            reply = response.json()
        except ValueError:
            raise ValueError(f"{method} {path} 未返回有效 JSON") from None
        if not isinstance(reply, dict) or reply.get("code") != 0:
            raise ValueError(f"{method} {path} 失败：{reply.get('message', '响应格式无效') if isinstance(reply, dict) else '响应格式无效'}")
        return reply.get("data")

    def pages(self, path, **filters):
        rows = []
        page = 1
        while True:
            result = self.request("GET", path, params={**filters, "page": page, "page_size": 100})
            if (not isinstance(result, dict) or not isinstance(result.get("items"), list)
                    or type(result.get("total")) is not int or result["total"] < 0):
                raise ValueError(f"{path} 分页契约无效")
            items = result["items"]
            rows.extend(items)
            if len(rows) >= result["total"]:
                return rows
            if not items:
                raise ValueError(f"{path} 分页提前结束，未取得完整范围，停止导入")
            page += 1


def school_orgs(api):
    # 岗位归学校，旧校区即使仍启用也不再作为导入目标。
    schools = [row for row in api.pages("/api/organization/list")
               if row["is_active"] and row["org_type_code"] == "school"]
    if not schools:
        raise ValueError("未找到可用学校，请先完成 EDU 学校初始化或旧校区归并")
    return schools


def load_target(api, tenant_no, org_no):
    actor = api.request("GET", "/api/auth/me")
    if actor.get("tenant_no") != tenant_no:
        raise ValueError("操作身份所属租户与 --tenant-no 不符，停止导入")
    schools = school_orgs(api)
    org = one([row for row in schools if row["org_no"] == org_no] if org_no else schools,
              "目标学校（仅支持学校；多所学校时通过 --org-no 指定学校编号）")
    departments = api.pages("/api/department/list", org_id=org["id"])
    positions = [row for row in api.pages("/api/position/list", org_id=org["id"]) if row["org_id"] == org["id"]]
    return actor, {"org": org, "departments": departments, "positions": positions}


def add_knowledge(api, plan, bundle, mapping, snapshot):
    """建库复用 knowledge 的公开接口；既有绑定只核对，不改绑或覆盖正式说明。"""
    config = mapping.get("knowledge", {})
    connection_name = text_field(config, "connection_name")
    embedding = text_field(config, "embedding_model_no")
    connection = one([row for row in api.request("GET", "/api/knowledge/connections")
        if row["org_id"] == snapshot["org"]["id"] and row["is_active"]
        and row["connection_name"] == connection_name], "本组织启用的知识引擎连接")
    connection_path = "/api/knowledge/connections/" + quote(connection["id"], safe="")
    models = {row["external_no"]: row["type"] for row in api.request("GET", connection_path + "/models")}
    summary = config.get("summary_model_no")
    if models.get(embedding) != "Embedding" or (summary and models.get(summary) != "KnowledgeQA"):
        raise ValueError("knowledge 中的模型编号必须来自当前连接的向量／摘要模型列表")
    bases = [row for row in api.request("GET", "/api/knowledge/bases")
             if row["org_id"] == snapshot["org"]["id"] and row["connection_id"] == connection["id"]]
    # 远端已有同名库时登记复用，不重复建库，也不改原库内容与模型。
    remote = api.request("GET", connection_path + "/catalog")
    sources = {row["position_no"]: row for row in bundle["positions"]}
    for position in plan["positions"]:
        try:
            source = sources[position["source_no"]]
            if not source.get("is_knowledge_enabled", True):
                plan["skipped"].append(f"{position['source_no']} {source['position_name']}：暂不初始化知识库")
                continue
            name = text_field(source, "knowledge_base_name")
            scope = text_field(source, "knowledge_scope", 1500)
            description = f"岗位共享知识；岗位 {position['source_no']}；职责范围：{scope}。不存人员或业务明细。"
            configuration = api.request("GET", "/api/knowledge/position-bindings/" + quote(position["id"], safe="")) if position["id"] else None
            binding = configuration["binding"] if configuration else None
            external_no = None
            if binding:
                base = one([row for row in bases if row["id"] == binding["knowledge_base_id"]], f"{name} 已绑定的知识库")
                if not binding["is_active"] or not base["is_active"]:
                    raise ValueError("已有岗位绑定或知识库停用，请人工核对，不自动重新启用")
            else:
                matches = [row for row in bases if row["knowledge_base_name"] == name]
                base = one(matches, name) if matches else None
                if base:
                    if not base["is_active"]:
                        raise ValueError("已有同名库已停用，请人工核对，不自动重新启用")
                else:
                    matches = [row for row in remote if row["name"] == name]
                    external = one(matches, name) if matches else None
                    external_no = external["external_no"] if external else None
            if base and configuration and not any(row["id"] == base["id"] for row in configuration["bases"]):
                raise ValueError("没有目标知识库管理许可")
            plan["knowledge"].append({"position_no": position["source_no"],
                "id": base["id"] if base else None, "external_no": external_no, "bound": bool(binding), "payload": {
                    "connection_id": connection["id"], "knowledge_base_name": name, "description": description,
                    "embedding_model_no": embedding, "summary_model_no": summary, "is_review_exempt": True}})
        except ValueError as error:
            plan["errors"].append(f"{position['source_no']}：{error}")


def print_plan(plan):
    for kind, name in (("departments", "部门"), ("positions", "岗位"), ("knowledge", "岗位知识库")):
        new = sum(not item["id"] and not item.get("external_no") for item in plan[kind])
        print(f"{name}：新增 {new}，复用 {len(plan[kind]) - new}")
        for item in plan[kind]:
            label = next(item["payload"][key] for key in ("position_name", "department_name", "knowledge_base_name") if key in item["payload"])
            action = "登记复用" if item.get("external_no") else ("保留" if item["id"] else "新增")
            print(f"  {action} {item.get('source_no', item.get('position_no'))} {label}")
    if plan["knowledge"]:
        print("岗位绑定后，岗位成员将按现有规则获得对应知识库的读取、编辑资格；复用库保留原描述、模型和文档。")
    print(f"新增岗位知识绑定：{sum(not item['bound'] for item in plan['knowledge'])}")
    print(f"新增人员任职：{len(plan['assignments'])}")
    for item in plan["assignments"]:
        print(f"  {item['source_no']} 工号 {item['employee_no']} {'主岗' if item['payload']['is_primary'] else '兼岗'}")
    print(f"待补岗位账号：{len(plan.get('accounts', []))}")
    if plan.get("accounts"):
        print("补岗后账号将按现有规则获得相应岗位知识的读取、编辑资格。")
    for item in plan.get("accounts", []):
        print(f"  {item['display_name']}（{item['user_id']}）：新增 {'、'.join(item['position_names'])}；保留原有岗位")
    for message in plan["skipped"]:
        print("跳过：" + message)
    for message in plan["errors"]:
        print("需处理：" + message)


def add_account_positions(api, plan, snapshot, stage):
    """角色只作本次初始化的匹配依据，不建立角色与岗位的动态授权关系。"""
    roles = {row["id"]: row["role_name"] for row in api.pages("/api/role/list", is_active=True) if row["is_active"]}
    users = api.pages("/api/user_profile/list", org_id=snapshot["org"]["id"], is_active=True)
    plan["accounts"] = []
    unmatched = set()
    for user in users:
        if not user["is_active"] or user["org_id"] != snapshot["org"]["id"]:
            continue
        selected = {}
        for role in user["roles"]:
            name = roles.get(role["id"])
            if name is None:
                continue
            matches = [row for row in plan["positions"] if row["payload"]["position_name"] == name]
            if not matches:
                unmatched.add(name)
                continue
            # 同名岗位跨部门重复时不猜归属，即使其中一个不在本次模板内。
            existing = [row for row in snapshot["positions"] if row["position_name"] == name]
            if len(matches) != 1 or any(row["id"] != matches[0]["id"] for row in existing):
                plan["errors"].append(f"角色 {name} 存在同名岗位歧义，请先人工核对")
                continue
            position = matches[0]
            if position["id"] in user["position_ids"]:
                continue
            if stage == "accounts" and not position["id"]:
                plan["errors"].append(f"角色 {name} 对应的岗位尚未创建，请先导入岗位")
                continue
            selected[position["source_no"]] = name
        if selected:
            plan["accounts"].append({"user_id": user["id"], "display_name": user["display_name"],
                "org_id": user["org_id"], "position_nos": list(selected), "position_names": list(selected.values())})
    for name in sorted(unmatched):
        plan["skipped"].append(f"角色 {name}：本次导入岗位中没有完全同名项，不推断岗位")


def apply_plan(api, plan, stage):
    if plan["errors"]:
        raise ValueError("预检未通过，未发送任何写请求")
    completed = 0
    try:
        position_ids = {item["source_no"]: item["id"] for item in plan["positions"]}
        if stage == "positions":
            department_ids = {}
            for item in plan["departments"]:
                identifier = item["id"]
                if not identifier:
                    identifier = api.request("POST", "/api/department/create", json=item["payload"])["id"]
                    completed += 1
                department_ids[item["source_no"]] = identifier
            for item in plan["positions"]:
                if item["id"]:
                    continue
                position_ids[item["source_no"]] = api.request("POST", "/api/position/create", json={**item["payload"],
                    "department_id": department_ids[item["department_name"]]})["id"]
                completed += 1
        elif stage == "assignments":
            for item in plan["assignments"]:
                api.request("POST", "/api/hr/assignments", json=item["payload"])
                completed += 1
        for item in plan["knowledge"]:
            # 岗位接口可能已经自动建库，不能沿用执行前预览中的“未绑定”。
            if not item["bound"]:
                current = api.request("GET", "/api/knowledge/position-bindings/" + quote(position_ids[item["position_no"]], safe=""))
                if current["binding"]:
                    continue
            base_id = item["id"]
            if not base_id:
                if item.get("external_no"):
                    payload = item["payload"]
                    base_id = api.request("POST", "/api/knowledge/bases", json={
                        "connection_id": payload["connection_id"], "knowledge_base_name": payload["knowledge_base_name"],
                        "weknora_base_no": item["external_no"], "is_active": True})["id"]
                else:
                    base_id = api.request("POST", "/api/knowledge/bases/create", json=item["payload"])["id"]
                completed += 1
            if not item["bound"]:
                api.request("PUT", "/api/knowledge/position-bindings/" + quote(position_ids[item["position_no"]], safe=""),
                    json={"knowledge_base_id": base_id, "overview_document_id": None, "is_active": True})
                completed += 1
        for item in plan.get("accounts", []):
            path = "/api/user_profile/"
            current = api.request("GET", path + "detail/" + quote(item["user_id"], safe=""))
            if not current or not current["is_active"] or current["org_id"] != item["org_id"]:
                raise ValueError("账号已停用、组织变更或超出范围，请重新预览")
            # 更新前重新读取，仅提交岗位并保留当前已有选岗，不修改角色或主部门。
            wanted = list(dict.fromkeys(current["position_ids"] + [position_ids[number] for number in item["position_nos"]]))
            if wanted != current["position_ids"]:
                result = api.request("PUT", path + "update/" + quote(item["user_id"], safe=""), json={"position_ids": wanted})
                if result is None:
                    raise ValueError("账号不在可修改范围内，请核对权限")
                completed += 1
    except (ValueError, httpx.HTTPError, KeyError, TypeError) as error:
        # shortcut: 现有接口逐条提交；需要整批原子写入时改用服务端批量事务。
        raise ValueError(f"已确认成功 {completed} 项后停止。失败请求可能已成功，请先重新预览再执行，不自动重试。错误类型：{type(error).__name__}") from None
    print(f"执行完成：本次确认成功 {completed} 项；已有记录未覆盖。")


def run(args, api, mapping=None):
    bundle = load_bundle(args.file)
    if mapping is None:
        mapping = load_mapping(args.mapping, bundle)
    actor, snapshot = load_target(api, args.tenant_no, args.org_no)
    print(f"目标：{args.api_url}；租户 {actor['tenant_no']}（{actor['tenant_schema']}）；学校 {snapshot['org']['org_name']}（{snapshot['org']['org_no']}）")
    plan = catalog_plan(bundle, mapping, snapshot)
    with_knowledge = args.stage == "knowledge" or getattr(args, "with_knowledge", False)
    if with_knowledge:
        if "knowledge" not in actor.get("enabled_plugin_keys", []):
            raise ValueError("当前租户尚未启用 knowledge 能力")
        if args.stage == "knowledge" and any(not row["id"] for row in plan["positions"]):
            plan["errors"].append("请先完成岗位导入，或使用 --stage positions --with-knowledge 同步初始化")
        if not plan["errors"]:
            add_knowledge(api, plan, bundle, mapping, snapshot)
    if args.stage == "assignments":
        if "edu" not in actor.get("enabled_plugin_keys", []):
            raise ValueError("当前租户尚未启用 EDU 人事能力")
        if plan["errors"] or any(not row["id"] for row in plan["positions"]):
            plan["errors"].append("人员任职导入前，请先处理岗位档案预检并完成岗位导入")
        else:
            today = api.request("GET", "/api/hr/setup")["today"]
            employees = [row for row in api.pages("/api/hr/employees") if row["org_id"] == snapshot["org"]["id"]]
            # 只读取本次可匹配员工的任职历史，不读取其他组织的人事记录。
            matched = {}
            selected_positions = {row["source_no"] for row in plan["positions"]}
            for item in bundle.get("assignment_candidates", []):
                if item["position_no"] not in selected_positions:
                    continue
                try:
                    employee = match_employee(item, mapping, employees)
                    matched[employee["id"]] = employee
                except ValueError:
                    pass  # 由 add_assignments 逐行报告，不读取重名或无法匹配人员的历史。
            histories = {row["id"]: api.request("GET", f"/api/hr/employees/{quote(row['id'], safe='')}/assignments")
                         for row in matched.values()}
            add_assignments(plan, bundle, mapping, employees, histories, today)
    if args.stage == "accounts" or getattr(args, "with_accounts", False):
        if not plan["errors"]:
            add_account_positions(api, plan, snapshot, args.stage)
    print_plan(plan)
    if plan["errors"]:
        raise ValueError("预检发现未解决项，未写入；请修正映射或在系统中处理冲突后重试")
    apply = args.apply
    if getattr(args, "interactive", False):
        apply = input("确认以上目标及新增清单后，输入 yes 开始导入（回车取消）：").strip().lower() == "yes"
        if not apply:
            print("已取消，未写入。")
            return plan
    if apply:
        required = ({"position:create"} if args.stage == "positions" and any(not row["id"] for row in plan["positions"]) else set())
        if plan.get("accounts"):
            required.update({"user_profile:detail", "user_profile:update"})
        if args.stage == "assignments" and plan["assignments"]:
            required = {"hr_position_assignment:create"}
        if args.stage == "positions" and any(not row["id"] for row in plan["departments"]):
            required.add("department:create")
        if with_knowledge:
            required.add("knowledge:authorization:manage")
        if required - set(actor.get("permissions", [])):
            raise ValueError("当前用户缺少本批新增动作权限，未写入")
        apply_plan(api, plan, args.stage)
    else:
        print("仅预览，未写入。核对目标和清单后，在相同命令末尾加 --apply。")
    return plan


def choose(rows, label, name_key):
    if not rows:
        raise ValueError(f"没有可用的{label}，请先在 ERP 中配置")
    if len(rows) == 1:
        print(f"{label}：{rows[0][name_key]}")
        return rows[0]
    for index, row in enumerate(rows, 1):
        print(f"  {index}. {row[name_key]}")
    value = input(f"选择{label}序号：").strip()
    if not value.isdecimal() or not 1 <= int(value) <= len(rows):
        raise ValueError(f"{label}序号无效")
    return rows[int(value) - 1]


def interactive_mapping(args, api, bundle, *, model_defaults=None):
    """普通初始化不需要环境 JSON；唯一选项直接使用，多选时让操作者选择。"""
    actor = api.request("GET", "/api/auth/me")
    args.tenant_no = actor["tenant_no"]
    org = choose(school_orgs(api), "目标学校", "org_name")
    args.org_no = org["org_no"]
    connection = choose([row for row in api.request("GET", "/api/knowledge/connections")
        if row["org_id"] == org["id"] and row["is_active"]], "知识引擎连接", "connection_name")
    models = api.request("GET", "/api/knowledge/connections/" + quote(connection["id"], safe="") + "/models")
    embedding = connection.get("weknora_embedding_model_no") or getattr(model_defaults, "knowledge_position_embedding_model", None)
    summary = connection.get("weknora_summary_model_no") or getattr(model_defaults, "knowledge_position_summary_model", None)
    if embedding or summary:
        from app.modules.knowledge.position_lifecycle import model_no
        # 与岗位自动建库一致，配置可写模型编号或名称，且必须匹配模型类型。
        embedding = model_no(models, embedding, "Embedding") if embedding else None
        summary = model_no(models, summary, "KnowledgeQA") if summary else None
    if not embedding:
        embedding = choose([row for row in models if row["type"] == "Embedding"], "向量模型", "name")["external_no"]
    print(f"采用向量模型：{embedding}；摘要模型：{summary or '不配置'}")
    mapping = mapping_template(bundle)
    mapping["knowledge"].update(connection_name=connection["connection_name"], embedding_model_no=embedding, summary_model_no=summary)
    departments = api.pages("/api/department/list", org_id=org["id"])
    selected = {row["department_name"] for row in bundle["positions"] if row["review_status"] == "名称明确"}
    for name in sorted(selected):
        if any(row["org_id"] == org["id"] and row["department_name"] == name for row in departments):
            continue
        number = input(f"未找到部门“{name}”：填写已有部门编号以关联，或回车按模板新建：").strip()
        if number:
            mapping["departments"][name] = number
    return mapping


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    interactive = "--interactive" in argv
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, required=True, help="由部署方准备的岗位初始化 JSON")
    parser.add_argument("--interactive", action="store_true", help="交互选择目标租户、学校及知识库配置")
    parser.add_argument("--mapping", type=Path, help="部门、人员、主岗及日期映射 JSON")
    offline = parser.add_mutually_exclusive_group()
    offline.add_argument("--write-mapping", type=Path, help="离线生成映射模板，不覆盖已有文件")
    offline.add_argument("--check-file", action="store_true", help="仅离线校验源文件，不连接 ERP")
    parser.add_argument("--schema", help="已登记的租户 schema；参数模式默认使用 backend/.env 的默认租户")
    parser.add_argument("--tenant-no", help="目标租户编号；无参数运行时交互选择租户")
    parser.add_argument("--user-id", help="审计动作人的租户用户 ID；多个内置管理员时指定")
    parser.add_argument("--org-no", help="目标学校编号；只有一所可用学校时可省略，不支持旧校区")
    parser.add_argument("--stage", choices=("positions", "knowledge", "assignments", "accounts"), default="positions")
    parser.add_argument("--with-accounts", action="store_true", help="同时按启用角色与岗位同名唯一匹配，为已有启用账号补充岗位")
    parser.add_argument("--with-knowledge", action="store_true", help="岗位阶段同时创建并绑定岗位专用知识库，须填写映射文件 knowledge 配置")
    parser.add_argument("--apply", action="store_true", help="预检通过后调用业务服务写入；默认只预览")
    args = parser.parse_args(argv)
    args.interactive = interactive
    if interactive:
        args.with_knowledge = True
        args.with_accounts = True
    if args.with_accounts and args.stage not in {"positions", "knowledge"}:
        parser.error("--with-accounts 仅与 --stage positions 或 knowledge 一起使用；单独补岗用 --stage accounts")
    if args.with_knowledge and args.stage != "positions":
        parser.error("--with-knowledge 仅与 --stage positions 一起使用")
    if (args.check_file or args.write_mapping) and args.apply:
        parser.error("离线操作不能与 --apply 同时使用")
    bundle = load_bundle(args.file)
    if args.write_mapping:
        with args.write_mapping.open("x", encoding="utf-8") as handle:
            json.dump(mapping_template(bundle), handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        print("映射模板已生成；请核对填写，不含密码或令牌。")
        return 0
    if args.check_file:
        load_mapping(args.mapping, bundle)
        counts = Counter(row["review_status"] for row in bundle["positions"])
        print(f"文件有效：岗位 {len(bundle['positions'])}，任职候选 {len(bundle.get('assignment_candidates', []))}；待核对岗位 {counts['待核对']}。未连接 ERP。")
        return 0
    import import_positions_local
    import_positions_local.run_local(args, sys.modules[__name__])
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, httpx.HTTPError) as error:
        # 网络错误只显示类型，避免把请求头或服务端原文写入终端日志。
        print("错误：" + (str(error) if isinstance(error, ValueError) else type(error).__name__))
        raise SystemExit(1)
