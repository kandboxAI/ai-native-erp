# 数据字典（业务版）

| 项目 | 内容 |
|---|---|
| 版本 | 设计态 v0.1（2026-10-06） |
| 适用 | 按新规范重建后的教育 AI 管理系统数据库 |
| 依据 | [数据库命名与建模规范](../database-naming-convention.md)、[教育领域数据模型](../education-domain-data-model.md)、[MES 领域数据模型](../mes-domain-data-model.md)、[数据库现状差异与整改方案](../database-migration-plan.md) |
| 规模 | 22 个业务领域、157 张表、143 个数据字典 |
| 配套 | [写 SQL 指南（AI 与分析人员）](ai-sql-guide.md)、[结构目录 YAML](schema-catalog.yaml)、[建表语句](schema.sql)、[ER 图](er-diagram.html) |

> 新数据库尚未建出，本字典由设计文档生成。建库后改为由数据库注释与语义模型重新生成，并以数据库为准。

## 怎么读这份字典

- **每张表**都写明：用途、**一行代表什么**、表的分类、字段清单。
- **类型**用业务说法表示：“引用：学生”表示这个字段指向某个学生；“选项：请假类型”表示取值来自某个数据字典，点击可看取值。
- **快照**字段保存当时的值，例如请假时的班级名称；之后班级改名，快照不变。
- **敏感**字段标出“个人”或“机密”：个人信息按权限查看；机密信息单独存放、加密，只有少数岗位能看。
- 表的分类：
  - **事实**：记录业务事件，度量通常来自这里。
  - **维度**：用于筛选和分组的公共对象；连接时只作叶子，不作中转。
  - **桥接**：表达多对多或带有效期的归属关系。
  - **实体**：业务对象本身。
  - **日志**：只追加的记录。

## 通用字段

以下字段在大多数表中都有，下文各表不再逐一说明：

| 字段 | 中文名 | 说明 |
|---|---|---|
| `id` | 主键 | 每行的唯一标识（学生、教师等角色表也是 `id`；只有人员、外部机构两张表的主键是 `party_id`） |
| `org_id` | 所属组织 | 属于哪所学校或哪个校区；用户能看到哪些数据按它判断 |
| `created_at / created_by` | 创建时间 / 创建人 |  |
| `updated_at / updated_by` | 修改时间 / 修改人 |  |
| `deleted_at / deleted_by` | 删除时间 / 删除人 | 只在主数据和配置表中出现；有值表示已删除，正常查询看不到 |
| （租户） |  | 每个租户（一个教育集团或一所学校）的数据在自己的 schema 中，业务表没有 `tenant_id`；`public` 中的登录认证表与租户目录没有 `org_id`，创建人、修改人引用登录账号 |
| `flex_form` | 扩展字段 | 学校自定义的附加字段，例如请假单上的“是否离校” |

## 目录

1. [登录认证与租户目录](#dom-auth)：[登录账号](#t-auth_user)、[外部身份](#t-auth_identity)、[密码历史](#t-auth_password_history)、[租户](#t-auth_tenant)、[租户启用的能力包](#t-auth_tenant_plugin)、[账号可进入的租户](#t-auth_membership)、[登录日志](#t-auth_login_log)
2. [组织](#dom-org)：[组织](#t-sys_org)、[部门](#t-sys_department)、[系统参数](#t-sys_setting)
3. [用户与权限](#dom-rbac)：[租户内用户](#t-sys_user)、[用户可访问的组织](#t-sys_user_org)、[角色](#t-sys_role)、[用户角色](#t-sys_user_role)、[权限](#t-sys_permission)、[角色权限](#t-sys_role_permission)、[菜单](#t-sys_menu)、[角色菜单](#t-sys_role_menu)、[用户菜单收藏](#t-sys_user_favorite)、[小程序菜单](#t-sys_miniapp_menu)、[用户小程序常用菜单](#t-sys_user_miniapp_favorite)、[角色小程序菜单](#t-sys_role_miniapp_menu)
4. [数据字典](#dom-dict)：[字典](#t-sys_dict)、[字典项](#t-sys_dict_item)
5. [人员与主体](#dom-person)：[主体](#t-md_party)、[人员](#t-md_person)、[人员身份信息](#t-md_person_pii)、[人员联系方式](#t-md_person_contact)、[外部机构](#t-md_organization)、[员工银行账户](#t-hr_employee_bank_account)
6. [学年与教学资源](#dom-calendar)：[学年](#t-edu_academic_year)、[学期](#t-edu_term)、[节次](#t-edu_time_slot)、[教室场地](#t-edu_room)、[专业](#t-edu_major)、[课程](#t-edu_course)
7. [学生与学籍](#dom-student)：[学生（在校身份）](#t-edu_student)、[学籍](#t-edu_registration)、[学籍异动](#t-edu_registration_change)、[学生离校联办](#t-edu_grad_exit)、[离校资产核查](#t-edu_grad_asset_check)、[离校资产核查明细](#t-edu_grad_asset_check_line)、[离校资产核查操作流水](#t-edu_grad_asset_check_action)
8. [班级](#dom-class)：[班级](#t-edu_class)、[班级专业](#t-edu_class_major)、[班级成员](#t-edu_class_member)、[班主任任职](#t-edu_class_head_teacher)
9. [教师](#dom-teacher)：[教师](#t-edu_teacher)、[教师课程能力](#t-edu_teacher_course)、[教师排课配置](#t-edu_teacher_schedule_profile)、[教师不可排时间](#t-edu_teacher_unavailable)
10. [开课与课表](#dom-schedule)：[开课计划](#t-edu_course_offering)、[任课](#t-edu_offering_teacher)、[排课规则](#t-edu_scheduling_rule)、[课表方案](#t-edu_schedule_plan)、[课表条目](#t-edu_schedule_entry)、[调代课](#t-edu_schedule_change)
11. [考勤与请假](#dom-attendance)：[考勤场次](#t-edu_attendance_session)、[考勤记录](#t-edu_attendance_record)、[学生请假](#t-edu_leave_request)
12. [考试与成绩](#dom-score)：[考试](#t-edu_exam)、[成绩登记单](#t-edu_score_sheet)、[成绩](#t-edu_score)、[成绩等级规则](#t-edu_score_level_rule)、[成绩修改历史](#t-edu_score_history)
13. [监护与家校](#dom-guardian)：[监护人](#t-edu_guardian)、[监护关系](#t-edu_student_guardian)、[家校绑定申请](#t-edu_guardian_binding)
14. [评教与满意度](#dom-evaluation)：[听评课模板](#t-edu_lesson_evaluation_template)、[听评课任务](#t-edu_lesson_evaluation_task)、[评课记录](#t-edu_lesson_evaluation_assignment)、[评课维度得分](#t-edu_lesson_evaluation_score)、[满意度调查](#t-edu_survey)、[调查项](#t-edu_survey_item)、[调查参与学生](#t-edu_survey_participant)、[调查提交](#t-edu_survey_submission)、[调查答案](#t-edu_survey_answer)、[教案检查任务](#t-edu_lesson_plan_check_task)、[教案任务选中教师](#t-edu_lesson_plan_task_teacher)、[教师教案任务](#t-edu_lesson_plan_assignment)、[应交教案](#t-edu_lesson_plan_requirement)、[教案提交版本](#t-edu_lesson_plan_submission)、[作业收集任务](#t-edu_homework_task)、[学生作业任务](#t-edu_homework_recipient)、[学生作业提交版本](#t-edu_homework_submission)、[班主任考核台账](#t-edu_homeroom_ledger)、[班主任月度绩效](#t-edu_homeroom_performance)、[班主任基础津贴规则](#t-edu_homeroom_base_allowance_rule)、[班主任基础管理津贴](#t-edu_homeroom_base_allowance)、[班主任绩效津贴规则](#t-edu_homeroom_performance_allowance_rule)、[班主任月度津贴汇总](#t-edu_homeroom_allowance)
15. [招生](#dom-admission)：[招生老师](#t-edu_adm_teacher)、[招生工作记录](#t-edu_adm_work_log)、[招生核算](#t-edu_adm_settlement)、[招生核算明细](#t-edu_adm_settlement_line)、[招生计划](#t-edu_adm_campaign)、[招生名额](#t-edu_adm_campaign_quota)、[招生线索](#t-adm_lead)、[跟进记录](#t-adm_follow_up)、[报名](#t-edu_adm_application)、[录取](#t-adm_offer)
16. [收费](#dom-fee)：[收费项目](#t-fee_item)、[收费标准](#t-fee_standard)、[账单](#t-fee_bill)、[账单明细](#t-fee_bill_line)、[减免](#t-fee_waiver)、[收款](#t-fee_payment)、[收款分配](#t-fee_payment_allocation)、[退费](#t-fee_refund)
17. [物资与库存](#dom-inventory)：[物料分类](#t-md_item_category)、[物料](#t-md_item)、[供应商分类](#t-md_supplier_category)、[供应商](#t-md_supplier)、[供应商收款账户](#t-md_supplier_bank_account)、[仓库](#t-inv_warehouse)、[物料仓库设置](#t-inv_item_warehouse_setting)、[批次](#t-inv_lot)、[库存余额](#t-inv_stock_balance)、[库存流水](#t-inv_stock_transaction)、[库存单据类型](#t-inv_stock_order_type)、[库存单据](#t-inv_stock_order)、[库存单据明细](#t-inv_stock_order_line)、[物资领用申请](#t-inv_material_requisition)、[物资领用申请明细](#t-inv_material_requisition_line)、[物资领用操作记录](#t-inv_material_requisition_event)
18. [资产与设备](#dom-asset)：[资产位置](#t-asset_location)、[场所数量资产](#t-asset_location_item)、[单件设备台账](#t-asset_register)、[资产交接单](#t-asset_handover)、[资产交接明细](#t-asset_handover_line)、[资产变更事件](#t-asset_change_event)、[设备报废处置](#t-asset_disposal)
19. [审批流程](#dom-workflow)：[流程定义](#t-wf_definition)、[流程版本](#t-wf_definition_version)、[流程实例](#t-wf_instance)、[审批任务](#t-wf_task)、[审批候选人](#t-wf_task_candidate)、[审批记录](#t-wf_task_action)、[抄送记录](#t-wf_cc_record)
20. [通知与公告](#dom-notify)：[公告](#t-ntf_notice)、[公告接收范围](#t-ntf_notice_target)、[公告阅读记录](#t-ntf_notice_read)、[通知场景](#t-ntf_scene)、[场景渠道](#t-ntf_scene_channel)、[通知模板](#t-ntf_template)、[通知路由](#t-ntf_route)、[站内通知](#t-ntf_notification)、[通知接收人](#t-ntf_recipient)、[通知偏好](#t-ntf_preference)、[通知渠道绑定](#t-ntf_channel_binding)、[通知投递日志](#t-ntf_delivery_log)、[通知事件日志](#t-ntf_event_log)
21. [审计与集成](#dom-audit)：[操作日志](#t-audit_operation_log)、[事件出站](#t-int_outbox_event)
22. [AI 资源检索](#dom-ai)：[AI 资源索引版本](#t-ai_resource_bundle)、[AI 资源索引定义](#t-ai_resource_document)、[AI 资源活动索引](#t-ai_resource_active)
23. [数据字典取值](#dicts)

<a id="dom-auth"></a>

## 1. 登录认证与租户目录

登录账号、认证记录与租户目录。只有这一组表位于 `public`；其余都在租户 schema 中，每个租户一个（`t_<租户编号>`，本地默认 `t_edu`）。一个登录账号可以进入多个租户。

```mermaid
erDiagram
    auth_user["登录账号"] {
        主键 id PK "主键"
        文本 email "登录邮箱"
        文本 mobile "登录手机号"
    }
    auth_identity["外部身份"] {
        主键 id PK "主键"
        引用 auth_user_id FK "登录账号"
        选项 provider "身份提供方"
    }
    auth_password_history["密码历史"] {
        主键 id PK "主键"
        引用 auth_user_id FK "登录账号"
    }
    auth_tenant["租户"] {
        主键 id PK "主键"
        文本 tenant_no "租户编号"
        文本 schema_name "租户 schema"
    }
    auth_tenant_plugin["租户启用的能力包"] {
        主键 id PK "主键"
        引用 tenant_id FK "所属租户"
        选项 provisioning_status_code "开通状态"
    }
    auth_membership["账号可进入的租户"] {
        主键 id PK "主键"
        引用 auth_user_id FK "登录账号"
        引用 tenant_id FK "租户"
    }
    auth_login_log["登录日志"] {
        主键 id PK "主键"
        引用 auth_user_id FK "登录账号"
    }
    auth_user ||--o{ auth_identity : "登录账号"
    auth_user ||--o{ auth_password_history : "登录账号"
    auth_tenant ||--o{ auth_tenant_plugin : "所属租户"
    auth_user ||--o{ auth_membership : "登录账号"
    auth_tenant ||--o{ auth_membership : "租户"
    auth_user |o--o{ auth_login_log : "登录账号"
```

<a id="t-auth_user"></a>

### 登录账号　`auth_user`

统一登录的账号。登录成功后，进入哪个租户、看到哪些数据，由该租户 schema 中的租户内用户 `sys_user` 决定。

**一行代表**：一个可以登录的账号（全局唯一，不属于任何租户）　·　**分类**：实体　·　**位置**：`public.auth_user`　·　**来自现有表**：`users`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 登录邮箱 | `email` | 文本 |  | 敏感：个人；全局唯一 |
| 登录手机号 | `mobile` | 文本 |  | 敏感：个人；全局唯一 |
| 密码哈希 | `password_hash` | 文本 |  | 敏感：机密；只供认证服务读取 |
| 是否启用 | `is_active` | 是 / 否 | 是 | 停用后不能登录 |
| 邮箱是否已验证 | `is_email_verified` | 是 / 否 | 是 |  |
| 最近改密时间 | `password_changed_at` | 日期时间 |  |  |
| 下次登录必须改密 | `is_password_change_required` | 是 / 否 | 是 |  |
| 连续登录失败次数 | `failed_login_count` | 整数 | 是 | 达到阈值后锁定 |
| 锁定截止时间 | `locked_until` | 日期时间 |  |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（登录邮箱）；（登录手机号）

<a id="t-auth_identity"></a>

### 外部身份　`auth_identity`

微信、企业微信等外部身份与登录账号的绑定，用于扫码或一键登录。

**一行代表**：一个账号绑定的一个外部登录身份　·　**分类**：实体　·　**位置**：`public.auth_identity`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 登录账号 | `auth_user_id` | 引用：[登录账号](#t-auth_user) | 是 |  |
| 身份提供方 | `provider` | 选项：[通知服务商](#d-ntf_provider) | 是 |  |
| 应用 ID | `appid` | 文本 | 是 |  |
| 外部用户标识 | `external_user_no` | 文本 | 是 | 敏感：个人；如微信 openid |
| 微信 unionid | `unionid` | 文本 |  | 敏感：个人 |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

<a id="t-auth_password_history"></a>

### 密码历史　`auth_password_history`

用于“不得与最近 N 次密码相同”的校验。

**一行代表**：一次密码设置　·　**分类**：日志　·　**位置**：`public.auth_password_history`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 登录账号 | `auth_user_id` | 引用：[登录账号](#t-auth_user) | 是 |  |
| 历史密码哈希 | `password_hash` | 文本 | 是 | 敏感：机密 |

通用字段：`id`、`created_at`

<a id="t-auth_tenant"></a>

### 租户　`auth_tenant`

租户目录。每个租户的业务数据在自己的 schema 中（`schema_name`），不同租户互不可见；登录时据此切换 schema。

**一行代表**：一个租户（一个教育集团或一所学校）　·　**分类**：维度　·　**位置**：`public.auth_tenant`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 租户编号 | `tenant_no` | 文本 | 是 | 小写字母、数字、下划线；schema 名为 t_<租户编号> |
| 租户名称 | `tenant_name` | 文本 | 是 |  |
| 租户 schema | `schema_name` | 文本 | 是 | 如 t_edu；创建后不修改 |
| 是否启用 | `is_active` | 是 / 否 | 是 | 停用后该租户的用户不能登录 |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（租户编号）；（租户 schema）

<a id="t-auth_tenant_plugin"></a>

### 租户启用的能力包　`auth_tenant_plugin`

租户级能力包开通记录；ready 且 is_active 才允许请求，停用保留业务数据。

**一行代表**：某个租户对某个能力包的启用状态　·　**分类**：桥接　·　**位置**：`public.auth_tenant_plugin`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 所属租户 | `tenant_id` | 引用：[租户](#t-auth_tenant) | 是 | 删除租户时级联删除 |
| 能力包稳定标识 | `plugin_key` | 文本 | 是 | 与 plugin.toml 的 key 一致 |
| 最近成功开通的代码版本 | `installed_version` | 文本 |  | 迁移修订以租户 alembic_version 为准 |
| 开通状态 | `provisioning_status_code` | 选项：[租户能力包开通状态](#d-auth_tenant_plugin_provisioning_status) | 是 | pending、installing、ready、failed |
| 是否启用 | `is_active` | 是 / 否 | 是 | 只有 ready 且启用时开放入口 |
| 最近一次启用时间 | `enabled_at` | 日期时间 |  |  |
| 最近开通失败的异常类别 | `last_error_type` | 文本 |  | 不包含连接串、凭据或个人信息 |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（所属租户、能力包稳定标识）

<a id="t-auth_membership"></a>

### 账号可进入的租户　`auth_membership`

登录后供用户选择进入哪个租户。由开通、停用租户内用户的流程同步维护。

**一行代表**：一个账号可以进入的一个租户　·　**分类**：桥接　·　**位置**：`public.auth_membership`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 登录账号 | `auth_user_id` | 引用：[登录账号](#t-auth_user) | 是 |  |
| 租户 | `tenant_id` | 引用：[租户](#t-auth_tenant) | 是 |  |
| 最近进入时间 | `last_entered_at` | 日期时间 |  |  |
| 是否可进入 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（登录账号、租户）

<a id="t-auth_login_log"></a>

### 登录日志　`auth_login_log`

成功和失败的登录都记录。

**一行代表**：一次登录尝试　·　**分类**：日志　·　**位置**：`public.auth_login_log`　·　**默认时间字段**：`created_at`　·　**来自现有表**：`login_logs`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 登录账号 | `auth_user_id` | 引用：[登录账号](#t-auth_user) |  | 登录失败且账号不存在时为空 |
| 登录名 | `login_name` | 文本 |  | 敏感：个人；用户输入的邮箱或手机号 |
| IP 地址 | `ip_address` | 文本 |  | 敏感：个人 |
| 终端信息 | `user_agent` | 长文本 |  |  |
| 是否成功 | `is_success` | 是 / 否 | 是 |  |
| 结果说明 | `message` | 长文本 |  |  |

通用字段：`id`、`created_at`

<a id="dom-org"></a>

## 2. 组织

本租户的组织树（集团 → 学校 → 校区）、部门、系统参数。几乎所有业务数据都通过 `org_id` 归属到某个学校或校区。

```mermaid
erDiagram
    sys_org["组织"] {
        主键 id PK "主键"
        编号 org_no "组织编号"
        选项 org_type_code "组织类型"
        引用 parent_id FK "上级组织"
    }
    sys_department["部门"] {
        主键 id PK "主键"
        编号 department_no "部门编号"
        引用 parent_id FK "上级部门"
        引用 manager_user_id FK "部门负责人"
    }
    sys_setting["系统参数"] {
        主键 id PK "主键"
        标识 setting_key "参数标识"
        选项 value_type_code "值类型"
        选项 setting_group_code "参数分组"
    }
    sys_user["租户内用户（其他领域）"]
    sys_org |o--o{ sys_org : "上级组织"
    sys_department |o--o{ sys_department : "上级部门"
    sys_user |o--o{ sys_department : "部门负责人"
```

<a id="t-sys_org"></a>

### 组织　`sys_org`

本租户内部的组织架构。教学数据的 `org_id` 指向校区；只有一个校区的学校，校区即学校本身。

**一行代表**：组织树中的一个节点（集团、学校或校区）　·　**分类**：维度　·　**位置**：`t_edu.sys_org`　·　**软删除**：是　·　**来自现有表**：`organizations`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 组织编号 | `org_no` | 编号 | 是 |  |
| 组织名称 | `org_name` | 文本 | 是 |  |
| 组织类型 | `org_type_code` | 选项：[组织类型](#d-sys_org_type) | 是 |  |
| 上级组织 | `parent_id` | 引用：[组织](#t-sys_org) |  |  |
| 联系人 | `contact_name` | 文本 |  | 敏感：个人 |
| 联系电话 | `contact_phone` | 文本 |  | 敏感：个人 |
| 省 | `province` | 文本 |  |  |
| 市 | `city` | 文本 |  |  |
| 区县 | `district` | 文本 |  |  |
| 详细地址 | `address` | 文本 |  |  |
| 排序 | `sort_no` | 整数 |  |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |
| 备注 | `remark` | 长文本 |  |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（组织编号）

<a id="t-sys_department"></a>

### 部门　`sys_department`

部门树；负责人引用租户内用户。

**一行代表**：一个部门（如教务科、学生科、教研组）　·　**分类**：维度　·　**位置**：`t_edu.sys_department`　·　**软删除**：是　·　**来自现有表**：`departments`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 部门编号 | `department_no` | 编号 | 是 |  |
| 部门名称 | `department_name` | 文本 | 是 |  |
| 上级部门 | `parent_id` | 引用：[部门](#t-sys_department) |  |  |
| 部门负责人 | `manager_user_id` | 引用：[租户内用户](#t-sys_user) |  |  |
| 排序 | `sort_no` | 整数 |  |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |
| 备注 | `remark` | 长文本 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、部门编号）

<a id="t-sys_setting"></a>

### 系统参数　`sys_setting`

代码读取的系统参数，`setting_key` 由代码定义，创建后不可修改。

**一行代表**：一个系统参数　·　**分类**：实体　·　**位置**：`t_edu.sys_setting`　·　**软删除**：是　·　**来自现有表**：`system_settings`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 参数标识 | `setting_key` | 程序标识 | 是 | 代码中引用，如 password_min_length |
| 参数名称 | `setting_name` | 文本 | 是 |  |
| 参数值 | `setting_value` | 文本 |  |  |
| 值类型 | `value_type_code` | 选项：[参数值类型](#d-sys_value_type) | 是 |  |
| 参数分组 | `setting_group_code` | 选项：[参数分组](#d-sys_setting_group) |  |  |
| 说明 | `description` | 文本 |  |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（参数标识）

<a id="dom-rbac"></a>

## 3. 用户与权限

租户内用户、角色、权限、菜单。代码只判断权限；角色是学校配置的权限组合。

```mermaid
erDiagram
    sys_user["租户内用户"] {
        主键 id PK "主键"
        引用 auth_user_id FK "登录账号"
        引用 department_id FK "所属部门"
        选项 org_access_mode_code "组织访问方式"
    }
    sys_user_org["用户可访问的组织"] {
        主键 id PK "主键"
        引用 user_id FK "用户"
        选项 access_type_code "授权类型"
    }
    sys_role["角色"] {
        主键 id PK "主键"
        编号 role_no "角色编号"
        选项 data_scope_code "数据范围"
    }
    sys_user_role["用户角色"] {
        主键 id PK "主键"
        引用 user_id FK "用户"
        引用 role_id FK "角色"
    }
    sys_permission["权限"] {
        主键 id PK "主键"
        标识 permission_key "权限标识"
        选项 module_code "所属模块"
    }
    sys_role_permission["角色权限"] {
        主键 id PK "主键"
        引用 role_id FK "角色"
        引用 permission_id FK "权限"
        选项 data_scope_code "数据范围"
    }
    sys_menu["菜单"] {
        主键 id PK "主键"
        标识 menu_key "菜单标识"
        选项 menu_type_code "菜单类型"
        引用 parent_id FK "上级菜单"
        引用 permission_id FK "所需权限"
        选项 open_target_code "打开方式"
    }
    sys_role_menu["角色菜单"] {
        主键 id PK "主键"
        引用 role_id FK "角色"
        引用 menu_id FK "菜单"
    }
    sys_user_favorite["用户菜单收藏"] {
        主键 id PK "主键"
        引用 user_id FK "收藏用户"
        引用 menu_id FK "收藏菜单"
    }
    sys_miniapp_menu["小程序菜单"] {
        主键 id PK "主键"
        选项 portal_code "门户"
    }
    sys_user_miniapp_favorite["用户小程序常用菜单"] {
        主键 id PK "主键"
        引用 user_id FK "收藏用户"
        引用 miniapp_menu_id FK "小程序菜单"
    }
    sys_role_miniapp_menu["角色小程序菜单"] {
        主键 id PK "主键"
        引用 role_id FK "角色"
        引用 miniapp_menu_id FK "小程序菜单"
    }
    auth_user["登录账号（其他领域）"]
    sys_department["部门（其他领域）"]
    auth_user ||--o{ sys_user : "登录账号"
    sys_department |o--o{ sys_user : "所属部门"
    sys_user ||--o{ sys_user_org : "用户"
    sys_user ||--o{ sys_user_role : "用户"
    sys_role ||--o{ sys_user_role : "角色"
    sys_role ||--o{ sys_role_permission : "角色"
    sys_permission ||--o{ sys_role_permission : "权限"
    sys_menu |o--o{ sys_menu : "上级菜单"
    sys_permission |o--o{ sys_menu : "所需权限"
    sys_role ||--o{ sys_role_menu : "角色"
    sys_menu ||--o{ sys_role_menu : "菜单"
    sys_user ||--o{ sys_user_favorite : "收藏用户"
    sys_menu ||--o{ sys_user_favorite : "收藏菜单"
    sys_user ||--o{ sys_user_miniapp_favorite : "收藏用户"
    sys_miniapp_menu ||--o{ sys_user_miniapp_favorite : "小程序菜单"
    sys_role ||--o{ sys_role_miniapp_menu : "角色"
    sys_miniapp_menu ||--o{ sys_role_miniapp_menu : "小程序菜单"
```

<a id="t-sys_user"></a>

### 租户内用户　`sys_user`

用户进入租户后的身份：所属组织、部门、角色都挂在这里。姓名、电话等人员信息在 `md_person`（经 `md_person.user_id` 关联）。

**一行代表**：一个登录账号在一个租户中的用户身份　·　**分类**：实体　·　**位置**：`t_edu.sys_user`　·　**软删除**：是　·　**来自现有表**：`user_profiles`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 登录账号 | `auth_user_id` | 引用：[登录账号](#t-auth_user) | 是 | 跨 schema 引用 `public.auth_user`；本租户内唯一 |
| 显示名称 | `display_name` | 文本 | 是 | 敏感：个人 |
| 头像 | `avatar_url` | 链接 |  |  |
| 所属部门 | `department_id` | 引用：[部门](#t-sys_department) |  |  |
| 组织访问方式 | `org_access_mode_code` | 选项：[组织访问方式](#d-sys_org_access_mode) | 是 |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（登录账号）

<a id="t-sys_user_org"></a>

### 用户可访问的组织　`sys_user_org`

用户除主组织外还能访问的组织（如集团管理人员访问多个校区）。

**一行代表**：一个用户被授权访问的一个组织　·　**分类**：桥接　·　**位置**：`t_edu.sys_user_org`　·　**来自现有表**：`user_profile_organizations`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 用户 | `user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 授权类型 | `access_type_code` | 选项：[组织授权类型](#d-sys_user_org_access_type) | 是 |  |
| 是否主组织 | `is_primary` | 是 / 否 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（用户、所属组织）

<a id="t-sys_role"></a>

### 角色　`sys_role`

角色是学校配置的权限与数据范围组合。代码不按角色名判断；内置管理员角色以 `is_builtin` 防止删除，数据范围为全部、拥有全部权限。

**一行代表**：一个角色　·　**分类**：实体　·　**位置**：`t_edu.sys_role`　·　**软删除**：是　·　**来自现有表**：`roles`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 角色编号 | `role_no` | 编号 | 是 |  |
| 角色名称 | `role_name` | 文本 | 是 |  |
| 说明 | `description` | 长文本 |  |  |
| 数据范围 | `data_scope_code` | 选项：[数据范围](#d-sys_data_scope) | 是 |  |
| 是否内置 | `is_builtin` | 是 / 否 | 是 | 内置角色不可删除 |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（角色编号）

<a id="t-sys_user_role"></a>

### 用户角色　`sys_user_role`

**一行代表**：一个用户拥有的一个角色　·　**分类**：桥接　·　**位置**：`t_edu.sys_user_role`　·　**来自现有表**：`user_roles`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 用户 | `user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 角色 | `role_id` | 引用：[角色](#t-sys_role) | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（用户、角色）

<a id="t-sys_permission"></a>

### 权限　`sys_permission`

权限由代码定义，开通租户时从模板生成；接口按 `permission_key` 校验。

**一行代表**：一个功能权限点　·　**分类**：实体　·　**位置**：`t_edu.sys_permission`　·　**软删除**：是　·　**来自现有表**：`permissions`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 权限标识 | `permission_key` | 程序标识 | 是 | 如 leave:approve |
| 权限名称 | `permission_name` | 文本 | 是 |  |
| 所属模块 | `module_code` | 选项：[系统模块](#d-sys_module) | 是 |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（权限标识）

<a id="t-sys_role_permission"></a>

### 角色权限　`sys_role_permission`

**一行代表**：一个角色拥有的一个权限　·　**分类**：桥接　·　**位置**：`t_edu.sys_role_permission`　·　**来自现有表**：`role_permissions`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 角色 | `role_id` | 引用：[角色](#t-sys_role) | 是 |  |
| 权限 | `permission_id` | 引用：[权限](#t-sys_permission) | 是 |  |
| 数据范围 | `data_scope_code` | 选项：[数据范围](#d-sys_data_scope) |  | 为空时取角色的数据范围 |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（角色、权限）

<a id="t-sys_menu"></a>

### 菜单　`sys_menu`

菜单每个租户一份，`menu_key` 对应前端页面组件。

**一行代表**：管理端的一个菜单、目录或按钮　·　**分类**：实体　·　**位置**：`t_edu.sys_menu`　·　**软删除**：是　·　**来自现有表**：`system_menus`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 菜单标识 | `menu_key` | 程序标识 | 是 |  |
| 菜单名称 | `menu_name` | 文本 | 是 |  |
| 菜单类型 | `menu_type_code` | 选项：[菜单类型](#d-sys_menu_type) | 是 |  |
| 上级菜单 | `parent_id` | 引用：[菜单](#t-sys_menu) |  |  |
| 路由路径 | `path` | 文本 |  |  |
| 页面组件 | `component` | 文本 |  |  |
| 图标 | `icon` | 文本 |  |  |
| 所需权限 | `permission_id` | 引用：[权限](#t-sys_permission) |  |  |
| 是否外链 | `is_external` | 是 / 否 | 是 |  |
| 外链地址 | `external_url` | 链接 |  |  |
| 打开方式 | `open_target_code` | 选项：[打开方式](#d-sys_open_target) |  |  |
| 排序 | `sort_no` | 整数 |  |  |
| 是否显示 | `is_visible` | 是 / 否 | 是 |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |
| 备注 | `remark` | 长文本 |  |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（菜单标识）

<a id="t-sys_role_menu"></a>

### 角色菜单　`sys_role_menu`

**一行代表**：一个角色可见的一个菜单　·　**分类**：桥接　·　**位置**：`t_edu.sys_role_menu`　·　**来自现有表**：`role_menus`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 角色 | `role_id` | 引用：[角色](#t-sys_role) | 是 |  |
| 菜单 | `menu_id` | 引用：[菜单](#t-sys_menu) | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（角色、菜单）

<a id="t-sys_user_favorite"></a>

### 用户菜单收藏　`sys_user_favorite`

用户只能收藏当前角色授权菜单树中启用、可见、非外链且可直接打开的叶子页面；`sort_no` 保存用户拖拽后的展示顺序。

**一行代表**：一个租户用户收藏的一个管理端菜单　·　**分类**：桥接　·　**位置**：`t_edu.sys_user_favorite`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 收藏用户 | `user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 收藏菜单 | `menu_id` | 引用：[菜单](#t-sys_menu) | 是 |  |
| 收藏展示顺序 | `sort_no` | 整数 | 是 | 从 0 开始 |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（收藏用户、收藏菜单）；（收藏用户、收藏展示顺序）

<a id="t-sys_miniapp_menu"></a>

### 小程序菜单　`sys_miniapp_menu`

**一行代表**：小程序某个门户中的一个菜单项　·　**分类**：实体　·　**位置**：`t_edu.sys_miniapp_menu`　·　**软删除**：是　·　**来自现有表**：`miniapp_menus`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 门户 | `portal_code` | 选项：[小程序门户](#d-sys_miniapp_portal) | 是 |  |
| 菜单标识 | `menu_key` | 程序标识 | 是 | 门户内唯一 |
| 菜单名称 | `menu_name` | 文本 | 是 |  |
| 分组标识 | `group_key` | 程序标识 |  |  |
| 分组名称 | `group_name` | 文本 |  |  |
| 页面路径 | `path` | 文本 |  |  |
| 排序 | `sort_no` | 整数 |  |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（门户、菜单标识）

<a id="t-sys_user_miniapp_favorite"></a>

### 用户小程序常用菜单　`sys_user_miniapp_favorite`

用户只能选择当前角色已授权、已启用且可直接打开的小程序菜单；数量不设业务上限，`sort_no` 保存用户调整后的首页展示顺序。

**一行代表**：一个租户用户固定的一个小程序入口　·　**分类**：桥接　·　**位置**：`t_edu.sys_user_miniapp_favorite`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 收藏用户 | `user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 小程序菜单 | `miniapp_menu_id` | 引用：[小程序菜单](#t-sys_miniapp_menu) | 是 |  |
| 常用菜单展示顺序 | `sort_no` | 整数 | 是 | 从 0 开始 |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（收藏用户、小程序菜单）；（收藏用户、常用菜单展示顺序）

<a id="t-sys_role_miniapp_menu"></a>

### 角色小程序菜单　`sys_role_miniapp_menu`

**一行代表**：一个角色在小程序中可见的一个菜单　·　**分类**：桥接　·　**位置**：`t_edu.sys_role_miniapp_menu`　·　**来自现有表**：`role_miniapp_menus`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 角色 | `role_id` | 引用：[角色](#t-sys_role) | 是 |  |
| 小程序菜单 | `miniapp_menu_id` | 引用：[小程序菜单](#t-sys_miniapp_menu) | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（角色、小程序菜单）

<a id="dom-dict"></a>

## 4. 数据字典

所有 `_code` 字段的取值都来自这里。每个租户 schema 一份；内置项由平台定义，学校可以在允许扩展的字典中增加自己的取值。

```mermaid
erDiagram
    sys_dict["字典"] {
        主键 id PK "主键"
    }
    sys_dict_item["字典项"] {
        主键 id PK "主键"
        引用 dict_id FK "所属字典"
    }
    sys_dict ||--o{ sys_dict_item : "所属字典"
```

<a id="t-sys_dict"></a>

### 字典　`sys_dict`

每个租户 schema 一份完整字典。内置字典由平台定义，开通租户时生成、升级时同步。

**一行代表**：一个字典（如“请假类型”）　·　**分类**：维度　·　**位置**：`t_edu.sys_dict`　·　**软删除**：是　·　**来自现有表**：`dictionaries`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 字典编码 | `dict_code` | 文本 | 是 | 如 edu_leave_type；字典表自身豁免“_code 引用字典”规则 |
| 字典名称 | `dict_name` | 文本 | 是 |  |
| 说明 | `description` | 长文本 |  |  |
| 学校可否扩展 | `is_tenant_extensible` | 是 / 否 | 是 | 是否允许学校增加自己的字典项 |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（字典编码）

<a id="t-sys_dict_item"></a>

### 字典项　`sys_dict_item`

业务表 `_code` 字段存的就是 `item_code`。内置项由平台定义，学校自己增加的项 `is_builtin` 为否。

**一行代表**：字典中的一个取值　·　**分类**：维度　·　**位置**：`t_edu.sys_dict_item`　·　**软删除**：是　·　**来自现有表**：`dictionary_items`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 所属字典 | `dict_id` | 引用：[字典](#t-sys_dict) | 是 |  |
| 取值编码 | `item_code` | 文本 | 是 | 小写英文，业务表中保存的值 |
| 取值名称 | `item_name` | 文本 | 是 | 界面显示的中文 |
| 排序 | `sort_no` | 整数 |  |  |
| 是否内置 | `is_builtin` | 是 / 否 | 是 | 平台定义的内置项不可删除，只能停用 |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |
| 备注 | `remark` | 长文本 |  |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属字典、取值编码）

<a id="dom-person"></a>

## 5. 人员与主体

一个人终身一条人员记录；学生、教师、监护人是这个人在不同场合的身份。证件与银行信息单独存放。

```mermaid
erDiagram
    md_party["主体"] {
        主键 id PK "主键"
        选项 party_type_code "主体类型"
    }
    md_person["人员"] {
        主键 party_id PK "主键"
        选项 gender_code "性别"
        引用 user_id FK "租户内用户"
    }
    md_person_pii["人员身份信息"] {
        主键 id PK "主键"
        引用 party_id FK "人员"
        选项 identity_type_code "证件类型"
    }
    md_person_contact["人员联系方式"] {
        主键 id PK "主键"
        引用 party_id FK "人员"
        选项 contact_type_code "联系方式类型"
        选项 purpose_code "用途"
    }
    md_organization["外部机构"] {
        主键 party_id PK "主键"
        选项 organization_type_code "机构类型"
    }
    hr_employee_bank_account["员工银行账户"] {
        主键 id PK "主键"
        引用 party_id FK "人员"
    }
    sys_user["租户内用户（其他领域）"]
    sys_user |o--o{ md_person : "租户内用户"
    md_person ||--o{ md_person_pii : "人员"
    md_person ||--o{ md_person_contact : "人员"
    md_person ||--o{ hr_employee_bank_account : "人员"
```

<a id="t-md_party"></a>

### 主体　`md_party`

人员和外部机构的共同父表。

**一行代表**：一个参与业务的主体（自然人或机构）　·　**分类**：实体　·　**位置**：`t_edu.md_party`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 主体类型 | `party_type_code` | 选项：[主体类型](#d-md_party_type) | 是 |  |
| 显示名称 | `display_name` | 文本 | 是 |  |
| 是否有效 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

<a id="t-md_person"></a>

### 人员　`md_person`

子类型表，主键为 `party_id`。学生、教师、监护人都通过 `party_id` 关联到这里。

**一行代表**：一个人（终身一条）　·　**分类**：实体　·　**位置**：`t_edu.md_person`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 主体 ID | `party_id` | 引用：[主体](#t-md_party) | 是 | 主键兼外键，引用 md_party.id |
| 姓名 | `full_name` | 文本 | 是 | 敏感：个人 |
| 性别 | `gender_code` | 选项：[性别](#d-md_gender) |  |  |
| 出生日期 | `birth_date` | 日期 |  | 敏感：个人 |
| 租户内用户 | `user_id` | 引用：[租户内用户](#t-sys_user) |  | 有账号的人才有；本租户内唯一 |
| 照片文件 | `photo_file_id` | 标识 |  | 敏感：个人；引用文件中心 |

通用字段：`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

- 说明：主键为 `party_id`（引用 `md_party.id`），不是 `id`。

<a id="t-md_person_pii"></a>

### 人员身份信息　`md_person_pii`

人员身份信息（personal identity information）：证件类机密信息，单独授权，加密存储。AI 和报表不可读取。

**一行代表**：一个人的一种证件（personal identity information）　·　**分类**：实体　·　**位置**：`t_edu.md_person_pii`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 人员 | `party_id` | 引用：[人员](#t-md_person) | 是 |  |
| 证件类型 | `identity_type_code` | 选项：[证件类型](#d-md_identity_type) | 是 |  |
| 证件号（密文） | `identity_no_encrypted` | 长文本 | 是 | 敏感：机密 |
| 证件号哈希 | `identity_no_hash` | 文本 | 是 | 敏感：机密；用于精确查找与去重 |
| 证件号（脱敏） | `identity_no_masked` | 文本 |  | 敏感：机密；如 3501**********1234 |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（证件类型、证件号哈希）

<a id="t-md_person_contact"></a>

### 人员联系方式　`md_person_contact`

一人可有多个手机号、住址等；登录手机号在 `public.auth_user`，与这里含义不同。

**一行代表**：一个人的一个联系方式　·　**分类**：实体　·　**位置**：`t_edu.md_person_contact`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 人员 | `party_id` | 引用：[人员](#t-md_person) | 是 |  |
| 联系方式类型 | `contact_type_code` | 选项：[联系方式类型](#d-md_contact_type) | 是 |  |
| 联系方式 | `contact_value` | 文本 | 是 | 敏感：个人 |
| 联系方式哈希 | `contact_value_hash` | 文本 |  | 按手机号查人用 |
| 用途 | `purpose_code` | 选项：[联系方式用途](#d-md_contact_purpose) |  |  |
| 是否主要联系方式 | `is_primary` | 是 / 否 | 是 |  |
| 是否已验证 | `is_verified` | 是 / 否 | 是 |  |
| 验证时间 | `verified_at` | 日期时间 |  |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

<a id="t-md_organization"></a>

### 外部机构　`md_organization`

生源学校、实习企业、供应商等外部机构；不是本租户的组织架构（那是 `sys_org`）。子类型表，主键为 `party_id`。

**一行代表**：一个与业务往来的外部机构　·　**分类**：实体　·　**位置**：`t_edu.md_organization`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 主体 ID | `party_id` | 引用：[主体](#t-md_party) | 是 | 主键兼外键，引用 md_party.id |
| 法定名称 | `legal_name` | 文本 | 是 |  |
| 统一社会信用代码 | `credit_no` | 文本 |  |  |
| 机构类型 | `organization_type_code` | 选项：[外部机构类型](#d-md_organization_type) | 是 |  |

通用字段：`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

- 说明：主键为 `party_id`（引用 `md_party.id`）。

<a id="t-hr_employee_bank_account"></a>

### 员工银行账户　`hr_employee_bank_account`

机密信息，单独授权，加密存储。

**一行代表**：一名员工的一个收款账户　·　**分类**：实体　·　**位置**：`t_edu.hr_employee_bank_account`　·　**软删除**：是　·　**来自现有表**：`user_profiles（银行字段）`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 人员 | `party_id` | 引用：[人员](#t-md_person) | 是 |  |
| 户名 | `account_name` | 文本 | 是 | 敏感：机密 |
| 账号（密文） | `account_no_encrypted` | 长文本 | 是 | 敏感：机密 |
| 账号（脱敏） | `account_no_masked` | 文本 |  | 敏感：机密 |
| 开户行 | `bank_name` | 文本 |  | 敏感：机密 |
| 是否主要账户 | `is_primary` | 是 / 否 | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

<a id="dom-calendar"></a>

## 6. 学年与教学资源

学年、学期、节次、教室、专业、课程，是教学业务的基础维度。

```mermaid
erDiagram
    edu_academic_year["学年"] {
        主键 id PK "主键"
        编号 academic_year_no "学年编号"
    }
    edu_term["学期"] {
        主键 id PK "主键"
        引用 academic_year_id FK "学年"
        日期 start_date "开始日期"
    }
    edu_time_slot["节次"] {
        主键 id PK "主键"
        选项 slot_type_code "节次类型"
    }
    edu_room["教室场地"] {
        主键 id PK "主键"
        编号 room_no "场地编号"
        选项 room_type_code "场地类型"
    }
    edu_major["专业"] {
        主键 id PK "主键"
        编号 major_no "专业编号"
        引用 department_id FK "所属系部"
    }
    edu_course["课程"] {
        主键 id PK "主键"
        编号 course_no "课程编号"
        引用 major_id FK "所属专业"
        选项 course_type_code "课程类型"
    }
    sys_department["部门（其他领域）"]
    edu_academic_year ||--o{ edu_term : "学年"
    sys_department |o--o{ edu_major : "所属系部"
    edu_major |o--o{ edu_course : "所属专业"
```

<a id="t-edu_academic_year"></a>

### 学年　`edu_academic_year`

**一行代表**：一个学年　·　**分类**：维度　·　**位置**：`t_edu.edu_academic_year`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 学年编号 | `academic_year_no` | 编号 | 是 | 如 2026-2027 |
| 开始日期 | `start_date` | 日期 | 是 |  |
| 结束日期 | `end_date` | 日期 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、学年编号）

<a id="t-edu_term"></a>

### 学期　`edu_term`

“本学期”统一指本组织 `is_current = true` 的学期。

**一行代表**：一个学期　·　**分类**：维度　·　**位置**：`t_edu.edu_term`　·　**默认时间字段**：`start_date`　·　**软删除**：是　·　**来自现有表**：`edu_terms`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 学年 | `academic_year_id` | 引用：[学年](#t-edu_academic_year) | 是 |  |
| 学期名称 | `term_name` | 文本 | 是 | 如 2026 秋季学期 |
| 学期序号 | `term_no` | 整数 | 是 | 1 或 2 |
| 开始日期 | `start_date` | 日期 | 是 |  |
| 结束日期 | `end_date` | 日期 | 是 |  |
| 教学周数 | `teaching_weeks` | 整数 |  |  |
| 是否当前学期 | `is_current` | 是 / 否 | 是 | 同一组织同时只有一个当前学期 |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、学年、学期序号）

<a id="t-edu_time_slot"></a>

### 节次　`edu_time_slot`

**一行代表**：一天中的一个节次　·　**分类**：维度　·　**位置**：`t_edu.edu_time_slot`　·　**软删除**：是　·　**来自现有表**：`edu_time_slots`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 节次名称 | `slot_name` | 文本 | 是 | 如 第一节 |
| 排序 | `sort_no` | 整数 | 是 |  |
| 开始时间 | `start_time` | 时刻 | 是 |  |
| 结束时间 | `end_time` | 时刻 | 是 |  |
| 节次类型 | `slot_type_code` | 选项：[节次类型](#d-edu_slot_type) | 是 |  |
| 是否可排课 | `is_schedulable` | 是 / 否 | 是 |  |
| 是否计入课时 | `is_teaching` | 是 / 否 | 是 |  |
| 是否在课表显示 | `is_shown_in_timetable` | 是 / 否 | 是 |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

<a id="t-edu_room"></a>

### 教室场地　`edu_room`

**一行代表**：一个教室或场地　·　**分类**：实体　·　**位置**：`t_edu.edu_room`　·　**软删除**：是　·　**来自现有表**：`edu_rooms`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 场地编号 | `room_no` | 编号 | 是 |  |
| 场地名称 | `room_name` | 文本 | 是 |  |
| 场地类型 | `room_type_code` | 选项：[场地类型](#d-edu_room_type) | 是 |  |
| 容纳人数 | `capacity` | 整数 |  |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、场地编号）

<a id="t-edu_major"></a>

### 专业　`edu_major`

**一行代表**：一个专业　·　**分类**：维度　·　**位置**：`t_edu.edu_major`　·　**软删除**：是　·　**来自现有表**：`edu_majors`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 专业编号 | `major_no` | 编号 | 是 |  |
| 专业名称 | `major_name` | 文本 | 是 |  |
| 所属系部 | `department_id` | 引用：[部门](#t-sys_department) |  |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、专业编号）

<a id="t-edu_course"></a>

### 课程　`edu_course`

**一行代表**：一门课程　·　**分类**：维度　·　**位置**：`t_edu.edu_course`　·　**软删除**：是　·　**来自现有表**：`edu_courses`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 课程编号 | `course_no` | 编号 | 是 |  |
| 课程名称 | `course_name` | 文本 | 是 |  |
| 所属专业 | `major_id` | 引用：[专业](#t-edu_major) |  | 公共课为空 |
| 课程类型 | `course_type_code` | 选项：[课程类型](#d-edu_course_type) | 是 |  |
| 是否需要机房或实训室 | `is_lab_required` | 是 / 否 | 是 |  |
| 默认连排节数 | `default_consecutive_periods` | 整数 |  |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、课程编号）

<a id="dom-student"></a>

## 7. 学生与学籍

学生在某所学校的在校身份、学籍与学籍异动。同一人在集团内不同学校各有一个在校身份。

```mermaid
erDiagram
    edu_student["学生（在校身份）"] {
        主键 id PK "主键"
        引用 party_id FK "人员"
        编号 student_no "学号"
        选项 status_code "在校状态"
    }
    edu_registration["学籍"] {
        主键 id PK "主键"
        引用 student_id FK "学生"
        引用 major_id FK "专业"
        选项 study_mode_code "学习形式"
        选项 status_code "学籍状态"
        日期 valid_from "生效日期"
    }
    edu_registration_change["学籍异动"] {
        主键 id PK "主键"
        引用 registration_id FK "学籍"
        选项 change_type_code "异动类型"
        日期 effective_date "生效日期"
        引用 from_class_id FK "原班级"
        引用 to_class_id FK "新班级"
        引用 from_major_id FK "原专业"
        引用 to_major_id FK "新专业"
        引用 wf_instance_id FK "审批实例"
        选项 status_code "审批状态"
    }
    edu_grad_exit["学生离校联办"] {
        主键 id PK "主键"
        引用 student_id FK "学生"
    }
    edu_grad_asset_check["离校资产核查"] {
        主键 id PK "主键"
        引用 exit_id FK "学生离校申请"
        引用 student_id FK "学生"
        引用 class_id FK "提交时所在班级"
        选项 status_code "核查状态"
        选项 result_code "核查结果"
        引用 wf_instance_id FK "班主任审批流程实例"
        引用 homeroom_approved_by FK "班主任审批人"
        引用 inspected_by FK "现场复查人"
        引用 completed_by FK "核查完成人"
    }
    edu_grad_asset_check_line["离校资产核查明细"] {
        主键 id PK "主键"
        引用 check_id FK "离校资产核查单"
        选项 source_code "项目来源"
        选项 category_code "项目类别"
        选项 result_code "明细核查结果"
        引用 inspected_by FK "本项核查人"
    }
    edu_grad_asset_check_action["离校资产核查操作流水"] {
        主键 id PK "主键"
        引用 check_id FK "离校资产核查单"
        选项 event_code "操作类型"
        引用 actor_user_id FK "动作人"
    }
    edu_class["班级（其他领域）"]
    edu_major["专业（其他领域）"]
    md_person["人员（其他领域）"]
    sys_user["租户内用户（其他领域）"]
    wf_instance["流程实例（其他领域）"]
    md_person ||--o{ edu_student : "人员"
    edu_student ||--o{ edu_registration : "学生"
    edu_major |o--o{ edu_registration : "专业"
    edu_registration ||--o{ edu_registration_change : "学籍"
    edu_class |o--o{ edu_registration_change : "原班级"
    edu_class |o--o{ edu_registration_change : "新班级"
    edu_major |o--o{ edu_registration_change : "原专业"
    edu_major |o--o{ edu_registration_change : "新专业"
    wf_instance |o--o{ edu_registration_change : "审批实例"
    edu_student ||--o{ edu_grad_exit : "学生"
    edu_grad_exit ||--o{ edu_grad_asset_check : "学生离校申请"
    edu_student ||--o{ edu_grad_asset_check : "学生"
    edu_class |o--o{ edu_grad_asset_check : "提交时所在班级"
    wf_instance |o--o{ edu_grad_asset_check : "班主任审批流程实例"
    sys_user |o--o{ edu_grad_asset_check : "班主任审批人"
    sys_user |o--o{ edu_grad_asset_check : "现场复查人"
    sys_user |o--o{ edu_grad_asset_check : "核查完成人"
    edu_grad_asset_check ||--o{ edu_grad_asset_check_line : "离校资产核查单"
    sys_user |o--o{ edu_grad_asset_check_line : "本项核查人"
    edu_grad_asset_check ||--o{ edu_grad_asset_check_action : "离校资产核查单"
    sys_user |o--o{ edu_grad_asset_check_action : "动作人"
```

<a id="t-edu_student"></a>

### 学生（在校身份）　`edu_student`

角色表：以 `id` 为主键，`party_id` 关联人员。班级、考勤、请假、成绩、收费都关联这里的 `id`（即 `student_id`）。

**一行代表**：一个人在一所学校的在校身份；同一人在不同学校各一行　·　**分类**：实体　·　**位置**：`t_edu.edu_student`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 人员 | `party_id` | 引用：[人员](#t-md_person) | 是 |  |
| 学号 | `student_no` | 编号 | 是 | 本校编号 |
| 入学日期 | `admission_date` | 日期 |  |  |
| 在校状态 | `status_code` | 选项：[学生在校状态](#d-edu_student_status) | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、学号）；（人员、所属组织）

<a id="t-edu_registration"></a>

### 学籍　`edu_registration`

学籍状态只能经学籍异动改变。

**一行代表**：一个在校身份从入学到离校的一条学籍　·　**分类**：实体　·　**位置**：`t_edu.edu_registration`　·　**默认时间字段**：`valid_from`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 学生 | `student_id` | 引用：[学生（在校身份）](#t-edu_student) | 是 |  |
| 全国学籍号 | `registration_no` | 编号 |  | 通常终身不变，可关联同一人在各校的记录 |
| 届（入学年份） | `cohort` | 整数 | 是 | 如 2024 |
| 专业 | `major_id` | 引用：[专业](#t-edu_major) |  |  |
| 学制（年） | `study_years` | 整数 |  |  |
| 学习形式 | `study_mode_code` | 选项：[学习形式](#d-edu_study_mode) |  |  |
| 学籍状态 | `status_code` | 选项：[学籍状态](#d-edu_registration_status) | 是 |  |
| 生效日期 | `valid_from` | 日期 | 是 |  |
| 失效日期 | `valid_to` | 日期 |  | 为空表示至今有效 |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

<a id="t-edu_registration_change"></a>

### 学籍异动　`edu_registration_change`

**一行代表**：一次学籍异动　·　**分类**：事实　·　**位置**：`t_edu.edu_registration_change`　·　**默认时间字段**：`effective_date`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 学籍 | `registration_id` | 引用：[学籍](#t-edu_registration) | 是 |  |
| 异动类型 | `change_type_code` | 选项：[学籍异动类型](#d-edu_registration_change_type) | 是 |  |
| 生效日期 | `effective_date` | 日期 | 是 |  |
| 原班级 | `from_class_id` | 引用：[班级](#t-edu_class) |  |  |
| 新班级 | `to_class_id` | 引用：[班级](#t-edu_class) |  |  |
| 原专业 | `from_major_id` | 引用：[专业](#t-edu_major) |  |  |
| 新专业 | `to_major_id` | 引用：[专业](#t-edu_major) |  |  |
| 原因 | `reason` | 长文本 |  | 敏感：个人 |
| 审批实例 | `wf_instance_id` | 引用：[流程实例](#t-wf_instance) |  |  |
| 审批状态 | `status_code` | 选项：[审批状态](#d-fee_approval_status) | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

<a id="t-edu_grad_exit"></a>

### 学生离校联办　`edu_grad_exit`

现有学生档案业务表；状态和类型字段仍使用历史字段名，由后续相关整改统一转换为字典编码字段。

**一行代表**：一个学生的一次离校联办申请　·　**分类**：事实　·　**位置**：`t_edu.edu_grad_exit`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 学生 | `student_id` | 引用：[学生（在校身份）](#t-edu_student) | 是 |  |
| 离校日期 | `date_of_leaving` | 日期 | 是 |  |
| 离校类型 | `leaving_type` | 文本 | 是 | 历史字段 |
| 离校去向 | `destination` | 文本 |  |  |
| 离校证明编号 | `leaving_certificate_number` | 文本 |  |  |
| 离校原因 | `reason_for_leaving` | 长文本 | 是 |  |
| 联办状态 | `status` | 文本 | 是 | 历史字段 |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

<a id="t-edu_grad_asset_check"></a>

### 离校资产核查　`edu_grad_asset_check`

班主任审批后，由宿管或后勤复查个人领用物品和宿舍共享资产。

**一行代表**：一个离校申请对应的一次后勤资产核查　·　**分类**：事实　·　**位置**：`t_edu.edu_grad_asset_check`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 学生离校申请 | `exit_id` | 引用：[学生离校联办](#t-edu_grad_exit) | 是 |  |
| 学生 | `student_id` | 引用：[学生（在校身份）](#t-edu_student) | 是 |  |
| 提交时所在班级 | `class_id` | 引用：[班级](#t-edu_class) |  |  |
| 班级名称快照 | `class_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 提交时有效住宿分配 | `dorm_assignment_id` | 标识 |  | 实际模型外键为 edu_dorm_assignment.id；该住宿表不在当前设计态字典范围 |
| 宿舍房间快照 | `dorm_room_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 是否需要宿舍复查 | `has_dormitory_assignment` | 是 / 否 | 是 |  |
| 核查状态 | `status_code` | 选项：[离校资产核查状态](#d-edu_grad_asset_check_status) | 是 |  |
| 核查结果 | `result_code` | 选项：[离校资产核查结果](#d-edu_grad_asset_check_result) |  |  |
| 班主任审批流程实例 | `wf_instance_id` | 引用：[流程实例](#t-wf_instance) |  |  |
| 班主任审批通过时间 | `homeroom_approved_at` | 日期时间 |  |  |
| 班主任审批人 | `homeroom_approved_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 现场复查时间 | `inspected_at` | 日期时间 |  |  |
| 现场复查人 | `inspected_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 现场复查说明 | `inspection_note` | 长文本 |  |  |
| 核查完成时间 | `completed_at` | 日期时间 |  |  |
| 核查完成人 | `completed_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 乐观锁版本号 | `version_no` | 整数 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（学生离校申请）

<a id="t-edu_grad_asset_check_line"></a>

### 离校资产核查明细　`edu_grad_asset_check_line`

库存借用来源使用受控多态 UUID，由库存公开服务核验是否完成归还。

**一行代表**：离校资产核查中的一个个人物品或宿舍共享资产项目　·　**分类**：事实　·　**位置**：`t_edu.edu_grad_asset_check_line`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 离校资产核查单 | `check_id` | 引用：[离校资产核查](#t-edu_grad_asset_check) | 是 |  |
| 项目来源 | `source_code` | 选项：[离校资产核查项目来源](#d-edu_grad_asset_check_source) | 是 |  |
| 来源业务记录 | `source_id` | 标识 |  | 库存借用时为 inv_stock_order_line.id |
| 项目类别 | `category_code` | 选项：[离校资产核查项目类别](#d-edu_grad_asset_check_item_category) | 是 |  |
| 物品编号快照 | `item_no_snapshot` | 编号 |  | 快照：保存当时的值，不随来源变化 |
| 物品名称快照 | `item_name_snapshot` | 文本 | 是 | 快照：保存当时的值，不随来源变化 |
| 规格快照 | `specification_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 应核查数量 | `quantity` | 数量 | 是 | 正数 |
| 单位名称快照 | `unit_name_snapshot` | 文本 | 是 | 快照：保存当时的值，不随来源变化 |
| 明细核查结果 | `result_code` | 选项：[离校资产核查明细结果](#d-edu_grad_asset_check_line_result) | 是 |  |
| 是否阻断退房或完成离校 | `is_blocking` | 是 / 否 | 是 |  |
| 损坏、缺失或归还说明 | `note` | 长文本 |  |  |
| 本项核查时间 | `inspected_at` | 日期时间 |  |  |
| 本项核查人 | `inspected_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 显示顺序 | `sort_no` | 整数 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

<a id="t-edu_grad_asset_check_action"></a>

### 离校资产核查操作流水　`edu_grad_asset_check_action`

只追加，用于还原创建、班主任审批、现场复查、整改和完成过程。

**一行代表**：离校资产核查的一次业务动作　·　**分类**：日志　·　**位置**：`t_edu.edu_grad_asset_check_action`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 离校资产核查单 | `check_id` | 引用：[离校资产核查](#t-edu_grad_asset_check) | 是 |  |
| 操作类型 | `event_code` | 选项：[离校资产核查操作类型](#d-edu_grad_asset_check_event) | 是 |  |
| 动作人 | `actor_user_id` | 引用：[租户内用户](#t-sys_user) |  |  |
| 动作人姓名快照 | `actor_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化；敏感：个人 |
| 操作说明 | `note` | 长文本 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`flex_form`

<a id="dom-class"></a>

## 8. 班级

班级、班级专业、班级成员（带有效期）、班主任任职（带有效期）。

```mermaid
erDiagram
    edu_class["班级"] {
        主键 id PK "主键"
        编号 class_no "班级编号"
        选项 class_type_code "班级类型"
        引用 default_room_id FK "固定教室"
    }
    edu_class_major["班级专业"] {
        主键 id PK "主键"
        引用 class_id FK "班级"
        引用 major_id FK "专业"
        选项 study_mode_code "学习形式"
    }
    edu_class_member["班级成员"] {
        主键 id PK "主键"
        引用 class_id FK "班级"
        引用 student_id FK "学生"
        选项 member_role_code "成员角色"
        日期 valid_from "入班日期"
    }
    edu_class_head_teacher["班主任任职"] {
        主键 id PK "主键"
        引用 class_id FK "班级"
        引用 teacher_id FK "教师"
        日期 valid_from "开始日期"
    }
    edu_major["专业（其他领域）"]
    edu_room["教室场地（其他领域）"]
    edu_student["学生（在校身份）（其他领域）"]
    edu_teacher["教师（其他领域）"]
    edu_room |o--o{ edu_class : "固定教室"
    edu_class ||--o{ edu_class_major : "班级"
    edu_major ||--o{ edu_class_major : "专业"
    edu_class ||--o{ edu_class_member : "班级"
    edu_student ||--o{ edu_class_member : "学生"
    edu_class ||--o{ edu_class_head_teacher : "班级"
    edu_teacher ||--o{ edu_class_head_teacher : "教师"
```

<a id="t-edu_class"></a>

### 班级　`edu_class`

当前班主任见班主任任职；班级人数是指标（统计日有效成员数），不存储。

**一行代表**：一个班级　·　**分类**：实体　·　**位置**：`t_edu.edu_class`　·　**软删除**：是　·　**来自现有表**：`edu_classes`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 班级编号 | `class_no` | 编号 | 是 |  |
| 班级名称 | `class_name` | 文本 | 是 |  |
| 届 | `cohort` | 整数 | 是 | 入学年份 |
| 当前年级 | `grade_level` | 整数 |  | 由届与当前学年推算 |
| 班级类型 | `class_type_code` | 选项：[班级类型](#d-edu_class_type) | 是 |  |
| 固定教室 | `default_room_id` | 引用：[教室场地](#t-edu_room) |  |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、班级编号）

<a id="t-edu_class_major"></a>

### 班级专业　`edu_class_major`

**一行代表**：班级与专业的一种对应　·　**分类**：桥接　·　**位置**：`t_edu.edu_class_major`　·　**来自现有表**：`edu_class_majors`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 班级 | `class_id` | 引用：[班级](#t-edu_class) | 是 |  |
| 专业 | `major_id` | 引用：[专业](#t-edu_major) | 是 |  |
| 是否主专业 | `is_primary` | 是 / 否 | 是 |  |
| 学习形式 | `study_mode_code` | 选项：[学习形式](#d-edu_study_mode) |  |  |
| 专业方向组名称 | `group_name` | 文本 |  |  |
| 组人数 | `group_size` | 整数 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（班级、专业）

<a id="t-edu_class_member"></a>

### 班级成员　`edu_class_member`

有效期建模：转班时关闭旧记录、插入新记录。“某日在班”= 有效期包含该日。

**一行代表**：学生在某个班级的一段在班期间　·　**分类**：桥接　·　**位置**：`t_edu.edu_class_member`　·　**默认时间字段**：`valid_from`　·　**来自现有表**：`edu_class_students`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 班级 | `class_id` | 引用：[班级](#t-edu_class) | 是 |  |
| 学生 | `student_id` | 引用：[学生（在校身份）](#t-edu_student) | 是 |  |
| 成员角色 | `member_role_code` | 选项：[班级成员角色](#d-edu_class_member_role) | 是 |  |
| 入班日期 | `valid_from` | 日期 | 是 |  |
| 离班日期 | `valid_to` | 日期 |  | 为空表示仍在班 |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

- 规则：同一学生同一时间只属于一个行政班（需判断班级类型，由触发器或应用校验）

<a id="t-edu_class_head_teacher"></a>

### 班主任任职　`edu_class_head_teacher`

**一行代表**：一位教师担任某班班主任的一段期间　·　**分类**：桥接　·　**位置**：`t_edu.edu_class_head_teacher`　·　**默认时间字段**：`valid_from`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 班级 | `class_id` | 引用：[班级](#t-edu_class) | 是 |  |
| 教师 | `teacher_id` | 引用：[教师](#t-edu_teacher) | 是 |  |
| 开始日期 | `valid_from` | 日期 | 是 |  |
| 结束日期 | `valid_to` | 日期 |  | 为空表示仍在任 |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

- 规则：一个班级同一时间只有一位班主任（排除约束）

<a id="dom-teacher"></a>

## 9. 教师

教师身份、可教课程、排课配置、不可排时间。

```mermaid
erDiagram
    edu_teacher["教师"] {
        主键 id PK "主键"
        引用 party_id FK "人员"
        编号 teacher_no "教师工号"
        引用 department_id FK "所属部门"
        选项 teacher_type_code "教师类型"
        选项 title_code "职称"
        选项 education_level_code "学历"
        选项 employment_status_code "任职状态"
    }
    edu_teacher_course["教师课程能力"] {
        主键 id PK "主键"
        引用 teacher_id FK "教师"
        引用 course_id FK "课程"
        选项 capability_code "能力"
    }
    edu_teacher_schedule_profile["教师排课配置"] {
        主键 id PK "主键"
        引用 teacher_id FK "教师"
    }
    edu_teacher_unavailable["教师不可排时间"] {
        主键 id PK "主键"
        引用 term_id FK "学期"
        引用 teacher_id FK "教师"
        引用 time_slot_id FK "节次"
    }
    edu_course["课程（其他领域）"]
    edu_term["学期（其他领域）"]
    edu_time_slot["节次（其他领域）"]
    md_person["人员（其他领域）"]
    sys_department["部门（其他领域）"]
    md_person ||--o{ edu_teacher : "人员"
    sys_department |o--o{ edu_teacher : "所属部门"
    edu_teacher ||--o{ edu_teacher_course : "教师"
    edu_course ||--o{ edu_teacher_course : "课程"
    edu_teacher ||--o{ edu_teacher_schedule_profile : "教师"
    edu_term ||--o{ edu_teacher_unavailable : "学期"
    edu_teacher ||--o{ edu_teacher_unavailable : "教师"
    edu_time_slot ||--o{ edu_teacher_unavailable : "节次"
```

<a id="t-edu_teacher"></a>

### 教师　`edu_teacher`

角色表：姓名、出生日期在人员表。集团统一工号、在多个校区任课时只有一行。

**一行代表**：一个人在本租户的教师身份　·　**分类**：实体　·　**位置**：`t_edu.edu_teacher`　·　**软删除**：是　·　**来自现有表**：`edu_teachers`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 人员 | `party_id` | 引用：[人员](#t-md_person) | 是 |  |
| 教师工号 | `teacher_no` | 编号 | 是 |  |
| 所属部门 | `department_id` | 引用：[部门](#t-sys_department) |  |  |
| 教师类型 | `teacher_type_code` | 选项：[教师类型](#d-edu_teacher_type) | 是 |  |
| 职称 | `title_code` | 选项：[教师职称](#d-edu_teacher_title) |  |  |
| 学历 | `education_level_code` | 选项：[学历](#d-edu_education_level) |  |  |
| 入职日期 | `hire_date` | 日期 |  |  |
| 任职状态 | `employment_status_code` | 选项：[任职状态](#d-edu_employment_status) | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（教师工号）

<a id="t-edu_teacher_course"></a>

### 教师课程能力　`edu_teacher_course`

**一行代表**：教师可教的一门课程　·　**分类**：桥接　·　**位置**：`t_edu.edu_teacher_course`　·　**来自现有表**：`edu_teacher_courses`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 教师 | `teacher_id` | 引用：[教师](#t-edu_teacher) | 是 |  |
| 课程 | `course_id` | 引用：[课程](#t-edu_course) | 是 |  |
| 能力 | `capability_code` | 选项：[课程能力](#d-edu_teacher_capability) | 是 |  |
| 是否优先安排 | `is_preferred` | 是 / 否 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（教师、课程）

<a id="t-edu_teacher_schedule_profile"></a>

### 教师排课配置　`edu_teacher_schedule_profile`

**一行代表**：一位教师的排课配置　·　**分类**：实体　·　**位置**：`t_edu.edu_teacher_schedule_profile`　·　**来自现有表**：`edu_teacher_schedule_profiles`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 教师 | `teacher_id` | 引用：[教师](#t-edu_teacher) | 是 |  |
| 可线下授课 | `can_teach_offline` | 是 / 否 | 是 |  |
| 可线上授课 | `can_teach_online` | 是 / 否 | 是 |  |
| 最多线上班级数 | `max_online_classes` | 整数 |  |  |
| 每周最多课时 | `max_weekly_periods` | 整数 |  |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（教师）

<a id="t-edu_teacher_unavailable"></a>

### 教师不可排时间　`edu_teacher_unavailable`

**一行代表**：教师在某学期某周几某节次不可排课　·　**分类**：实体　·　**位置**：`t_edu.edu_teacher_unavailable`　·　**来自现有表**：`edu_teacher_unavailable`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 学期 | `term_id` | 引用：[学期](#t-edu_term) | 是 |  |
| 教师 | `teacher_id` | 引用：[教师](#t-edu_teacher) | 是 |  |
| 星期几 | `weekday` | 整数 | 是 | 1–7 |
| 节次 | `time_slot_id` | 引用：[节次](#t-edu_time_slot) | 是 |  |
| 原因 | `reason` | 长文本 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（学期、教师、星期几、节次）

<a id="dom-schedule"></a>

## 10. 开课与课表

每学期每班开哪些课、谁来教、课表方案与条目、调代课。

```mermaid
erDiagram
    edu_course_offering["开课计划"] {
        主键 id PK "主键"
        编号 offering_no "开课编号"
        引用 term_id FK "学期"
        引用 class_id FK "班级"
        引用 course_id FK "课程"
        引用 class_major_id FK "专业方向组"
        选项 target_scope_code "授课对象范围"
        选项 delivery_mode_code "授课方式"
        引用 fixed_room_id FK "固定场地"
        选项 status_code "状态"
    }
    edu_offering_teacher["任课"] {
        主键 id PK "主键"
        引用 offering_id FK "开课计划"
        引用 teacher_id FK "教师"
        选项 teacher_role_code "任课角色"
        日期 valid_from "开始日期"
    }
    edu_scheduling_rule["排课规则"] {
        主键 id PK "主键"
        引用 term_id FK "学期"
        选项 rule_type_code "约束类型"
    }
    edu_schedule_plan["课表方案"] {
        主键 id PK "主键"
        引用 term_id FK "学期"
        编号 plan_no "方案编号"
        选项 status_code "状态"
        引用 published_by FK "发布人"
    }
    edu_schedule_entry["课表条目"] {
        主键 id PK "主键"
        引用 plan_id FK "课表方案"
        引用 offering_id FK "开课计划"
        引用 start_slot_id FK "开始节次"
        引用 room_id FK "上课地点"
        选项 week_pattern_code "周次规则"
        选项 source_code "来源"
    }
    edu_schedule_change["调代课"] {
        主键 id PK "主键"
        编号 change_no "申请编号"
        选项 change_type_code "类型"
        引用 original_entry_id FK "原课次"
        日期 original_date "原上课日期"
        引用 target_entry_id FK "调换后的课次"
        引用 applicant_teacher_id FK "申请教师"
        引用 counterpart_teacher_id FK "对方或代课教师"
        选项 status_code "状态"
        引用 wf_instance_id FK "审批实例"
    }
    edu_class["班级（其他领域）"]
    edu_class_major["班级专业（其他领域）"]
    edu_course["课程（其他领域）"]
    edu_room["教室场地（其他领域）"]
    edu_teacher["教师（其他领域）"]
    edu_term["学期（其他领域）"]
    edu_time_slot["节次（其他领域）"]
    sys_user["租户内用户（其他领域）"]
    wf_instance["流程实例（其他领域）"]
    edu_term ||--o{ edu_course_offering : "学期"
    edu_class ||--o{ edu_course_offering : "班级"
    edu_course ||--o{ edu_course_offering : "课程"
    edu_class_major |o--o{ edu_course_offering : "专业方向组"
    edu_room |o--o{ edu_course_offering : "固定场地"
    edu_course_offering ||--o{ edu_offering_teacher : "开课计划"
    edu_teacher ||--o{ edu_offering_teacher : "教师"
    edu_term ||--o{ edu_scheduling_rule : "学期"
    edu_term ||--o{ edu_schedule_plan : "学期"
    sys_user |o--o{ edu_schedule_plan : "发布人"
    edu_schedule_plan ||--o{ edu_schedule_entry : "课表方案"
    edu_course_offering ||--o{ edu_schedule_entry : "开课计划"
    edu_time_slot ||--o{ edu_schedule_entry : "开始节次"
    edu_room |o--o{ edu_schedule_entry : "上课地点"
    edu_schedule_entry ||--o{ edu_schedule_change : "原课次"
    edu_schedule_entry |o--o{ edu_schedule_change : "调换后的课次"
    edu_teacher ||--o{ edu_schedule_change : "申请教师"
    edu_teacher |o--o{ edu_schedule_change : "对方或代课教师"
    wf_instance |o--o{ edu_schedule_change : "审批实例"
```

<a id="t-edu_course_offering"></a>

### 开课计划　`edu_course_offering`

任课、课表、成绩、课件都挂在开课计划上。

**一行代表**：某学期某班级的一门课程　·　**分类**：事实　·　**位置**：`t_edu.edu_course_offering`　·　**来自现有表**：`edu_course_offerings`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 开课编号 | `offering_no` | 编号 | 是 |  |
| 学期 | `term_id` | 引用：[学期](#t-edu_term) | 是 |  |
| 班级 | `class_id` | 引用：[班级](#t-edu_class) | 是 |  |
| 课程 | `course_id` | 引用：[课程](#t-edu_course) | 是 |  |
| 专业方向组 | `class_major_id` | 引用：[班级专业](#t-edu_class_major) |  | 按方向组授课时 |
| 授课对象范围 | `target_scope_code` | 选项：[授课对象范围](#d-edu_offering_target_scope) | 是 |  |
| 周课时 | `weekly_periods` | 整数 |  |  |
| 学期总课时 | `total_periods` | 整数 |  |  |
| 授课方式 | `delivery_mode_code` | 选项：[授课方式](#d-edu_delivery_mode) | 是 |  |
| 联班组编号 | `joint_group_no` | 编号 |  | 线上联班 |
| 是否需要机房 | `is_lab_required` | 是 / 否 |  | 覆盖课程默认值 |
| 连排节数 | `consecutive_periods` | 整数 |  |  |
| 固定场地 | `fixed_room_id` | 引用：[教室场地](#t-edu_room) |  |  |
| 排课优先级 | `priority` | 整数 |  |  |
| 状态 | `status_code` | 选项：[开课计划状态](#d-edu_offering_status) | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（所属组织、开课编号）

<a id="t-edu_offering_teacher"></a>

### 任课　`edu_offering_teacher`

**一行代表**：一位教师在一个开课计划中的角色　·　**分类**：桥接　·　**位置**：`t_edu.edu_offering_teacher`　·　**默认时间字段**：`valid_from`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 开课计划 | `offering_id` | 引用：[开课计划](#t-edu_course_offering) | 是 |  |
| 教师 | `teacher_id` | 引用：[教师](#t-edu_teacher) | 是 |  |
| 任课角色 | `teacher_role_code` | 选项：[任课角色](#d-edu_teacher_role) | 是 |  |
| 开始日期 | `valid_from` | 日期 | 是 |  |
| 结束日期 | `valid_to` | 日期 |  | 学期中换老师时关闭 |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

<a id="t-edu_scheduling_rule"></a>

### 排课规则　`edu_scheduling_rule`

**一行代表**：一个学期的一条排课约束　·　**分类**：实体　·　**位置**：`t_edu.edu_scheduling_rule`　·　**软删除**：是　·　**来自现有表**：`edu_scheduling_rules`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 学期 | `term_id` | 引用：[学期](#t-edu_term) | 是 |  |
| 规则编号 | `rule_no` | 编号 | 是 | 学期内唯一 |
| 规则名称 | `rule_name` | 文本 | 是 |  |
| 约束类型 | `rule_type_code` | 选项：[排课规则类型](#d-edu_scheduling_rule_type) | 是 |  |
| 权重 | `weight` | 整数 |  | 软约束使用 |
| 说明 | `description` | 长文本 |  |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（学期、规则编号）

<a id="t-edu_schedule_plan"></a>

### 课表方案　`edu_schedule_plan`

**一行代表**：一个学期的一版课表　·　**分类**：实体　·　**位置**：`t_edu.edu_schedule_plan`　·　**软删除**：是　·　**来自现有表**：`edu_schedule_plans`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 学期 | `term_id` | 引用：[学期](#t-edu_term) | 是 |  |
| 方案编号 | `plan_no` | 编号 | 是 |  |
| 方案名称 | `plan_name` | 文本 | 是 |  |
| 版本号 | `version_no` | 整数 | 是 |  |
| 状态 | `status_code` | 选项：[课表方案状态](#d-edu_schedule_plan_status) | 是 |  |
| 是否当前方案 | `is_current` | 是 / 否 | 是 |  |
| 说明 | `description` | 长文本 |  |  |
| 发布时间 | `published_at` | 日期时间 |  |  |
| 发布人 | `published_by` | 引用：[租户内用户](#t-sys_user) |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、方案编号）

<a id="t-edu_schedule_entry"></a>

### 课表条目　`edu_schedule_entry`

任课教师由开课计划的任课关系获得；某日实际课表 = 当前方案的条目 + 当日生效的调代课。

**一行代表**：每周固定的一次课　·　**分类**：事实　·　**位置**：`t_edu.edu_schedule_entry`　·　**来自现有表**：`edu_schedule_entries`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 课表方案 | `plan_id` | 引用：[课表方案](#t-edu_schedule_plan) | 是 |  |
| 开课计划 | `offering_id` | 引用：[开课计划](#t-edu_course_offering) | 是 |  |
| 星期几 | `weekday` | 整数 | 是 | 1–7 |
| 开始节次 | `start_slot_id` | 引用：[节次](#t-edu_time_slot) | 是 |  |
| 连排节数 | `consecutive_periods` | 整数 | 是 |  |
| 上课地点 | `room_id` | 引用：[教室场地](#t-edu_room) |  |  |
| 周次规则 | `week_pattern_code` | 选项：[周次规则](#d-edu_week_pattern) | 是 |  |
| 来源 | `source_code` | 选项：[课表条目来源](#d-edu_schedule_entry_source) | 是 |  |
| 备注 | `remark` | 长文本 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

<a id="t-edu_schedule_change"></a>

### 调代课　`edu_schedule_change`

**一行代表**：一次调课、代课或改自习　·　**分类**：事实　·　**位置**：`t_edu.edu_schedule_change`　·　**默认时间字段**：`original_date`　·　**来自现有表**：`edu_schedule_change_requests`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 申请编号 | `change_no` | 编号 | 是 |  |
| 类型 | `change_type_code` | 选项：[调代课类型](#d-edu_schedule_change_type) | 是 |  |
| 原课次 | `original_entry_id` | 引用：[课表条目](#t-edu_schedule_entry) | 是 |  |
| 原上课日期 | `original_date` | 日期 | 是 |  |
| 调换后的课次 | `target_entry_id` | 引用：[课表条目](#t-edu_schedule_entry) |  |  |
| 调换后的日期 | `target_date` | 日期 |  |  |
| 申请教师 | `applicant_teacher_id` | 引用：[教师](#t-edu_teacher) | 是 |  |
| 对方或代课教师 | `counterpart_teacher_id` | 引用：[教师](#t-edu_teacher) |  |  |
| 原因 | `reason` | 长文本 |  |  |
| 状态 | `status_code` | 选项：[调代课状态](#d-edu_schedule_change_status) | 是 |  |
| 提交时间 | `submitted_at` | 日期时间 |  |  |
| 对方确认时间 | `counterpart_confirmed_at` | 日期时间 |  |  |
| 审批实例 | `wf_instance_id` | 引用：[流程实例](#t-wf_instance) |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（所属组织、申请编号）

<a id="dom-attendance"></a>

## 11. 考勤与请假

点名场次、考勤结果、学生请假。

```mermaid
erDiagram
    edu_attendance_session["考勤场次"] {
        主键 id PK "主键"
        选项 session_type_code "点名类型"
        日期 session_date "日期"
        引用 schedule_entry_id FK "课表条目"
        引用 class_id FK "班级"
        引用 time_slot_id FK "节次"
        引用 taken_by FK "点名人"
    }
    edu_attendance_record["考勤记录"] {
        主键 id PK "主键"
        引用 session_id FK "考勤场次"
        引用 student_id FK "学生"
        选项 attendance_status_code "考勤结果"
        引用 leave_request_id FK "关联请假单"
    }
    edu_leave_request["学生请假"] {
        主键 id PK "主键"
        编号 request_no "请假单号"
        引用 student_id FK "学生"
        引用 class_id FK "请假时班级"
        选项 leave_type_code "请假类型"
        时间 from_at "开始时间"
        选项 applicant_type_code "申请人类型"
        引用 applicant_user_id FK "申请人"
        选项 status_code "状态"
        引用 wf_instance_id FK "审批实例"
    }
    edu_class["班级（其他领域）"]
    edu_schedule_entry["课表条目（其他领域）"]
    edu_student["学生（在校身份）（其他领域）"]
    edu_time_slot["节次（其他领域）"]
    sys_user["租户内用户（其他领域）"]
    wf_instance["流程实例（其他领域）"]
    edu_schedule_entry |o--o{ edu_attendance_session : "课表条目"
    edu_class ||--o{ edu_attendance_session : "班级"
    edu_time_slot |o--o{ edu_attendance_session : "节次"
    sys_user ||--o{ edu_attendance_session : "点名人"
    edu_attendance_session ||--o{ edu_attendance_record : "考勤场次"
    edu_student ||--o{ edu_attendance_record : "学生"
    edu_leave_request |o--o{ edu_attendance_record : "关联请假单"
    edu_student ||--o{ edu_leave_request : "学生"
    edu_class ||--o{ edu_leave_request : "请假时班级"
    sys_user ||--o{ edu_leave_request : "申请人"
    wf_instance |o--o{ edu_leave_request : "审批实例"
```

<a id="t-edu_attendance_session"></a>

### 考勤场次　`edu_attendance_session`

**一行代表**：一次点名（一节课或一次活动）　·　**分类**：事实　·　**位置**：`t_edu.edu_attendance_session`　·　**默认时间字段**：`session_date`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 点名类型 | `session_type_code` | 选项：[点名类型](#d-edu_attendance_session_type) | 是 |  |
| 日期 | `session_date` | 日期 | 是 |  |
| 课表条目 | `schedule_entry_id` | 引用：[课表条目](#t-edu_schedule_entry) |  | 课堂点名时 |
| 班级 | `class_id` | 引用：[班级](#t-edu_class) | 是 |  |
| 节次 | `time_slot_id` | 引用：[节次](#t-edu_time_slot) |  |  |
| 点名人 | `taken_by` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 点名时间 | `taken_at` | 日期时间 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

<a id="t-edu_attendance_record"></a>

### 考勤记录　`edu_attendance_record`

已批准的请假覆盖的考勤自动记为请假并关联请假单。

**一行代表**：一名学生在一次点名中的结果　·　**分类**：事实　·　**位置**：`t_edu.edu_attendance_record`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 考勤场次 | `session_id` | 引用：[考勤场次](#t-edu_attendance_session) | 是 |  |
| 学生 | `student_id` | 引用：[学生（在校身份）](#t-edu_student) | 是 |  |
| 考勤结果 | `attendance_status_code` | 选项：[考勤结果](#d-edu_attendance_status) | 是 |  |
| 关联请假单 | `leave_request_id` | 引用：[学生请假](#t-edu_leave_request) |  |  |
| 备注 | `remark` | 长文本 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（考勤场次、学生）

<a id="t-edu_leave_request"></a>

### 学生请假　`edu_leave_request`

请假时的班级同时保存外键与名称快照。按班统计有两种口径（规则 R-LEAVE-03）：按请假当时的班级（`class_id`），或按学生当前班级（经班级成员）。

**一行代表**：一条请假申请　·　**分类**：事实　·　**位置**：`t_edu.edu_leave_request`　·　**默认时间字段**：`from_at`　·　**来自现有表**：`student_leaves`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 请假单号 | `request_no` | 编号 | 是 |  |
| 学生 | `student_id` | 引用：[学生（在校身份）](#t-edu_student) | 是 |  |
| 请假时班级 | `class_id` | 引用：[班级](#t-edu_class) | 是 | 提交时的班级 |
| 请假时班级名称 | `class_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 请假类型 | `leave_type_code` | 选项：[请假类型](#d-edu_leave_type) | 是 |  |
| 开始时间 | `from_at` | 日期时间 | 是 |  |
| 结束时间 | `to_at` | 日期时间 | 是 | 晚于开始时间 |
| 请假天数（天） | `leave_days` | 数量 | 是 | 按工作日计算 |
| 请假事由 | `reason` | 长文本 |  | 敏感：个人 |
| 申请人类型 | `applicant_type_code` | 选项：[请假申请人类型](#d-edu_leave_applicant_type) | 是 |  |
| 申请人 | `applicant_user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 状态 | `status_code` | 选项：[请假状态](#d-edu_leave_status) | 是 |  |
| 销假时间 | `returned_at` | 日期时间 |  |  |
| 审批实例 | `wf_instance_id` | 引用：[流程实例](#t-wf_instance) |  |  |
| 附件 | `attachment_file_id` | 标识 |  | 引用文件中心（如病历照片） |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（请假单号）

- 规则：R-LEAVE-01 结束时间晚于开始时间
- 规则：R-LEAVE-03 按班统计的两种口径

<a id="dom-score"></a>

## 12. 考试与成绩

考试、成绩登记单、成绩、成绩等级规则、成绩修改历史。

```mermaid
erDiagram
    edu_exam["考试"] {
        主键 id PK "主键"
        引用 term_id FK "学期"
        选项 exam_type_code "考试类型"
        日期 start_date "开始日期"
        选项 scope_code "考试范围"
    }
    edu_score_sheet["成绩登记单"] {
        主键 id PK "主键"
        编号 sheet_no "成绩单号"
        引用 offering_id FK "开课计划"
        引用 exam_id FK "考试"
        引用 teacher_id FK "登记教师"
        选项 source_code "来源"
        选项 status_code "状态"
    }
    edu_score["成绩"] {
        主键 id PK "主键"
        引用 sheet_id FK "成绩单"
        引用 student_id FK "学生"
        选项 score_level_code "等级"
    }
    edu_score_level_rule["成绩等级规则"] {
        主键 id PK "主键"
        选项 level_code "等级"
    }
    edu_score_history["成绩修改历史"] {
        主键 id PK "主键"
        引用 score_id FK "成绩"
        引用 actor_user_id FK "修改人"
    }
    edu_course_offering["开课计划（其他领域）"]
    edu_student["学生（在校身份）（其他领域）"]
    edu_teacher["教师（其他领域）"]
    edu_term["学期（其他领域）"]
    sys_user["租户内用户（其他领域）"]
    edu_term ||--o{ edu_exam : "学期"
    edu_course_offering ||--o{ edu_score_sheet : "开课计划"
    edu_exam ||--o{ edu_score_sheet : "考试"
    edu_teacher |o--o{ edu_score_sheet : "登记教师"
    edu_score_sheet ||--o{ edu_score : "成绩单"
    edu_student ||--o{ edu_score : "学生"
    edu_score ||--o{ edu_score_history : "成绩"
    sys_user ||--o{ edu_score_history : "修改人"
```

<a id="t-edu_exam"></a>

### 考试　`edu_exam`

**一行代表**：一次考试安排　·　**分类**：实体　·　**位置**：`t_edu.edu_exam`　·　**默认时间字段**：`start_date`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 学期 | `term_id` | 引用：[学期](#t-edu_term) | 是 |  |
| 考试类型 | `exam_type_code` | 选项：[考试类型](#d-edu_exam_type) | 是 |  |
| 考试名称 | `exam_name` | 文本 | 是 |  |
| 开始日期 | `start_date` | 日期 |  |  |
| 结束日期 | `end_date` | 日期 |  |  |
| 考试范围 | `scope_code` | 选项：[考试范围](#d-edu_exam_scope) | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

<a id="t-edu_score_sheet"></a>

### 成绩登记单　`edu_score_sheet`

学期、班级、课程、教师通过开课计划获得，不在此冗余。

**一行代表**：一个开课计划在一次考试中的成绩单　·　**分类**：事实　·　**位置**：`t_edu.edu_score_sheet`　·　**来自现有表**：`edu_grade_sheets`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 成绩单号 | `sheet_no` | 编号 | 是 |  |
| 开课计划 | `offering_id` | 引用：[开课计划](#t-edu_course_offering) | 是 |  |
| 考试 | `exam_id` | 引用：[考试](#t-edu_exam) | 是 |  |
| 登记教师 | `teacher_id` | 引用：[教师](#t-edu_teacher) |  |  |
| 满分 | `full_score` | 数值（2 位小数） | 是 |  |
| 来源 | `source_code` | 选项：[成绩来源](#d-edu_score_sheet_source) | 是 |  |
| 状态 | `status_code` | 选项：[成绩单状态](#d-edu_score_sheet_status) | 是 |  |
| 提交时间 | `submitted_at` | 日期时间 |  |  |
| 发布时间 | `published_at` | 日期时间 |  |  |
| 导入批次 | `import_batch_id` | 标识 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（所属组织、成绩单号）；（开课计划、考试）

<a id="t-edu_score"></a>

### 成绩　`edu_score`

学生按成绩单所属开课计划的班级归属（规则 R-SCORE-06）。

**一行代表**：一名学生在一张成绩单上的成绩　·　**分类**：事实　·　**位置**：`t_edu.edu_score`　·　**来自现有表**：`edu_grade_records`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 成绩单 | `sheet_id` | 引用：[成绩登记单](#t-edu_score_sheet) | 是 |  |
| 学生 | `student_id` | 引用：[学生（在校身份）](#t-edu_student) | 是 |  |
| 分数 | `score_value` | 数值（2 位小数） |  | 缺考时为空 |
| 等级 | `score_level_code` | 选项：[成绩等级](#d-edu_score_level) |  | 发布时按有效的等级规则计算 |
| 是否缺考 | `is_absent` | 是 / 否 | 是 |  |
| 是否补考 | `is_makeup` | 是 / 否 | 是 |  |
| 备注 | `remark` | 长文本 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（成绩单、学生）

- 规则：R-SCORE-01 0 ≤ 分数 ≤ 满分
- 规则：R-SCORE-05 平均分默认排除缺考

<a id="t-edu_score_level_rule"></a>

### 成绩等级规则　`edu_score_level_rule`

**一行代表**：一个分数段与等级的对应　·　**分类**：维度　·　**位置**：`t_edu.edu_score_level_rule`　·　**软删除**：是　·　**来自现有表**：`edu_grade_rules`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 等级 | `level_code` | 选项：[成绩等级](#d-edu_score_level) | 是 |  |
| 等级显示名 | `level_label` | 文本 |  |  |
| 最低分 | `min_score` | 数值（2 位小数） | 是 |  |
| 最高分 | `max_score` | 数值（2 位小数） | 是 |  |
| 生效日期 | `valid_from` | 日期 | 是 |  |
| 失效日期 | `valid_to` | 日期 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

<a id="t-edu_score_history"></a>

### 成绩修改历史　`edu_score_history`

成绩发布后的每次修改都留痕。

**一行代表**：一次成绩修改　·　**分类**：日志　·　**位置**：`t_edu.edu_score_history`　·　**来自现有表**：`edu_grade_audits（成绩值部分）`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 成绩 | `score_id` | 引用：[成绩](#t-edu_score) | 是 |  |
| 修改前分数 | `old_score_value` | 数值（2 位小数） |  |  |
| 修改后分数 | `new_score_value` | 数值（2 位小数） |  |  |
| 修改原因 | `reason` | 长文本 | 是 |  |
| 修改人 | `actor_user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`

<a id="dom-guardian"></a>

## 13. 监护与家校

监护人、监护关系（关联人员，升学后不变）、家校绑定申请。

```mermaid
erDiagram
    edu_guardian["监护人"] {
        主键 id PK "主键"
        引用 party_id FK "人员"
    }
    edu_student_guardian["监护关系"] {
        主键 id PK "主键"
        引用 student_party_id FK "被监护学生（人员）"
        引用 guardian_id FK "监护人"
        选项 relation_code "关系"
        日期 valid_from "开始日期"
    }
    edu_guardian_binding["家校绑定申请"] {
        主键 id PK "主键"
        编号 binding_no "申请编号"
        引用 student_id FK "申请绑定的学生"
        引用 applicant_user_id FK "申请人"
        选项 claimed_relation_code "自述关系"
        选项 status_code "状态"
        引用 reviewed_by FK "审核人"
        引用 unbound_by FK "解绑人"
    }
    edu_student["学生（在校身份）（其他领域）"]
    md_person["人员（其他领域）"]
    sys_user["租户内用户（其他领域）"]
    md_person ||--o{ edu_guardian : "人员"
    md_person ||--o{ edu_student_guardian : "被监护学生（人员）"
    edu_guardian ||--o{ edu_student_guardian : "监护人"
    edu_student ||--o{ edu_guardian_binding : "申请绑定的学生"
    sys_user ||--o{ edu_guardian_binding : "申请人"
    sys_user |o--o{ edu_guardian_binding : "审核人"
    sys_user |o--o{ edu_guardian_binding : "解绑人"
```

<a id="t-edu_guardian"></a>

### 监护人　`edu_guardian`

**一行代表**：一个人的监护人身份　·　**分类**：实体　·　**位置**：`t_edu.edu_guardian`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 人员 | `party_id` | 引用：[人员](#t-md_person) | 是 |  |
| 职业 | `occupation` | 文本 |  | 敏感：个人 |
| 工作单位 | `work_unit` | 文本 |  | 敏感：个人 |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（人员）

<a id="t-edu_student_guardian"></a>

### 监护关系　`edu_student_guardian`

关联学生的人员而不是在校身份：升学、转学后关系不变。

**一行代表**：一名监护人与一名学生（人员）的一段监护关系　·　**分类**：桥接　·　**位置**：`t_edu.edu_student_guardian`　·　**默认时间字段**：`valid_from`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 被监护学生（人员） | `student_party_id` | 引用：[人员](#t-md_person) | 是 |  |
| 监护人 | `guardian_id` | 引用：[监护人](#t-edu_guardian) | 是 |  |
| 关系 | `relation_code` | 选项：[监护关系](#d-edu_guardian_relation) | 是 |  |
| 开始日期 | `valid_from` | 日期 | 是 |  |
| 结束日期 | `valid_to` | 日期 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

<a id="t-edu_guardian_binding"></a>

### 家校绑定申请　`edu_guardian_binding`

家长在小程序申请；审核通过后建立监护人身份与监护关系。

**一行代表**：一次家长绑定孩子的申请　·　**分类**：事实　·　**位置**：`t_edu.edu_guardian_binding`　·　**来自现有表**：`edu_family_bindings`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 申请编号 | `binding_no` | 编号 | 是 |  |
| 申请绑定的学生 | `student_id` | 引用：[学生（在校身份）](#t-edu_student) | 是 | 用于核验的在校身份 |
| 申请人 | `applicant_user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 自述关系 | `claimed_relation_code` | 选项：[监护关系](#d-edu_guardian_relation) | 是 |  |
| 申请说明 | `request_note` | 长文本 |  | 敏感：个人 |
| 状态 | `status_code` | 选项：[家校绑定状态](#d-edu_binding_status) | 是 |  |
| 审核人 | `reviewed_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 审核时间 | `reviewed_at` | 日期时间 |  |  |
| 驳回原因 | `reject_reason` | 长文本 |  |  |
| 解绑人 | `unbound_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 解绑时间 | `unbound_at` | 日期时间 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（所属组织、申请编号）

<a id="dom-evaluation"></a>

## 14. 评教与满意度

听评课与学生满意度调查。

```mermaid
erDiagram
    edu_lesson_evaluation_template["听评课模板"] {
        主键 id PK "主键"
        文本 template_name "模板名称"
    }
    edu_lesson_evaluation_task["听评课任务"] {
        主键 id PK "主键"
        编号 task_no "任务编号"
        选项 evaluation_type_code "听评课类型"
        引用 schedule_entry_id FK "听课的课表条目"
        日期 scheduled_date "听课日期"
        引用 teacher_id FK "授课教师"
        引用 template_id FK "评分模板"
        选项 status_code "状态"
    }
    edu_lesson_evaluation_assignment["评课记录"] {
        主键 id PK "主键"
        引用 task_id FK "听评课任务"
        引用 evaluator_user_id FK "评课人"
        选项 score_level_code "等级"
        选项 status_code "状态"
        引用 reviewed_by FK "审核人"
    }
    edu_lesson_evaluation_score["评课维度得分"] {
        主键 id PK "主键"
        引用 assignment_id FK "评课记录"
    }
    edu_survey["满意度调查"] {
        主键 id PK "主键"
        日期 month_start_date "调查月份"
        引用 class_id FK "班级"
        选项 status_code "状态"
    }
    edu_survey_item["调查项"] {
        主键 id PK "主键"
        引用 survey_id FK "调查"
        引用 course_id FK "课程"
        引用 teacher_id FK "教师"
    }
    edu_survey_participant["调查参与学生"] {
        主键 id PK "主键"
        引用 survey_id FK "调查"
        引用 student_id FK "学生"
    }
    edu_survey_submission["调查提交"] {
        主键 id PK "主键"
        引用 survey_id FK "调查"
        引用 respondent_user_id FK "提交人"
        选项 identity_mode_code "提交方式"
    }
    edu_survey_answer["调查答案"] {
        主键 id PK "主键"
        引用 submission_id FK "提交"
        引用 item_id FK "调查项"
        选项 rating_code "满意度"
    }
    edu_lesson_plan_check_task["教案检查任务"] {
        主键 id PK "主键"
        选项 status_code "任务状态"
        引用 published_by FK "发布人"
    }
    edu_lesson_plan_task_teacher["教案任务选中教师"] {
        主键 id PK "主键"
        引用 task_id FK "教案检查任务"
        引用 teacher_id FK "教师"
    }
    edu_lesson_plan_assignment["教师教案任务"] {
        主键 id PK "主键"
        引用 task_id FK "教案检查任务"
        引用 teacher_id FK "教师"
        引用 teacher_user_id FK "教师租户用户"
        引用 department_id FK "发布时所属部门"
    }
    edu_lesson_plan_requirement["应交教案"] {
        主键 id PK "主键"
        引用 task_id FK "教案检查任务"
        引用 assignment_id FK "教师任务"
        引用 teacher_id FK "教师"
        引用 schedule_entry_id FK "课表条目"
        引用 offering_id FK "开课计划"
        选项 status_code "应交状态"
    }
    edu_lesson_plan_submission["教案提交版本"] {
        主键 id PK "主键"
        引用 requirement_id FK "应交教案"
        选项 status_code "审核状态"
        时间 submitted_at "提交时间"
        引用 submitted_by FK "提交人"
        引用 reviewed_by FK "审核人"
    }
    edu_homework_task["作业收集任务"] {
        主键 id PK "主键"
        引用 offering_id FK "开课计划"
        引用 course_id FK "课程"
        引用 class_id FK "班级"
        引用 teacher_id FK "发布教师"
        引用 teacher_user_id FK "发布教师租户用户"
        选项 status_code "任务状态"
        时间 published_at "发布时间"
    }
    edu_homework_recipient["学生作业任务"] {
        主键 id PK "主键"
        引用 task_id FK "作业任务"
        引用 student_id FK "学生"
        引用 student_user_id FK "学生租户用户"
        选项 status_code "提交状态"
    }
    edu_homework_submission["学生作业提交版本"] {
        主键 id PK "主键"
        引用 recipient_id FK "学生作业任务"
        时间 submitted_at "提交时间"
        引用 submitted_by FK "提交人"
        引用 reviewed_by FK "批阅人"
        选项 score_level_code "评价等级"
    }
    edu_homeroom_ledger["班主任考核台账"] {
        主键 id PK "主键"
        引用 class_id FK "被考核班级"
        引用 teacher_id FK "登记时首位有效班主任"
        日期 record_date "登记日期"
        选项 ledger_type_code "账本类型"
        选项 source_code "登记来源"
    }
    edu_homeroom_performance["班主任月度绩效"] {
        主键 id PK "主键"
        引用 class_id FK "考核班级"
        引用 teacher_id FK "生成时首位有效班主任"
        选项 category_code "班主任类别"
    }
    edu_homeroom_base_allowance_rule["班主任基础津贴规则"] {
        主键 id PK "主键"
    }
    edu_homeroom_base_allowance["班主任基础管理津贴"] {
        主键 id PK "主键"
        引用 class_id FK "核算班级"
        引用 teacher_id FK "生成时首位有效班主任"
        选项 category_code "班主任类别"
    }
    edu_homeroom_performance_allowance_rule["班主任绩效津贴规则"] {
        主键 id PK "主键"
    }
    edu_homeroom_allowance["班主任月度津贴汇总"] {
        主键 id PK "主键"
        引用 class_id FK "核算班级"
        引用 teacher_id FK "生成时首位有效班主任"
        选项 category_code "班主任类别"
        引用 base_allowance_id FK "基础管理津贴记录"
        引用 performance_id FK "绩效考核记录"
        选项 performance_level_code "绩效档次"
        时间 calculated_at "最近核算时间"
    }
    edu_class["班级（其他领域）"]
    edu_course["课程（其他领域）"]
    edu_course_offering["开课计划（其他领域）"]
    edu_schedule_entry["课表条目（其他领域）"]
    edu_student["学生（在校身份）（其他领域）"]
    edu_teacher["教师（其他领域）"]
    sys_department["部门（其他领域）"]
    sys_user["租户内用户（其他领域）"]
    edu_schedule_entry ||--o{ edu_lesson_evaluation_task : "听课的课表条目"
    edu_teacher ||--o{ edu_lesson_evaluation_task : "授课教师"
    edu_lesson_evaluation_template ||--o{ edu_lesson_evaluation_task : "评分模板"
    edu_lesson_evaluation_task ||--o{ edu_lesson_evaluation_assignment : "听评课任务"
    sys_user ||--o{ edu_lesson_evaluation_assignment : "评课人"
    sys_user |o--o{ edu_lesson_evaluation_assignment : "审核人"
    edu_lesson_evaluation_assignment ||--o{ edu_lesson_evaluation_score : "评课记录"
    edu_class ||--o{ edu_survey : "班级"
    edu_survey ||--o{ edu_survey_item : "调查"
    edu_course ||--o{ edu_survey_item : "课程"
    edu_teacher ||--o{ edu_survey_item : "教师"
    edu_survey ||--o{ edu_survey_participant : "调查"
    edu_student ||--o{ edu_survey_participant : "学生"
    edu_survey ||--o{ edu_survey_submission : "调查"
    sys_user |o--o{ edu_survey_submission : "提交人"
    edu_survey_submission ||--o{ edu_survey_answer : "提交"
    edu_survey_item ||--o{ edu_survey_answer : "调查项"
    sys_user |o--o{ edu_lesson_plan_check_task : "发布人"
    edu_lesson_plan_check_task ||--o{ edu_lesson_plan_task_teacher : "教案检查任务"
    edu_teacher ||--o{ edu_lesson_plan_task_teacher : "教师"
    edu_lesson_plan_check_task ||--o{ edu_lesson_plan_assignment : "教案检查任务"
    edu_teacher ||--o{ edu_lesson_plan_assignment : "教师"
    sys_user ||--o{ edu_lesson_plan_assignment : "教师租户用户"
    sys_department |o--o{ edu_lesson_plan_assignment : "发布时所属部门"
    edu_lesson_plan_check_task ||--o{ edu_lesson_plan_requirement : "教案检查任务"
    edu_lesson_plan_assignment ||--o{ edu_lesson_plan_requirement : "教师任务"
    edu_teacher ||--o{ edu_lesson_plan_requirement : "教师"
    edu_schedule_entry ||--o{ edu_lesson_plan_requirement : "课表条目"
    edu_course_offering ||--o{ edu_lesson_plan_requirement : "开课计划"
    edu_lesson_plan_requirement ||--o{ edu_lesson_plan_submission : "应交教案"
    sys_user ||--o{ edu_lesson_plan_submission : "提交人"
    sys_user |o--o{ edu_lesson_plan_submission : "审核人"
    edu_course_offering ||--o{ edu_homework_task : "开课计划"
    edu_course ||--o{ edu_homework_task : "课程"
    edu_class ||--o{ edu_homework_task : "班级"
    edu_teacher ||--o{ edu_homework_task : "发布教师"
    sys_user ||--o{ edu_homework_task : "发布教师租户用户"
    edu_homework_task ||--o{ edu_homework_recipient : "作业任务"
    edu_student ||--o{ edu_homework_recipient : "学生"
    sys_user |o--o{ edu_homework_recipient : "学生租户用户"
    edu_homework_recipient ||--o{ edu_homework_submission : "学生作业任务"
    sys_user ||--o{ edu_homework_submission : "提交人"
    sys_user |o--o{ edu_homework_submission : "批阅人"
    edu_class ||--o{ edu_homeroom_ledger : "被考核班级"
    edu_teacher ||--o{ edu_homeroom_ledger : "登记时首位有效班主任"
    edu_class ||--o{ edu_homeroom_performance : "考核班级"
    edu_teacher ||--o{ edu_homeroom_performance : "生成时首位有效班主任"
    edu_class ||--o{ edu_homeroom_base_allowance : "核算班级"
    edu_teacher ||--o{ edu_homeroom_base_allowance : "生成时首位有效班主任"
    edu_class ||--o{ edu_homeroom_allowance : "核算班级"
    edu_teacher ||--o{ edu_homeroom_allowance : "生成时首位有效班主任"
    edu_homeroom_base_allowance ||--o{ edu_homeroom_allowance : "基础管理津贴记录"
    edu_homeroom_performance ||--o{ edu_homeroom_allowance : "绩效考核记录"
```

<a id="t-edu_lesson_evaluation_template"></a>

### 听评课模板　`edu_lesson_evaluation_template`

**一行代表**：一个评分模板　·　**分类**：实体　·　**位置**：`t_edu.edu_lesson_evaluation_template`　·　**软删除**：是　·　**来自现有表**：`edu_lesson_evaluation_templates`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 模板名称 | `template_name` | 文本 | 是 |  |
| 说明 | `description` | 长文本 |  |  |
| 评分维度配置 | `dimension_config` | 结构化数据 | 是 |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、模板名称）

<a id="t-edu_lesson_evaluation_task"></a>

### 听评课任务　`edu_lesson_evaluation_task`

**一行代表**：一次听评课安排　·　**分类**：事实　·　**位置**：`t_edu.edu_lesson_evaluation_task`　·　**默认时间字段**：`scheduled_date`　·　**来自现有表**：`edu_lesson_evaluation_tasks`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 任务编号 | `task_no` | 编号 | 是 |  |
| 听评课类型 | `evaluation_type_code` | 选项：[听评课类型](#d-edu_evaluation_type) | 是 |  |
| 听课的课表条目 | `schedule_entry_id` | 引用：[课表条目](#t-edu_schedule_entry) | 是 |  |
| 听课日期 | `scheduled_date` | 日期 | 是 |  |
| 授课教师 | `teacher_id` | 引用：[教师](#t-edu_teacher) | 是 |  |
| 评分模板 | `template_id` | 引用：[听评课模板](#t-edu_lesson_evaluation_template) | 是 |  |
| 模板快照 | `template_snapshot` | 结构化数据 |  | 快照：保存当时的值，不随来源变化 |
| 截止时间 | `deadline_at` | 日期时间 |  |  |
| 状态 | `status_code` | 选项：[听评课任务状态](#d-edu_evaluation_task_status) | 是 |  |
| 发布时间 | `published_at` | 日期时间 |  |  |
| 备注 | `remark` | 长文本 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（所属组织、任务编号）

<a id="t-edu_lesson_evaluation_assignment"></a>

### 评课记录　`edu_lesson_evaluation_assignment`

**一行代表**：一位评课人对一次听课的评价　·　**分类**：事实　·　**位置**：`t_edu.edu_lesson_evaluation_assignment`　·　**来自现有表**：`edu_lesson_evaluation_assignments`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 听评课任务 | `task_id` | 引用：[听评课任务](#t-edu_lesson_evaluation_task) | 是 |  |
| 评课人 | `evaluator_user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 总分 | `total_score` | 数值（2 位小数） |  |  |
| 等级 | `score_level_code` | 选项：[成绩等级](#d-edu_score_level) |  |  |
| 亮点 | `highlights` | 长文本 |  |  |
| 问题 | `issues` | 长文本 |  |  |
| 建议 | `suggestions` | 长文本 |  |  |
| 状态 | `status_code` | 选项：[评课记录状态](#d-edu_evaluation_assignment_status) | 是 |  |
| 提交时间 | `submitted_at` | 日期时间 |  |  |
| 审核人 | `reviewed_by` | 引用：[租户内用户](#t-sys_user) |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（听评课任务、评课人）

<a id="t-edu_lesson_evaluation_score"></a>

### 评课维度得分　`edu_lesson_evaluation_score`

**一行代表**：一条评课记录在一个维度上的得分　·　**分类**：事实　·　**位置**：`t_edu.edu_lesson_evaluation_score`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 评课记录 | `assignment_id` | 引用：[评课记录](#t-edu_lesson_evaluation_assignment) | 是 |  |
| 维度标识 | `dimension_key` | 程序标识 | 是 | 对应模板的评分维度 |
| 维度名称 | `dimension_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 得分 | `score_value` | 数值（2 位小数） | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（评课记录、维度标识）

<a id="t-edu_survey"></a>

### 满意度调查　`edu_survey`

**一行代表**：一个班级一个月的一次教师授课满意度调查　·　**分类**：实体　·　**位置**：`t_edu.edu_survey`　·　**默认时间字段**：`month_start_date`　·　**软删除**：是　·　**来自现有表**：`edu_satisfaction_surveys`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 调查月份 | `month_start_date` | 日期 | 是 | 存当月第一天 |
| 班级 | `class_id` | 引用：[班级](#t-edu_class) | 是 |  |
| 标题 | `title` | 文本 | 是 |  |
| 截止时间 | `deadline_at` | 日期时间 |  |  |
| 状态 | `status_code` | 选项：[调查状态](#d-edu_survey_status) | 是 |  |
| 发布时间 | `published_at` | 日期时间 |  |  |
| 结束时间 | `closed_at` | 日期时间 |  |  |
| 最近提醒时间 | `last_reminded_at` | 日期时间 |  |  |
| 提醒次数 | `reminder_count` | 整数 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、调查月份、班级）

<a id="t-edu_survey_item"></a>

### 调查项　`edu_survey_item`

**一行代表**：调查中的一门课程及其教师　·　**分类**：实体　·　**位置**：`t_edu.edu_survey_item`　·　**来自现有表**：`edu_satisfaction_survey_items`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 调查 | `survey_id` | 引用：[满意度调查](#t-edu_survey) | 是 |  |
| 课程 | `course_id` | 引用：[课程](#t-edu_course) | 是 |  |
| 教师 | `teacher_id` | 引用：[教师](#t-edu_teacher) | 是 |  |
| 课程名称 | `course_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 教师姓名 | `teacher_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 排序 | `sort_no` | 整数 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（调查、课程、教师）

<a id="t-edu_survey_participant"></a>

### 调查参与学生　`edu_survey_participant`

**一行代表**：一名应参与调查的学生　·　**分类**：桥接　·　**位置**：`t_edu.edu_survey_participant`　·　**来自现有表**：`edu_satisfaction_participants`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 调查 | `survey_id` | 引用：[满意度调查](#t-edu_survey) | 是 |  |
| 学生 | `student_id` | 引用：[学生（在校身份）](#t-edu_student) | 是 |  |
| 首次查看时间 | `first_seen_at` | 日期时间 |  |  |
| 最近提醒时间 | `last_notified_at` | 日期时间 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（调查、学生）

<a id="t-edu_survey_submission"></a>

### 调查提交　`edu_survey_submission`

匿名提交时不保存学生。

**一行代表**：一名学生的一次提交　·　**分类**：事实　·　**位置**：`t_edu.edu_survey_submission`　·　**来自现有表**：`edu_satisfaction_submissions`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 调查 | `survey_id` | 引用：[满意度调查](#t-edu_survey) | 是 |  |
| 提交人 | `respondent_user_id` | 引用：[租户内用户](#t-sys_user) |  | 匿名时为空 |
| 提交方式 | `identity_mode_code` | 选项：[提交方式](#d-edu_survey_identity_mode) | 是 |  |
| 提交时间 | `submitted_at` | 日期时间 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

<a id="t-edu_survey_answer"></a>

### 调查答案　`edu_survey_answer`

**一行代表**：一次提交中对一个调查项的评价　·　**分类**：事实　·　**位置**：`t_edu.edu_survey_answer`　·　**来自现有表**：`edu_satisfaction_answers`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 提交 | `submission_id` | 引用：[调查提交](#t-edu_survey_submission) | 是 |  |
| 调查项 | `item_id` | 引用：[调查项](#t-edu_survey_item) | 是 |  |
| 满意度 | `rating_code` | 选项：[满意度](#d-edu_satisfaction_rating) | 是 |  |
| 说明 | `explanation` | 长文本 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（提交、调查项）

<a id="t-edu_lesson_plan_check_task"></a>

### 教案检查任务　`edu_lesson_plan_check_task`

发布时冻结教师和课表范围。

**一行代表**：一个组织一个月份的教案检查任务　·　**分类**：实体　·　**位置**：`t_edu.edu_lesson_plan_check_task`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 任务名称 | `title` | 文本 | 是 |  |
| 检查月份 | `month` | 日期 | 是 | 固定为当月第一天 |
| 提交截止时间 | `deadline_at` | 日期时间 | 是 |  |
| 任务状态 | `status_code` | 选项：[教案检查任务状态](#d-edu_lesson_plan_task_status) | 是 |  |
| 教师数 | `teacher_count` | 整数 | 是 |  |
| 应交教案数 | `expected_count` | 整数 | 是 |  |
| 范围冻结时间 | `snapshot_at` | 日期时间 |  |  |
| 发布时间 | `published_at` | 日期时间 |  |  |
| 发布人 | `published_by` | 引用：[租户内用户](#t-sys_user) |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、检查月份）

<a id="t-edu_lesson_plan_task_teacher"></a>

### 教案任务选中教师　`edu_lesson_plan_task_teacher`

**一行代表**：一个草稿任务选中的一位教师　·　**分类**：桥接　·　**位置**：`t_edu.edu_lesson_plan_task_teacher`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 教案检查任务 | `task_id` | 引用：[教案检查任务](#t-edu_lesson_plan_check_task) | 是 |  |
| 教师 | `teacher_id` | 引用：[教师](#t-edu_teacher) | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（教案检查任务、教师）

<a id="t-edu_lesson_plan_assignment"></a>

### 教师教案任务　`edu_lesson_plan_assignment`

**一行代表**：月度教案任务分配给一位教师的汇总快照　·　**分类**：事实　·　**位置**：`t_edu.edu_lesson_plan_assignment`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 教案检查任务 | `task_id` | 引用：[教案检查任务](#t-edu_lesson_plan_check_task) | 是 |  |
| 教师 | `teacher_id` | 引用：[教师](#t-edu_teacher) | 是 |  |
| 教师租户用户 | `teacher_user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 发布时所属部门 | `department_id` | 引用：[部门](#t-sys_department) |  |  |
| 教师姓名 | `teacher_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化；敏感：个人 |
| 部门名称 | `department_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 应交教案数 | `expected_count` | 整数 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（教案检查任务、教师）

<a id="t-edu_lesson_plan_requirement"></a>

### 应交教案　`edu_lesson_plan_requirement`

**一行代表**：按月课表展开的一堂课及其应交教案　·　**分类**：事实　·　**位置**：`t_edu.edu_lesson_plan_requirement`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 教案检查任务 | `task_id` | 引用：[教案检查任务](#t-edu_lesson_plan_check_task) | 是 |  |
| 教师任务 | `assignment_id` | 引用：[教师教案任务](#t-edu_lesson_plan_assignment) | 是 |  |
| 教师 | `teacher_id` | 引用：[教师](#t-edu_teacher) | 是 |  |
| 课表条目 | `schedule_entry_id` | 引用：[课表条目](#t-edu_schedule_entry) | 是 |  |
| 开课计划 | `offering_id` | 引用：[开课计划](#t-edu_course_offering) | 是 |  |
| 授课日期 | `lesson_date` | 日期 | 是 |  |
| 授课星期 | `weekday` | 整数 | 是 | ISO 1 至 7 |
| 连续课时数 | `consecutive_periods` | 整数 | 是 |  |
| 课程名称 | `course_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 班级名称 | `class_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 起始节次名称 | `slot_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 应交状态 | `status_code` | 选项：[应交教案状态](#d-edu_lesson_plan_requirement_status) | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（教案检查任务、教师、课表条目、授课日期）

<a id="t-edu_lesson_plan_submission"></a>

### 教案提交版本　`edu_lesson_plan_submission`

附件通过统一文件服务关联，不在本表保存 ID 数组。

**一行代表**：教师对一堂课提交的一版教案　·　**分类**：事实　·　**位置**：`t_edu.edu_lesson_plan_submission`　·　**默认时间字段**：`submitted_at`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 应交教案 | `requirement_id` | 引用：[应交教案](#t-edu_lesson_plan_requirement) | 是 |  |
| 提交版本号 | `version_no` | 整数 | 是 |  |
| 提交说明 | `submit_note` | 长文本 |  |  |
| 审核状态 | `status_code` | 选项：[应交教案状态](#d-edu_lesson_plan_requirement_status) | 是 |  |
| 提交时间 | `submitted_at` | 日期时间 | 是 |  |
| 提交人 | `submitted_by` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 审核时间 | `reviewed_at` | 日期时间 |  |  |
| 审核人 | `reviewed_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 驳回原因 | `reject_reason` | 长文本 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（应交教案、提交版本号）

<a id="t-edu_homework_task"></a>

### 作业收集任务　`edu_homework_task`

**一行代表**：教师面向一个班级发布的一次作业收集任务　·　**分类**：实体　·　**位置**：`t_edu.edu_homework_task`　·　**默认时间字段**：`published_at`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 开课计划 | `offering_id` | 引用：[开课计划](#t-edu_course_offering) | 是 |  |
| 课程 | `course_id` | 引用：[课程](#t-edu_course) | 是 |  |
| 班级 | `class_id` | 引用：[班级](#t-edu_class) | 是 |  |
| 发布教师 | `teacher_id` | 引用：[教师](#t-edu_teacher) | 是 |  |
| 发布教师租户用户 | `teacher_user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 作业标题 | `title` | 文本 | 是 |  |
| 作业要求 | `description` | 长文本 | 是 |  |
| 课程名称 | `course_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 班级名称 | `class_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 教师姓名 | `teacher_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化；敏感：个人 |
| 提交截止时间 | `deadline_at` | 日期时间 | 是 |  |
| 任务状态 | `status_code` | 选项：[作业收集任务状态](#d-edu_homework_task_status) | 是 |  |
| 发布时学生数 | `student_count` | 整数 | 是 |  |
| 发布时间 | `published_at` | 日期时间 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

<a id="t-edu_homework_recipient"></a>

### 学生作业任务　`edu_homework_recipient`

**一行代表**：作业任务分配给一名学生的状态　·　**分类**：事实　·　**位置**：`t_edu.edu_homework_recipient`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 作业任务 | `task_id` | 引用：[作业收集任务](#t-edu_homework_task) | 是 |  |
| 学生 | `student_id` | 引用：[学生（在校身份）](#t-edu_student) | 是 |  |
| 学生租户用户 | `student_user_id` | 引用：[租户内用户](#t-sys_user) |  | 未开通账号时为空 |
| 学号 | `student_no_snapshot` | 编号 |  | 快照：保存当时的值，不随来源变化 |
| 学生姓名 | `student_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化；敏感：个人 |
| 提交状态 | `status_code` | 选项：[学生作业任务状态](#d-edu_homework_recipient_status) | 是 |  |
| 是否被教师抽检 | `is_sampled` | 是 / 否 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（作业任务、学生）

<a id="t-edu_homework_submission"></a>

### 学生作业提交版本　`edu_homework_submission`

附件通过统一文件服务关联，不在本表保存 ID 数组。

**一行代表**：一名学生提交的一版作业　·　**分类**：事实　·　**位置**：`t_edu.edu_homework_submission`　·　**默认时间字段**：`submitted_at`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 学生作业任务 | `recipient_id` | 引用：[学生作业任务](#t-edu_homework_recipient) | 是 |  |
| 提交版本号 | `version_no` | 整数 | 是 |  |
| 提交说明 | `submit_note` | 长文本 |  |  |
| 提交时间 | `submitted_at` | 日期时间 | 是 |  |
| 提交人 | `submitted_by` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 批阅时间 | `reviewed_at` | 日期时间 |  |  |
| 批阅人 | `reviewed_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 教师评语 | `teacher_comment` | 长文本 |  |  |
| 评价等级 | `score_level_code` | 选项：[作业评价等级](#d-edu_homework_score_level) |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（学生作业任务、提交版本号）

<a id="t-edu_homeroom_ledger"></a>

### 班主任考核台账　`edu_homeroom_ledger`

**一行代表**：一个班级一次班主任考核加扣分记录　·　**分类**：事实　·　**位置**：`t_edu.edu_homeroom_ledger`　·　**默认时间字段**：`record_date`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 被考核班级 | `class_id` | 引用：[班级](#t-edu_class) | 是 |  |
| 登记时首位有效班主任 | `teacher_id` | 引用：[教师](#t-edu_teacher) | 是 |  |
| 班级名称 | `class_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 全部有效班主任姓名 | `teacher_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化；敏感：个人 |
| 登记日期 | `record_date` | 日期 | 是 |  |
| 账本类型 | `ledger_type_code` | 选项：[班主任考核账本类型](#d-edu_homeroom_ledger_type) | 是 |  |
| 固定考核项目标识 | `item_key` | 程序标识 |  |  |
| 考核项目名称 | `item_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 加扣分值 | `score` | 数值（2 位小数） | 是 | 正数加分、负数扣分 |
| 登记说明 | `note` | 长文本 |  |  |
| 登记来源 | `source_code` | 选项：[班主任考核登记来源](#d-edu_homeroom_record_source) | 是 |  |
| 登记人姓名 | `recorder_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化；敏感：个人 |
| 客户端幂等请求标识 | `request_id` | 标识 | 是 |  |
| 乐观锁版本号 | `version` | 整数 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、客户端幂等请求标识）

<a id="t-edu_homeroom_performance"></a>

### 班主任月度绩效　`edu_homeroom_performance`

**一行代表**：一个班级一个月份的班主任绩效名单快照　·　**分类**：事实　·　**位置**：`t_edu.edu_homeroom_performance`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 考核月份 | `month` | 日期 | 是 | 固定为当月第一天 |
| 考核班级 | `class_id` | 引用：[班级](#t-edu_class) | 是 |  |
| 生成时首位有效班主任 | `teacher_id` | 引用：[教师](#t-edu_teacher) | 是 |  |
| 班级编号 | `class_no_snapshot` | 编号 |  | 快照：保存当时的值，不随来源变化 |
| 班级名称 | `class_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 全部有效班主任姓名 | `teacher_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化；敏感：个人 |
| 班主任类别 | `category_code` | 选项：[班主任类别](#d-edu_homeroom_category) | 是 |  |
| 考核备注 | `remark` | 长文本 |  |  |
| 乐观锁版本号 | `version` | 整数 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、考核月份、考核班级）

<a id="t-edu_homeroom_base_allowance_rule"></a>

### 班主任基础津贴规则　`edu_homeroom_base_allowance_rule`

**一行代表**：一个组织当前使用的一套班主任基础管理津贴规则　·　**分类**：实体　·　**位置**：`t_edu.edu_homeroom_base_allowance_rule`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 基础在校人数 | `base_student_count` | 整数 | 是 |  |
| 最低班级管理津贴 | `minimum_allowance_amount` | 金额 | 是 |  |
| 超基础人数每人津贴 | `excess_student_amount` | 金额 | 是 |  |
| 勤工学生每人津贴 | `work_study_student_amount` | 金额 | 是 |  |
| 乐观锁版本号 | `version` | 整数 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织）

<a id="t-edu_homeroom_base_allowance"></a>

### 班主任基础管理津贴　`edu_homeroom_base_allowance`

**一行代表**：一个班级一个月份的基础管理津贴核算快照　·　**分类**：事实　·　**位置**：`t_edu.edu_homeroom_base_allowance`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 核算月份 | `month` | 日期 | 是 |  |
| 人数统计日期 | `count_date` | 日期 | 是 |  |
| 核算班级 | `class_id` | 引用：[班级](#t-edu_class) | 是 |  |
| 生成时首位有效班主任 | `teacher_id` | 引用：[教师](#t-edu_teacher) | 是 |  |
| 班级编号 | `class_no_snapshot` | 编号 |  | 快照：保存当时的值，不随来源变化 |
| 班级名称 | `class_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 全部有效班主任姓名 | `teacher_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化；敏感：个人 |
| 班主任类别 | `category_code` | 选项：[班主任类别](#d-edu_homeroom_category) | 是 |  |
| 班级总人数 | `class_size` | 整数 | 是 |  |
| 有效在籍人数 | `enrolled_count` | 整数 | 是 |  |
| 勤工学生人数 | `work_study_count` | 整数 | 是 |  |
| 核算规则快照 | `rule_snapshot` | 结构化数据 |  | 快照：保存当时的值，不随来源变化 |
| 班级管理津贴 | `class_allowance_amount` | 金额 | 是 |  |
| 勤工学生管理津贴 | `student_allowance_amount` | 金额 | 是 |  |
| 基础管理津贴合计 | `base_allowance_amount` | 金额 | 是 |  |
| 核算备注 | `remark` | 长文本 |  |  |
| 乐观锁版本号 | `version` | 整数 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、核算月份、核算班级）

<a id="t-edu_homeroom_performance_allowance_rule"></a>

### 班主任绩效津贴规则　`edu_homeroom_performance_allowance_rule`

**一行代表**：一个组织当前使用的一套绩效档次津贴规则　·　**分类**：实体　·　**位置**：`t_edu.edu_homeroom_performance_allowance_rule`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| A 档绩效津贴 | `a_amount` | 金额 | 是 |  |
| B 档绩效津贴 | `b_amount` | 金额 | 是 |  |
| C 档绩效津贴 | `c_amount` | 金额 | 是 |  |
| 乐观锁版本号 | `version` | 整数 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织）

<a id="t-edu_homeroom_allowance"></a>

### 班主任月度津贴汇总　`edu_homeroom_allowance`

仅表示核算结果，不代表正式 HR 薪资或支付记录。

**一行代表**：一个班级一个月份的应计津贴汇总　·　**分类**：事实　·　**位置**：`t_edu.edu_homeroom_allowance`　·　**默认时间字段**：`calculated_at`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 核算月份 | `month` | 日期 | 是 |  |
| 核算班级 | `class_id` | 引用：[班级](#t-edu_class) | 是 |  |
| 生成时首位有效班主任 | `teacher_id` | 引用：[教师](#t-edu_teacher) | 是 |  |
| 班级编号 | `class_no_snapshot` | 编号 |  | 快照：保存当时的值，不随来源变化 |
| 班级名称 | `class_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 全部有效班主任姓名 | `teacher_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化；敏感：个人 |
| 班主任类别 | `category_code` | 选项：[班主任类别](#d-edu_homeroom_category) | 是 |  |
| 基础管理津贴记录 | `base_allowance_id` | 引用：[班主任基础管理津贴](#t-edu_homeroom_base_allowance) | 是 |  |
| 基础津贴来源版本 | `base_allowance_version` | 整数 |  | 快照：保存当时的值，不随来源变化 |
| 绩效考核记录 | `performance_id` | 引用：[班主任月度绩效](#t-edu_homeroom_performance) | 是 |  |
| 绩效来源版本 | `performance_version` | 整数 |  | 快照：保存当时的值，不随来源变化 |
| 绩效总分 | `performance_score` | 数值（2 位小数） | 是 |  |
| 月度绩效排名 | `performance_rank` | 整数 | 是 |  |
| 参与排名班级数 | `cohort_count` | 整数 | 是 |  |
| 绩效档次 | `performance_level_code` | 选项：[班主任绩效档次](#d-edu_homeroom_performance_level) | 是 |  |
| 基础管理津贴 | `base_allowance_amount` | 金额 | 是 |  |
| 绩效档次津贴 | `performance_allowance_amount` | 金额 | 是 |  |
| 档次津贴规则快照 | `rule_snapshot` | 结构化数据 |  | 快照：保存当时的值，不随来源变化 |
| 其他津贴金额 | `other_amount` | 金额 | 是 |  |
| 人工奖扣调整金额 | `adjustment_amount` | 金额 | 是 |  |
| 应计津贴合计 | `payable_amount` | 金额 | 是 |  |
| 核算备注 | `remark` | 长文本 |  |  |
| 最近核算时间 | `calculated_at` | 日期时间 | 是 |  |
| 乐观锁版本号 | `version` | 整数 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、核算月份、核算班级）

<a id="dom-admission"></a>

## 15. 招生

招生计划、名额、线索、跟进、报名、录取。

```mermaid
erDiagram
    edu_adm_teacher["招生老师"] {
        主键 id PK "主键"
        引用 party_id FK "人员"
        编号 teacher_no "招生老师编号"
        选项 employment_type_code "任职类型"
    }
    edu_adm_work_log["招生工作记录"] {
        主键 id PK "主键"
        引用 teacher_id FK "招生老师"
    }
    edu_adm_settlement["招生核算"] {
        主键 id PK "主键"
        引用 teacher_id FK "招生老师"
    }
    edu_adm_settlement_line["招生核算明细"] {
        主键 id PK "主键"
        引用 settlement_id FK "核算单"
        引用 student_id FK "学生在校身份"
    }
    edu_adm_campaign["招生计划"] {
        主键 id PK "主键"
        引用 academic_year_id FK "学年"
        选项 status_code "状态"
    }
    edu_adm_campaign_quota["招生名额"] {
        主键 id PK "主键"
        引用 campaign_id FK "招生计划"
        引用 major_id FK "专业"
        选项 study_mode_code "学习形式"
    }
    adm_lead["招生线索"] {
        主键 id PK "主键"
        编号 lead_no "线索编号"
        引用 campaign_id FK "招生计划"
        引用 party_id FK "人员"
        引用 source_school_id FK "生源学校"
        选项 channel_code "招生渠道"
        引用 intended_major_id FK "意向专业"
        引用 advisor_user_id FK "招生顾问"
        选项 status_code "线索状态"
    }
    adm_follow_up["跟进记录"] {
        主键 id PK "主键"
        引用 lead_id FK "线索"
        选项 follow_up_type_code "跟进方式"
        时间 followed_at "跟进时间"
        引用 followed_by FK "跟进人"
    }
    edu_adm_application["报名"] {
        主键 id PK "主键"
        编号 application_no "报名编号"
        引用 lead_id FK "来源线索"
        引用 campaign_id FK "招生计划"
        引用 major_id FK "报名专业"
        引用 party_id FK "申请人员"
        引用 teacher_id FK "招生老师"
        引用 term_id FK "意向学期"
        选项 residence_type_code "意向住宿"
        选项 category_code "招生类别"
        时间 applied_at "报名时间"
        选项 status_code "状态"
    }
    adm_offer["录取"] {
        主键 id PK "主键"
        编号 offer_no "录取编号"
        引用 application_id FK "报名"
        引用 major_id FK "录取专业"
        时间 offered_at "录取时间"
        选项 offer_status_code "录取状态"
        引用 student_id FK "报到后的学生"
    }
    edu_academic_year["学年（其他领域）"]
    edu_major["专业（其他领域）"]
    edu_student["学生（在校身份）（其他领域）"]
    edu_term["学期（其他领域）"]
    md_organization["外部机构（其他领域）"]
    md_person["人员（其他领域）"]
    sys_user["租户内用户（其他领域）"]
    md_person ||--o{ edu_adm_teacher : "人员"
    edu_adm_teacher ||--o{ edu_adm_work_log : "招生老师"
    edu_adm_teacher ||--o{ edu_adm_settlement : "招生老师"
    edu_adm_settlement ||--o{ edu_adm_settlement_line : "核算单"
    edu_student ||--o{ edu_adm_settlement_line : "学生在校身份"
    edu_academic_year ||--o{ edu_adm_campaign : "学年"
    edu_adm_campaign ||--o{ edu_adm_campaign_quota : "招生计划"
    edu_major ||--o{ edu_adm_campaign_quota : "专业"
    edu_adm_campaign ||--o{ adm_lead : "招生计划"
    md_person |o--o{ adm_lead : "人员"
    md_organization |o--o{ adm_lead : "生源学校"
    edu_major |o--o{ adm_lead : "意向专业"
    sys_user |o--o{ adm_lead : "招生顾问"
    adm_lead ||--o{ adm_follow_up : "线索"
    sys_user ||--o{ adm_follow_up : "跟进人"
    adm_lead |o--o{ edu_adm_application : "来源线索"
    edu_adm_campaign ||--o{ edu_adm_application : "招生计划"
    edu_major ||--o{ edu_adm_application : "报名专业"
    md_person ||--o{ edu_adm_application : "申请人员"
    edu_adm_teacher |o--o{ edu_adm_application : "招生老师"
    edu_term |o--o{ edu_adm_application : "意向学期"
    edu_adm_application ||--o{ adm_offer : "报名"
    edu_major ||--o{ adm_offer : "录取专业"
    edu_student |o--o{ adm_offer : "报到后的学生"
```

<a id="t-edu_adm_teacher"></a>

### 招生老师　`edu_adm_teacher`

招生身份独立于教学教师、员工及登录账号；姓名和联系方式通过人员主数据读取。

**一行代表**：一个人在一个学校或校区的招生身份　·　**分类**：实体　·　**位置**：`t_edu.edu_adm_teacher`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 人员 | `party_id` | 引用：[人员](#t-md_person) | 是 | 引用 md_person.party_id |
| 招生老师编号 | `teacher_no` | 编号 | 是 | 有效记录内唯一，留空由接口生成 |
| 任职类型 | `employment_type_code` | 选项：[员工类型](#d-hr_employee_type) | 是 | regular 全职、part_time 兼职；不代表已建立员工档案 |
| 是否在职 | `is_active` | 是 / 否 | 是 | 离职保留历史身份 |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（招生老师编号）；（所属组织、人员）

- 说明：唯一约束只覆盖 deleted_at 为空的记录。删除只软删除招生身份，不删除主数据。

<a id="t-edu_adm_work_log"></a>

### 招生工作记录　`edu_adm_work_log`

照片使用统一附件绑定，不保存 URL 数组。

**一行代表**：一个招生老师的一次工作留痕　·　**分类**：实体　·　**位置**：`t_edu.edu_adm_work_log`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 招生老师 | `teacher_id` | 引用：[招生老师](#t-edu_adm_teacher) | 是 |  |
| 工作时间 | `punched_at` | 日期时间 | 是 |  |
| 工作地点 | `location` | 文本 |  | 敏感：个人 |
| 工作说明 | `description` | 长文本 | 是 | 敏感：个人；默认不开放 AI |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

<a id="t-edu_adm_settlement"></a>

### 招生核算　`edu_adm_settlement`

按招生申请的缴费日期归月；学费单缴清后才计入。不读取学生档案，不代表发薪。

**一行代表**：一个招生老师一个月的核算快照　·　**分类**：实体　·　**位置**：`t_edu.edu_adm_settlement`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 招生老师 | `teacher_id` | 引用：[招生老师](#t-edu_adm_teacher) | 是 |  |
| 核算月首日 | `period_start` | 日期 | 是 |  |
| 下月首日 | `period_end` | 日期 | 是 | 左闭右开 |
| 每人佣金 | `base_per_student_snapshot` | 数值（2 位小数） | 是 | 快照：保存当时的值，不随来源变化；元 |
| 减免扣减系数 | `reduction_factor_snapshot` | 比例 | 是 | 快照：保存当时的值，不随来源变化 |
| 招生人数 | `student_count` | 整数 | 是 | 快照：保存当时的值，不随来源变化 |
| 已缴清人数 | `paid_count` | 整数 | 是 | 快照：保存当时的值，不随来源变化 |
| 佣金合计 | `commission_amount` | 金额 | 是 | 元 |
| 人工调整 | `adjustment_amount` | 金额 | 是 | 元，可为负 |
| 核算金额 | `total_amount` | 金额 | 是 | 元，不能为负 |
| 核算说明 | `remark` | 长文本 |  | 敏感：个人；人工调整时必填 |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（招生老师、核算月首日）

- 说明：唯一约束只覆盖未软删除的记录。

<a id="t-edu_adm_settlement_line"></a>

### 招生核算明细　`edu_adm_settlement_line`

仅随核算单保存，不接受客户端计算金额。

**一行代表**：一张核算单中的一个学生快照　·　**分类**：实体　·　**位置**：`t_edu.edu_adm_settlement_line`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 核算单 | `settlement_id` | 引用：[招生核算](#t-edu_adm_settlement) | 是 |  |
| 学生在校身份 | `student_id` | 引用：[学生（在校身份）](#t-edu_student) | 是 |  |
| 学号 | `student_no_snapshot` | 文本 | 是 | 快照：保存当时的值，不随来源变化 |
| 姓名 | `student_name_snapshot` | 文本 | 是 | 快照：保存当时的值，不随来源变化；敏感：个人 |
| 是否关联有效申请 | `has_bill_snapshot` | 是 / 否 | 是 | 快照：保存当时的值，不随来源变化；列名沿用，不表示财务账单 |
| 申请是否已登记缴清 | `is_paid_snapshot` | 是 / 否 | 是 | 快照：保存当时的值，不随来源变化；人工登记 |
| 申请学费减免 | `tuition_reduction_snapshot` | 数值（2 位小数） | 是 | 快照：保存当时的值，不随来源变化；元；取关联申请 |
| 佣金 | `commission_amount` | 金额 | 是 | 元 |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（核算单、学生在校身份）

<a id="t-edu_adm_campaign"></a>

### 招生计划　`edu_adm_campaign`

**一行代表**：一个学年的招生　·　**分类**：实体　·　**位置**：`t_edu.edu_adm_campaign`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 学年 | `academic_year_id` | 引用：[学年](#t-edu_academic_year) | 是 |  |
| 计划名称 | `campaign_name` | 文本 | 是 |  |
| 招生简章简介 | `introduction` | 长文本 |  | 纯文本 |
| 开始日期 | `start_date` | 日期 | 是 |  |
| 结束日期 | `end_date` | 日期 | 是 |  |
| 状态 | `status_code` | 选项：[招生计划状态](#d-adm_campaign_status) | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、学年）

- 说明：有效计划同组织同学年唯一；招生简介与结构化专业名额一起维护。

<a id="t-edu_adm_campaign_quota"></a>

### 招生名额　`edu_adm_campaign_quota`

**一行代表**：计划中一个专业的名额　·　**分类**：实体　·　**位置**：`t_edu.edu_adm_campaign_quota`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 招生计划 | `campaign_id` | 引用：[招生计划](#t-edu_adm_campaign) | 是 |  |
| 专业 | `major_id` | 引用：[专业](#t-edu_major) | 是 |  |
| 学习形式 | `study_mode_code` | 选项：[学习形式](#d-edu_study_mode) |  |  |
| 名额 | `quota` | 整数 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（招生计划、专业）

<a id="t-adm_lead"></a>

### 招生线索　`adm_lead`

潜在生源多为未成年人：联系电话加密存储，按哈希去重。

**一行代表**：一个潜在生源　·　**分类**：事实　·　**位置**：`t_edu.adm_lead`　·　**默认时间字段**：`created_at`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 线索编号 | `lead_no` | 编号 | 是 |  |
| 招生计划 | `campaign_id` | 引用：[招生计划](#t-edu_adm_campaign) | 是 |  |
| 人员 | `party_id` | 引用：[人员](#t-md_person) |  | 建档后关联 |
| 姓名 | `display_name` | 文本 | 是 | 敏感：个人 |
| 联系电话（密文） | `contact_phone_encrypted` | 长文本 |  | 敏感：机密 |
| 联系电话哈希 | `contact_phone_hash` | 文本 |  | 同一计划内去重 |
| 生源学校 | `source_school_id` | 引用：[外部机构](#t-md_organization) |  |  |
| 招生渠道 | `channel_code` | 选项：[招生渠道](#d-adm_channel) | 是 |  |
| 意向专业 | `intended_major_id` | 引用：[专业](#t-edu_major) |  |  |
| 招生顾问 | `advisor_user_id` | 引用：[租户内用户](#t-sys_user) |  |  |
| 线索状态 | `status_code` | 选项：[线索状态](#d-adm_lead_status) | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（线索编号）；（招生计划、联系电话哈希）

<a id="t-adm_follow_up"></a>

### 跟进记录　`adm_follow_up`

**一行代表**：对线索的一次跟进　·　**分类**：事实　·　**位置**：`t_edu.adm_follow_up`　·　**默认时间字段**：`followed_at`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 线索 | `lead_id` | 引用：[招生线索](#t-adm_lead) | 是 |  |
| 跟进方式 | `follow_up_type_code` | 选项：[跟进方式](#d-adm_follow_up_type) | 是 |  |
| 跟进时间 | `followed_at` | 日期时间 | 是 |  |
| 跟进人 | `followed_by` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 跟进内容 | `content` | 长文本 |  | 敏感：个人 |
| 下次跟进日期 | `next_follow_up_date` | 日期 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

<a id="t-edu_adm_application"></a>

### 报名　`edu_adm_application`

**一行代表**：一次报名　·　**分类**：事实　·　**位置**：`t_edu.edu_adm_application`　·　**默认时间字段**：`applied_at`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 报名编号 | `application_no` | 编号 | 是 |  |
| 来源线索 | `lead_id` | 引用：[招生线索](#t-adm_lead) |  | 直接登记时为空 |
| 招生计划 | `campaign_id` | 引用：[招生计划](#t-edu_adm_campaign) | 是 |  |
| 报名专业 | `major_id` | 引用：[专业](#t-edu_major) | 是 |  |
| 申请人员 | `party_id` | 引用：[人员](#t-md_person) | 是 | 不代表已入学 |
| 招生老师 | `teacher_id` | 引用：[招生老师](#t-edu_adm_teacher) |  | 与申请同组织 |
| 意向学期 | `term_id` | 引用：[学期](#t-edu_term) |  | 须属于计划学年 |
| 批次名称 | `batch_name` | 文本 |  | 登记文本 |
| 意向住宿 | `residence_type_code` | 选项：[招生意向住宿类型](#d-edu_adm_residence_type) |  |  |
| 招生类别 | `category_code` | 选项：[招生类别](#d-edu_adm_category) |  |  |
| 缴费登记 | `is_payment_confirmed` | 是 / 否 | 是 | 学费单缴清后回写 |
| 申请学费减免 | `requested_tuition_reduction` | 数值（2 位小数） | 是 | 元；招生核算按此扣减佣金，不调整真实账单 |
| 报名时间 | `applied_at` | 日期时间 | 是 |  |
| 状态 | `status_code` | 选项：[报名状态](#d-adm_application_status) | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（报名编号）

<a id="t-adm_offer"></a>

### 录取　`adm_offer`

报到时生成学生在校身份与学籍。

**一行代表**：一次录取决定　·　**分类**：事实　·　**位置**：`t_edu.adm_offer`　·　**默认时间字段**：`offered_at`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 录取编号 | `offer_no` | 编号 | 是 |  |
| 报名 | `application_id` | 引用：[报名](#t-edu_adm_application) | 是 |  |
| 录取专业 | `major_id` | 引用：[专业](#t-edu_major) | 是 |  |
| 录取时间 | `offered_at` | 日期时间 | 是 |  |
| 录取状态 | `offer_status_code` | 选项：[录取状态](#d-adm_offer_status) | 是 |  |
| 报到后的学生 | `student_id` | 引用：[学生（在校身份）](#t-edu_student) |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（录取编号）

<a id="dom-fee"></a>

## 16. 收费

收费项目与标准、账单、减免、收款、退费。

```mermaid
erDiagram
    fee_item["收费项目"] {
        主键 id PK "主键"
        编号 item_no "项目编号"
        选项 item_type_code "项目类型"
    }
    fee_standard["收费标准"] {
        主键 id PK "主键"
        引用 fee_item_id FK "收费项目"
        引用 major_id FK "适用专业"
        选项 study_mode_code "适用学习形式"
        选项 currency_code "币种"
        选项 billing_cycle_code "计费周期"
        日期 valid_from "生效日期"
    }
    fee_bill["账单"] {
        主键 id PK "主键"
        编号 bill_no "账单号"
        引用 student_id FK "学生"
        引用 term_id FK "学期"
        引用 academic_year_id FK "学年"
        日期 bill_date "出账日期"
        选项 currency_code "币种"
        选项 status_code "账单状态"
    }
    fee_bill_line["账单明细"] {
        主键 id PK "主键"
        引用 bill_id FK "账单"
        引用 fee_item_id FK "收费项目"
        引用 fee_standard_id FK "收费标准"
    }
    fee_waiver["减免"] {
        主键 id PK "主键"
        编号 waiver_no "减免编号"
        引用 bill_line_id FK "账单明细"
        选项 waiver_type_code "减免类型"
        引用 wf_instance_id FK "审批实例"
        选项 status_code "审批状态"
    }
    fee_payment["收款"] {
        主键 id PK "主键"
        编号 payment_no "收款编号"
        引用 student_id FK "学生"
        选项 currency_code "币种"
        选项 pay_method_code "缴费方式"
        文本 channel_trade_no "第三方交易号"
        时间 paid_at "到账时间"
        选项 status_code "状态"
    }
    fee_payment_allocation["收款分配"] {
        主键 id PK "主键"
        引用 payment_id FK "收款"
        引用 bill_line_id FK "账单明细"
    }
    fee_refund["退费"] {
        主键 id PK "主键"
        编号 refund_no "退费编号"
        引用 payment_id FK "原收款"
        引用 bill_line_id FK "账单明细"
        引用 wf_instance_id FK "审批实例"
        时间 refunded_at "退款时间"
        选项 status_code "状态"
    }
    edu_academic_year["学年（其他领域）"]
    edu_major["专业（其他领域）"]
    edu_student["学生（在校身份）（其他领域）"]
    edu_term["学期（其他领域）"]
    wf_instance["流程实例（其他领域）"]
    fee_item ||--o{ fee_standard : "收费项目"
    edu_major |o--o{ fee_standard : "适用专业"
    edu_student ||--o{ fee_bill : "学生"
    edu_term |o--o{ fee_bill : "学期"
    edu_academic_year |o--o{ fee_bill : "学年"
    fee_bill ||--o{ fee_bill_line : "账单"
    fee_item ||--o{ fee_bill_line : "收费项目"
    fee_standard |o--o{ fee_bill_line : "收费标准"
    fee_bill_line ||--o{ fee_waiver : "账单明细"
    wf_instance |o--o{ fee_waiver : "审批实例"
    edu_student ||--o{ fee_payment : "学生"
    fee_payment ||--o{ fee_payment_allocation : "收款"
    fee_bill_line ||--o{ fee_payment_allocation : "账单明细"
    fee_payment ||--o{ fee_refund : "原收款"
    fee_bill_line ||--o{ fee_refund : "账单明细"
    wf_instance |o--o{ fee_refund : "审批实例"
```

<a id="t-fee_item"></a>

### 收费项目　`fee_item`

**一行代表**：一个收费项目　·　**分类**：维度　·　**位置**：`t_edu.fee_item`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 项目编号 | `item_no` | 编号 | 是 |  |
| 项目名称 | `item_name` | 文本 | 是 |  |
| 项目类型 | `item_type_code` | 选项：[收费项目类型](#d-fee_item_type) | 是 |  |
| 是否可退 | `is_refundable` | 是 / 否 | 是 |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（项目编号）

<a id="t-fee_standard"></a>

### 收费标准　`fee_standard`

调整标准不影响已生成账单（账单保存金额快照）。

**一行代表**：一个收费项目在某适用范围内一段有效期的金额　·　**分类**：实体　·　**位置**：`t_edu.fee_standard`　·　**默认时间字段**：`valid_from`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 收费项目 | `fee_item_id` | 引用：[收费项目](#t-fee_item) | 是 |  |
| 适用专业 | `major_id` | 引用：[专业](#t-edu_major) |  | 空表示全部 |
| 适用届 | `cohort` | 整数 |  |  |
| 适用年级 | `grade_level` | 整数 |  |  |
| 适用学习形式 | `study_mode_code` | 选项：[学习形式](#d-edu_study_mode) |  |  |
| 金额 | `amount` | 金额 | 是 |  |
| 币种 | `currency_code` | 选项：[币种](#d-md_currency) | 是 |  |
| 计费周期 | `billing_cycle_code` | 选项：[计费周期](#d-fee_billing_cycle) | 是 |  |
| 生效日期 | `valid_from` | 日期 | 是 |  |
| 失效日期 | `valid_to` | 日期 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

- 规则：同一适用范围内有效期不重叠

<a id="t-fee_bill"></a>

### 账单　`fee_bill`

应收、实收、欠费按账单的计费周期统计，而不是按收款日期（R-FEE-05）。状态由明细金额自动推导。

**一行代表**：一名学生在一个计费周期的账单　·　**分类**：事实　·　**位置**：`t_edu.fee_bill`　·　**默认时间字段**：`bill_date`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 账单号 | `bill_no` | 编号 | 是 |  |
| 学生 | `student_id` | 引用：[学生（在校身份）](#t-edu_student) | 是 |  |
| 学期 | `term_id` | 引用：[学期](#t-edu_term) |  | 按学期计费时 |
| 学年 | `academic_year_id` | 引用：[学年](#t-edu_academic_year) |  | 按学年计费时 |
| 出账日期 | `bill_date` | 日期 | 是 |  |
| 应缴日期 | `due_date` | 日期 |  |  |
| 应收金额 | `total_amount` | 金额 | 是 |  |
| 减免金额 | `waived_amount` | 金额 | 是 |  |
| 已收金额 | `paid_amount` | 金额 | 是 |  |
| 币种 | `currency_code` | 选项：[币种](#d-md_currency) | 是 |  |
| 账单状态 | `status_code` | 选项：[账单状态](#d-fee_bill_status) | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（账单号）

<a id="t-fee_bill_line"></a>

### 账单明细　`fee_bill_line`

**一行代表**：账单中的一个收费项目　·　**分类**：事实　·　**位置**：`t_edu.fee_bill_line`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 账单 | `bill_id` | 引用：[账单](#t-fee_bill) | 是 |  |
| 行号 | `line_no` | 整数 | 是 |  |
| 收费项目 | `fee_item_id` | 引用：[收费项目](#t-fee_item) | 是 |  |
| 收费标准 | `fee_standard_id` | 引用：[收费标准](#t-fee_standard) |  |  |
| 应收金额 | `amount_snapshot` | 金额 | 是 | 快照：保存当时的值，不随来源变化；生成账单时的标准金额 |
| 减免金额 | `waived_amount` | 金额 | 是 |  |
| 已收金额 | `paid_amount` | 金额 | 是 | 收款分配之和减退费 |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（账单、行号）

<a id="t-fee_waiver"></a>

### 减免　`fee_waiver`

**一行代表**：对一条账单明细的一次减免　·　**分类**：事实　·　**位置**：`t_edu.fee_waiver`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 减免编号 | `waiver_no` | 编号 | 是 |  |
| 账单明细 | `bill_line_id` | 引用：[账单明细](#t-fee_bill_line) | 是 |  |
| 减免类型 | `waiver_type_code` | 选项：[减免类型](#d-fee_waiver_type) | 是 |  |
| 减免金额 | `amount` | 金额 | 是 |  |
| 原因 | `reason` | 长文本 |  | 敏感：个人 |
| 审批实例 | `wf_instance_id` | 引用：[流程实例](#t-wf_instance) |  |  |
| 审批状态 | `status_code` | 选项：[审批状态](#d-fee_approval_status) | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（减免编号）

<a id="t-fee_payment"></a>

### 收款　`fee_payment`

**一行代表**：一笔收款　·　**分类**：事实　·　**位置**：`t_edu.fee_payment`　·　**默认时间字段**：`paid_at`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 收款编号 | `payment_no` | 编号 | 是 |  |
| 学生 | `student_id` | 引用：[学生（在校身份）](#t-edu_student) | 是 |  |
| 缴费人 | `payer_name` | 文本 |  | 敏感：个人 |
| 收款金额 | `amount` | 金额 | 是 |  |
| 币种 | `currency_code` | 选项：[币种](#d-md_currency) | 是 |  |
| 缴费方式 | `pay_method_code` | 选项：[缴费方式](#d-fee_pay_method) | 是 |  |
| 第三方交易号 | `channel_trade_no` | 文本 |  | 防止重复入账 |
| 到账时间 | `paid_at` | 日期时间 | 是 |  |
| 状态 | `status_code` | 选项：[收款状态](#d-fee_payment_status) | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（收款编号）；（第三方交易号）

<a id="t-fee_payment_allocation"></a>

### 收款分配　`fee_payment_allocation`

**一行代表**：一笔收款分配到一条账单明细的金额　·　**分类**：桥接　·　**位置**：`t_edu.fee_payment_allocation`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 收款 | `payment_id` | 引用：[收款](#t-fee_payment) | 是 |  |
| 账单明细 | `bill_line_id` | 引用：[账单明细](#t-fee_bill_line) | 是 |  |
| 分配金额 | `amount` | 金额 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

<a id="t-fee_refund"></a>

### 退费　`fee_refund`

**一行代表**：一笔退费　·　**分类**：事实　·　**位置**：`t_edu.fee_refund`　·　**默认时间字段**：`refunded_at`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 退费编号 | `refund_no` | 编号 | 是 |  |
| 原收款 | `payment_id` | 引用：[收款](#t-fee_payment) | 是 |  |
| 账单明细 | `bill_line_id` | 引用：[账单明细](#t-fee_bill_line) | 是 |  |
| 退费金额 | `amount` | 金额 | 是 |  |
| 原因 | `reason` | 长文本 |  | 敏感：个人 |
| 审批实例 | `wf_instance_id` | 引用：[流程实例](#t-wf_instance) |  |  |
| 退款时间 | `refunded_at` | 日期时间 |  |  |
| 状态 | `status_code` | 选项：[退费状态](#d-fee_refund_status) | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（退费编号）

<a id="dom-inventory"></a>

## 17. 物资与库存

物料主数据、供应商、仓库、统一库存（余额 + 流水）、统一库存单据。

```mermaid
erDiagram
    md_item_category["物料分类"] {
        主键 id PK "主键"
        文本 category_name "分类名称"
        引用 parent_id FK "上级分类"
    }
    md_item["物料"] {
        主键 id PK "主键"
        编号 item_no "物料编号"
        引用 category_id FK "物料分类"
        选项 unit_code "基本单位"
        选项 sub_unit_code "辅助单位"
        引用 default_supplier_id FK "默认供应商"
    }
    md_supplier_category["供应商分类"] {
        主键 id PK "主键"
        文本 category_name "分类名称"
    }
    md_supplier["供应商"] {
        主键 id PK "主键"
        编号 supplier_no "供应商编号"
        引用 party_id FK "主体"
        引用 category_id FK "分类"
        选项 settlement_method_code "结算方式"
        选项 settlement_cycle_code "结算周期"
    }
    md_supplier_bank_account["供应商收款账户"] {
        主键 id PK "主键"
        引用 supplier_id FK "供应商"
    }
    inv_warehouse["仓库"] {
        主键 id PK "主键"
        编号 warehouse_no "仓库编号"
        选项 warehouse_type_code "仓库类型"
    }
    inv_item_warehouse_setting["物料仓库设置"] {
        主键 id PK "主键"
        引用 item_id FK "物料"
        引用 warehouse_id FK "仓库"
    }
    inv_lot["批次"] {
        主键 id PK "主键"
        引用 item_id FK "物料"
        引用 supplier_id FK "供应商"
    }
    inv_stock_balance["库存余额"] {
        主键 id PK "主键"
        引用 item_id FK "物料"
        引用 warehouse_id FK "仓库"
        引用 lot_id FK "批次"
        选项 stock_status_code "库存状态"
        引用 owner_party_id FK "库存所有者"
    }
    inv_stock_transaction["库存流水"] {
        主键 id PK "主键"
        编号 transaction_no "流水号"
        选项 transaction_type_code "流水方向"
        引用 item_id FK "物料"
        引用 from_warehouse_id FK "来源仓库"
        引用 to_warehouse_id FK "目标仓库"
        引用 lot_id FK "批次"
        选项 from_stock_status_code "来源库存状态"
        选项 to_stock_status_code "目标库存状态"
        引用 stock_order_id FK "库存单据"
        引用 stock_order_line_id FK "单据明细"
        时间 occurred_at "业务发生时间"
    }
    inv_stock_order_type["库存单据类型"] {
        主键 id PK "主键"
        编号 type_no "类型编号"
        选项 direction_code "方向"
        选项 default_from_status_code "默认来源库存状态"
        选项 default_to_status_code "默认目标库存状态"
        引用 wf_definition_id FK "审批流程"
    }
    inv_stock_order["库存单据"] {
        主键 id PK "主键"
        编号 order_no "单号"
        引用 order_type_id FK "单据类型"
        选项 status_code "单据状态"
        日期 business_date "业务日期"
        引用 from_warehouse_id FK "默认来源仓库"
        引用 to_warehouse_id FK "默认目标仓库"
        引用 counterparty_party_id FK "往来方"
        引用 department_id FK "领用部门"
        选项 handling_method_code "报损处理方式"
        选项 source_doc_type_code "上游单据类型"
        引用 reversal_of_order_id FK "冲销的原单据"
        选项 currency_code "币种"
        引用 wf_instance_id FK "审批实例"
        引用 confirmed_by FK "确认人"
        引用 voided_by FK "作废人"
    }
    inv_stock_order_line["库存单据明细"] {
        主键 id PK "主键"
        引用 stock_order_id FK "库存单据"
        引用 item_id FK "物料"
        引用 lot_id FK "批次"
        引用 from_warehouse_id FK "来源仓库"
        引用 to_warehouse_id FK "目标仓库"
        选项 from_stock_status_code "来源库存状态"
        选项 to_stock_status_code "目标库存状态"
        选项 unit_code "单位"
        引用 source_line_id FK "关联明细"
    }
    inv_material_requisition["物资领用申请"] {
        主键 id PK "主键"
        编号 request_no "申请单号"
        引用 warehouse_id FK "发放仓库"
        引用 applicant_user_id FK "申请人"
        引用 department_id FK "申请部门"
        选项 status_code "申请状态"
        引用 approved_by FK "审批人"
        引用 rejected_by FK "驳回人"
        引用 issued_by FK "发放人"
        引用 stock_order_id FK "发放出库单"
    }
    inv_material_requisition_line["物资领用申请明细"] {
        主键 id PK "主键"
        引用 requisition_id FK "领用申请"
        引用 item_id FK "物料"
        选项 unit_code_snapshot "计量单位"
    }
    inv_material_requisition_event["物资领用操作记录"] {
        主键 id PK "主键"
        引用 requisition_id FK "领用申请"
        选项 event_type_code "操作类型"
        选项 from_status_code "操作前状态"
        选项 to_status_code "操作后状态"
        引用 operator_user_id FK "操作人"
    }
    md_party["主体（其他领域）"]
    sys_department["部门（其他领域）"]
    sys_user["租户内用户（其他领域）"]
    wf_definition["流程定义（其他领域）"]
    wf_instance["流程实例（其他领域）"]
    md_item_category |o--o{ md_item_category : "上级分类"
    md_item_category |o--o{ md_item : "物料分类"
    md_supplier |o--o{ md_item : "默认供应商"
    md_party ||--o{ md_supplier : "主体"
    md_supplier_category |o--o{ md_supplier : "分类"
    md_supplier ||--o{ md_supplier_bank_account : "供应商"
    md_item ||--o{ inv_item_warehouse_setting : "物料"
    inv_warehouse ||--o{ inv_item_warehouse_setting : "仓库"
    md_item ||--o{ inv_lot : "物料"
    md_supplier |o--o{ inv_lot : "供应商"
    md_item ||--o{ inv_stock_balance : "物料"
    inv_warehouse ||--o{ inv_stock_balance : "仓库"
    inv_lot |o--o{ inv_stock_balance : "批次"
    md_party |o--o{ inv_stock_balance : "库存所有者"
    md_item ||--o{ inv_stock_transaction : "物料"
    inv_warehouse |o--o{ inv_stock_transaction : "来源仓库"
    inv_warehouse |o--o{ inv_stock_transaction : "目标仓库"
    inv_lot |o--o{ inv_stock_transaction : "批次"
    inv_stock_order ||--o{ inv_stock_transaction : "库存单据"
    inv_stock_order_line ||--o{ inv_stock_transaction : "单据明细"
    wf_definition |o--o{ inv_stock_order_type : "审批流程"
    inv_stock_order_type ||--o{ inv_stock_order : "单据类型"
    inv_warehouse |o--o{ inv_stock_order : "默认来源仓库"
    inv_warehouse |o--o{ inv_stock_order : "默认目标仓库"
    md_party |o--o{ inv_stock_order : "往来方"
    sys_department |o--o{ inv_stock_order : "领用部门"
    inv_stock_order |o--o{ inv_stock_order : "冲销的原单据"
    wf_instance |o--o{ inv_stock_order : "审批实例"
    sys_user |o--o{ inv_stock_order : "确认人"
    sys_user |o--o{ inv_stock_order : "作废人"
    inv_stock_order ||--o{ inv_stock_order_line : "库存单据"
    md_item ||--o{ inv_stock_order_line : "物料"
    inv_lot |o--o{ inv_stock_order_line : "批次"
    inv_warehouse |o--o{ inv_stock_order_line : "来源仓库"
    inv_warehouse |o--o{ inv_stock_order_line : "目标仓库"
    inv_stock_order_line |o--o{ inv_stock_order_line : "关联明细"
    inv_warehouse ||--o{ inv_material_requisition : "发放仓库"
    sys_user ||--o{ inv_material_requisition : "申请人"
    sys_department |o--o{ inv_material_requisition : "申请部门"
    sys_user |o--o{ inv_material_requisition : "审批人"
    sys_user |o--o{ inv_material_requisition : "驳回人"
    sys_user |o--o{ inv_material_requisition : "发放人"
    inv_stock_order |o--o{ inv_material_requisition : "发放出库单"
    inv_material_requisition ||--o{ inv_material_requisition_line : "领用申请"
    md_item ||--o{ inv_material_requisition_line : "物料"
    inv_material_requisition ||--o{ inv_material_requisition_event : "领用申请"
    sys_user ||--o{ inv_material_requisition_event : "操作人"
```

<a id="t-md_item_category"></a>

### 物料分类　`md_item_category`

**一行代表**：一个物料分类　·　**分类**：维度　·　**位置**：`t_edu.md_item_category`　·　**软删除**：是　·　**来自现有表**：`inventory_product_categories`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 分类名称 | `category_name` | 文本 | 是 |  |
| 上级分类 | `parent_id` | 引用：[物料分类](#t-md_item_category) |  |  |
| 说明 | `description` | 长文本 |  |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（分类名称）

<a id="t-md_item"></a>

### 物料　`md_item`

唯一的物料主数据；库存数量不在这里，在库存余额。

**一行代表**：一种物料（办公用品、耗材、教具、设备等）　·　**分类**：维度　·　**位置**：`t_edu.md_item`　·　**软删除**：是　·　**来自现有表**：`inventory_products + inventory_items（主数据部分）`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 物料编号 | `item_no` | 编号 | 是 |  |
| 物料名称 | `item_name` | 文本 | 是 |  |
| 物料分类 | `category_id` | 引用：[物料分类](#t-md_item_category) |  |  |
| 规格型号 | `specification` | 文本 |  |  |
| 基本单位 | `unit_code` | 选项：[计量单位](#d-md_unit) | 是 |  |
| 辅助单位 | `sub_unit_code` | 选项：[计量单位](#d-md_unit) |  |  |
| 参考单价 | `unit_price` | 金额 |  |  |
| 默认供应商 | `default_supplier_id` | 引用：[供应商](#t-md_supplier) |  |  |
| 是否批次管理 | `is_lot_controlled` | 是 / 否 | 是 |  |
| 保质期（天） | `shelf_life_days` | 整数 |  |  |
| 旧全局库存下限 | `min_quantity` | 数量 |  | 仅迁移兼容留存；当前预警使用 inv_item_warehouse_setting，不自动分配旧阈值到仓库 |
| 旧全局库存上限 | `max_quantity` | 数量 |  | 仅迁移兼容留存；当前预警使用 inv_item_warehouse_setting，不自动分配旧阈值到仓库 |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |
| 备注 | `remark` | 长文本 |  |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（物料编号）

<a id="t-md_supplier_category"></a>

### 供应商分类　`md_supplier_category`

**一行代表**：一个供应商分类　·　**分类**：维度　·　**位置**：`t_edu.md_supplier_category`　·　**软删除**：是　·　**来自现有表**：`supplier_categories`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 分类名称 | `category_name` | 文本 | 是 |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（分类名称）

<a id="t-md_supplier"></a>

### 供应商　`md_supplier`

名称和主体类型取自 md_party；机构身份信息取自 md_organization。

**一行代表**：一个供应商角色　·　**分类**：实体　·　**位置**：`t_edu.md_supplier`　·　**软删除**：是　·　**来自现有表**：`suppliers`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 供应商编号 | `supplier_no` | 编号 | 是 |  |
| 主体 | `party_id` | 引用：[主体](#t-md_party) | 是 | 供应商是主体的角色 |
| 分类 | `category_id` | 引用：[供应商分类](#t-md_supplier_category) |  |  |
| 联系人 | `contact_name` | 文本 |  | 敏感：个人 |
| 联系电话 | `contact_phone` | 文本 |  | 敏感：个人 |
| 结算方式 | `settlement_method_code` | 选项：[结算方式](#d-md_settlement_method) |  |  |
| 结算周期 | `settlement_cycle_code` | 选项：[结算周期](#d-md_settlement_cycle) |  |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（供应商编号）；（主体）

<a id="t-md_supplier_bank_account"></a>

### 供应商收款账户　`md_supplier_bank_account`

商业机密，单独授权，加密存储。

**一行代表**：一个供应商的一个收款账户　·　**分类**：实体　·　**位置**：`t_edu.md_supplier_bank_account`　·　**软删除**：是　·　**来自现有表**：`suppliers（收款字段）`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 供应商 | `supplier_id` | 引用：[供应商](#t-md_supplier) | 是 |  |
| 户名 | `account_name` | 文本 | 是 | 敏感：机密 |
| 账号（密文） | `account_no_encrypted` | 长文本 | 是 | 敏感：机密 |
| 账号（脱敏） | `account_no_masked` | 文本 |  | 敏感：机密 |
| 开户行 | `bank_name` | 文本 |  | 敏感：机密 |
| 是否主要账户 | `is_primary` | 是 / 否 | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

<a id="t-inv_warehouse"></a>

### 仓库　`inv_warehouse`

**一行代表**：一个仓库　·　**分类**：维度　·　**位置**：`t_edu.inv_warehouse`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 仓库编号 | `warehouse_no` | 编号 | 是 |  |
| 仓库名称 | `warehouse_name` | 文本 | 是 |  |
| 仓库类型 | `warehouse_type_code` | 选项：[仓库类型](#d-inv_warehouse_type) | 是 |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、仓库编号）

<a id="t-inv_item_warehouse_setting"></a>

### 物料仓库设置　`inv_item_warehouse_setting`

阈值按物料 × 仓库独立配置；缺少设置表示尚未配置预警。

**一行代表**：一种物料在一个仓库的安全库存阈值　·　**分类**：桥接　·　**位置**：`t_edu.inv_item_warehouse_setting`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 物料 | `item_id` | 引用：[物料](#t-md_item) | 是 |  |
| 仓库 | `warehouse_id` | 引用：[仓库](#t-inv_warehouse) | 是 |  |
| 安全库存下限 | `min_quantity` | 数量 | 是 | 可用库存小于或等于该值时预警 |
| 补货目标及库存上限 | `max_quantity` | 数量 | 是 | 必须大于安全库存下限 |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（物料、仓库）

<a id="t-inv_lot"></a>

### 批次　`inv_lot`

**一行代表**：一种物料的一个批次　·　**分类**：实体　·　**位置**：`t_edu.inv_lot`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 物料 | `item_id` | 引用：[物料](#t-md_item) | 是 |  |
| 批次号 | `lot_no` | 编号 | 是 | 物料内唯一 |
| 生产日期 | `production_date` | 日期 |  |  |
| 有效期至 | `expiry_date` | 日期 |  |  |
| 供应商 | `supplier_id` | 引用：[供应商](#t-md_supplier) |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（物料、批次号）

<a id="t-inv_stock_balance"></a>

### 库存余额　`inv_stock_balance`

当前状态，只能由库存流水驱动更新；不能与流水直接相加。历史时点库存由流水回推。

**一行代表**：一种物料在一个仓库、批次、库存状态下的当前余额　·　**分类**：事实　·　**位置**：`t_edu.inv_stock_balance`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 物料 | `item_id` | 引用：[物料](#t-md_item) | 是 |  |
| 仓库 | `warehouse_id` | 引用：[仓库](#t-inv_warehouse) | 是 |  |
| 批次 | `lot_id` | 引用：[批次](#t-inv_lot) |  |  |
| 库存状态 | `stock_status_code` | 选项：[库存状态](#d-inv_stock_status) | 是 |  |
| 库存所有者 | `owner_party_id` | 引用：[主体](#t-md_party) |  | 空表示自有 |
| 账面数量 | `quantity` | 数量 | 是 |  |
| 预留数量 | `reserved_quantity` | 数量 | 是 |  |
| 版本号 | `version_no` | 整数 | 是 | 乐观锁 |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（物料、仓库、批次、库存状态、库存所有者）

<a id="t-inv_stock_transaction"></a>

### 库存流水　`inv_stock_transaction`

只由库存单据确认时生成，只追加不修改。

**一行代表**：一次库存变化　·　**分类**：事实　·　**位置**：`t_edu.inv_stock_transaction`　·　**默认时间字段**：`occurred_at`　·　**来自现有表**：`inventory_stock_movements`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 流水号 | `transaction_no` | 编号 | 是 |  |
| 流水方向 | `transaction_type_code` | 选项：[库存流水方向](#d-inv_transaction_type) | 是 |  |
| 物料 | `item_id` | 引用：[物料](#t-md_item) | 是 |  |
| 来源仓库 | `from_warehouse_id` | 引用：[仓库](#t-inv_warehouse) |  | 入库为空 |
| 目标仓库 | `to_warehouse_id` | 引用：[仓库](#t-inv_warehouse) |  | 出库为空 |
| 批次 | `lot_id` | 引用：[批次](#t-inv_lot) |  |  |
| 来源库存状态 | `from_stock_status_code` | 选项：[库存状态](#d-inv_stock_status) |  |  |
| 目标库存状态 | `to_stock_status_code` | 选项：[库存状态](#d-inv_stock_status) |  |  |
| 数量 | `quantity` | 数量 | 是 | 正数 |
| 库存单据 | `stock_order_id` | 引用：[库存单据](#t-inv_stock_order) | 是 |  |
| 单据明细 | `stock_order_line_id` | 引用：[库存单据明细](#t-inv_stock_order_line) | 是 |  |
| 业务发生时间 | `occurred_at` | 日期时间 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`flex_form`

**不能重复**：（流水号）

<a id="t-inv_stock_order_type"></a>

### 库存单据类型　`inv_stock_order_type`

类型是租户可配置的数据；代码按 `direction_code` 等属性记账。

**一行代表**：一种库存单据类型（如采购入库、领用出库、调拨、借出）　·　**分类**：维度　·　**位置**：`t_edu.inv_stock_order_type`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 类型编号 | `type_no` | 编号 | 是 |  |
| 类型名称 | `type_name` | 文本 | 是 |  |
| 方向 | `direction_code` | 选项：[库存方向](#d-inv_stock_direction) | 是 |  |
| 默认来源库存状态 | `default_from_status_code` | 选项：[库存状态](#d-inv_stock_status) |  |  |
| 默认目标库存状态 | `default_to_status_code` | 选项：[库存状态](#d-inv_stock_status) |  |  |
| 是否需要审批 | `is_approval_required` | 是 / 否 | 是 |  |
| 审批流程 | `wf_definition_id` | 引用：[流程定义](#t-wf_definition) |  |  |
| 必填字段配置 | `required_field_config` | 结构化数据 |  |  |
| 是否允许负库存 | `is_negative_allowed` | 是 / 否 | 是 |  |
| 是否内置 | `is_builtin` | 是 / 否 | 是 |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |
| 排序 | `sort_no` | 整数 |  |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（类型编号）

<a id="t-inv_stock_order"></a>

### 库存单据　`inv_stock_order`

所有改变库存的动作都用这一张单据，按类型区分；确认（记账）后不可修改，更正只能冲销。

**一行代表**：一张库存单据（入库、出库、调拨、借出、归还、报损、盘点调整等）　·　**分类**：事实　·　**位置**：`t_edu.inv_stock_order`　·　**默认时间字段**：`business_date`　·　**来自现有表**：`inventory_inbound/outbound/transfer/lend/damage_orders`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 单号 | `order_no` | 编号 | 是 |  |
| 单据类型 | `order_type_id` | 引用：[库存单据类型](#t-inv_stock_order_type) | 是 |  |
| 单据状态 | `status_code` | 选项：[库存单据状态](#d-inv_stock_order_status) | 是 |  |
| 业务日期 | `business_date` | 日期 | 是 |  |
| 默认来源仓库 | `from_warehouse_id` | 引用：[仓库](#t-inv_warehouse) |  |  |
| 默认目标仓库 | `to_warehouse_id` | 引用：[仓库](#t-inv_warehouse) |  |  |
| 往来方 | `counterparty_party_id` | 引用：[主体](#t-md_party) |  | 供应商、领用人、借用人 |
| 往来方名称 | `counterparty_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 领用部门 | `department_id` | 引用：[部门](#t-sys_department) |  |  |
| 用途 | `purpose` | 长文本 |  |  |
| 原因 | `reason` | 长文本 |  |  |
| 报损处理方式 | `handling_method_code` | 选项：[报损处理方式](#d-inv_handling_method) |  |  |
| 预计归还日期 | `expected_return_date` | 日期 |  |  |
| 上游单据类型 | `source_doc_type_code` | 选项：[上游业务单据类型](#d-inv_source_doc_type) |  |  |
| 上游单据 | `source_doc_id` | 标识 |  | 多态引用：采购订单、领用申请、借用申请、生产工单 |
| 冲销的原单据 | `reversal_of_order_id` | 引用：[库存单据](#t-inv_stock_order) |  |  |
| 金额合计 | `total_amount` | 金额 |  |  |
| 币种 | `currency_code` | 选项：[币种](#d-md_currency) |  |  |
| 审批实例 | `wf_instance_id` | 引用：[流程实例](#t-wf_instance) |  |  |
| 确认（记账）时间 | `confirmed_at` | 日期时间 |  |  |
| 确认人 | `confirmed_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 作废时间 | `voided_at` | 日期时间 |  |  |
| 作废人 | `voided_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 作废原因 | `void_reason` | 长文本 |  |  |
| 备注 | `remark` | 长文本 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（单号）

<a id="t-inv_stock_order_line"></a>

### 库存单据明细　`inv_stock_order_line`

**一行代表**：单据中的一个物料行　·　**分类**：事实　·　**位置**：`t_edu.inv_stock_order_line`　·　**来自现有表**：`inventory_*_lines`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 库存单据 | `stock_order_id` | 引用：[库存单据](#t-inv_stock_order) | 是 |  |
| 行号 | `line_no` | 整数 | 是 |  |
| 物料 | `item_id` | 引用：[物料](#t-md_item) | 是 |  |
| 批次 | `lot_id` | 引用：[批次](#t-inv_lot) |  |  |
| 来源仓库 | `from_warehouse_id` | 引用：[仓库](#t-inv_warehouse) |  | 为空时取单据默认值 |
| 目标仓库 | `to_warehouse_id` | 引用：[仓库](#t-inv_warehouse) |  | 为空时取单据默认值 |
| 来源库存状态 | `from_stock_status_code` | 选项：[库存状态](#d-inv_stock_status) |  | 为空时取类型默认值 |
| 目标库存状态 | `to_stock_status_code` | 选项：[库存状态](#d-inv_stock_status) |  | 为空时取类型默认值 |
| 数量 | `quantity` | 数量 | 是 | 正数 |
| 单位 | `unit_code` | 选项：[计量单位](#d-md_unit) | 是 |  |
| 单价 | `unit_price` | 金额 |  |  |
| 金额 | `amount` | 金额 |  |  |
| 关联明细 | `source_line_id` | 引用：[库存单据明细](#t-inv_stock_order_line) |  | 归还行引用借出行、冲销行引用原行 |
| 实盘数量 | `counted_quantity` | 数量 |  | 盘点调整 |
| 备注 | `remark` | 长文本 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（库存单据、行号）

<a id="t-inv_material_requisition"></a>

### 物资领用申请　`inv_material_requisition`

同一提交批次可拆成总仓库、食堂仓库两张申请；每张申请只对应一个发放仓库。

**一行代表**：一次提交按仓库拆分后的一张领用申请　·　**分类**：事实　·　**位置**：`t_edu.inv_material_requisition`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 申请单号 | `request_no` | 编号 | 是 |  |
| 提交批次号 | `submission_batch_no` | 编号 | 是 | 同一次混合物料申请拆分出的申请共用 |
| 发放仓库 | `warehouse_id` | 引用：[仓库](#t-inv_warehouse) | 是 |  |
| 申请人 | `applicant_user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 申请人姓名 | `applicant_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化；敏感：个人 |
| 申请部门 | `department_id` | 引用：[部门](#t-sys_department) |  |  |
| 申请部门名称 | `department_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 领用用途 | `purpose` | 长文本 | 是 |  |
| 申请状态 | `status_code` | 选项：[物资领用申请状态](#d-inv_requisition_status) | 是 |  |
| 审批意见 | `approval_note` | 长文本 |  |  |
| 审批人 | `approved_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 审批人姓名 | `approved_by_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化；敏感：个人 |
| 审批通过时间 | `approved_at` | 日期时间 |  |  |
| 驳回人 | `rejected_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 驳回人姓名 | `rejected_by_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化；敏感：个人 |
| 驳回时间 | `rejected_at` | 日期时间 |  |  |
| 撤回时间 | `withdrawn_at` | 日期时间 |  |  |
| 发放人 | `issued_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 发放人姓名 | `issued_by_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化；敏感：个人 |
| 发放时间 | `issued_at` | 日期时间 |  |  |
| 发放出库单 | `stock_order_id` | 引用：[库存单据](#t-inv_stock_order) |  |  |
| 版本号 | `version_no` | 整数 | 是 | 乐观锁 |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（申请单号）

<a id="t-inv_material_requisition_line"></a>

### 物资领用申请明细　`inv_material_requisition_line`

**一行代表**：领用申请中的一个物料行　·　**分类**：事实　·　**位置**：`t_edu.inv_material_requisition_line`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 领用申请 | `requisition_id` | 引用：[物资领用申请](#t-inv_material_requisition) | 是 |  |
| 行号 | `line_no` | 整数 | 是 |  |
| 物料 | `item_id` | 引用：[物料](#t-md_item) | 是 |  |
| 物料编号 | `item_no_snapshot` | 编号 |  | 快照：保存当时的值，不随来源变化 |
| 物料名称 | `item_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 规格型号 | `specification_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 计量单位 | `unit_code_snapshot` | 选项：[计量单位](#d-md_unit) | 是 | 快照：保存当时的值，不随来源变化 |
| 申请数量 | `quantity` | 数量 | 是 | 正数 |

通用字段：`id`、`org_id`、`created_at`、`created_by`

**不能重复**：（领用申请、行号）

<a id="t-inv_material_requisition_event"></a>

### 物资领用操作记录　`inv_material_requisition_event`

只追加，不提供修改和删除接口。

**一行代表**：领用申请的一次状态操作　·　**分类**：日志　·　**位置**：`t_edu.inv_material_requisition_event`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 领用申请 | `requisition_id` | 引用：[物资领用申请](#t-inv_material_requisition) | 是 |  |
| 操作类型 | `event_type_code` | 选项：[物资领用操作类型](#d-inv_requisition_event_type) | 是 |  |
| 操作前状态 | `from_status_code` | 选项：[物资领用申请状态](#d-inv_requisition_status) |  |  |
| 操作后状态 | `to_status_code` | 选项：[物资领用申请状态](#d-inv_requisition_status) | 是 |  |
| 操作说明 | `note` | 长文本 |  |  |
| 操作人 | `operator_user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 操作人姓名 | `operator_name_snapshot` | 文本 | 是 | 快照：保存当时的值，不随来源变化；敏感：个人 |

通用字段：`id`、`org_id`、`created_at`、`created_by`

<a id="dom-asset"></a>

## 18. 资产与设备

设备维修、报废处置及其过程留痕。

```mermaid
erDiagram
    asset_location["资产位置"] {
        主键 id PK "主键"
        选项 location_type_code "位置类型"
        引用 parent_id FK "上级资产位置"
        引用 default_department_id FK "默认管理部门"
        引用 default_custodian_user_id FK "默认现场负责人"
    }
    asset_location_item["场所数量资产"] {
        主键 id PK "主键"
        引用 location_id FK "资产位置"
        引用 item_id FK "物料"
        选项 asset_type_code "资产类型"
        选项 unit_code_snapshot "单位快照"
        引用 department_id FK "责任部门"
        引用 custodian_user_id FK "保管人"
        选项 status_code "使用状态"
        选项 registration_status_code "登记确认状态"
        引用 registered_by FK "登记确认人"
        引用 voided_by FK "登记作废人"
    }
    asset_register["单件设备台账"] {
        主键 id PK "主键"
        引用 item_id FK "物料"
        选项 asset_type_code "资产类型"
        引用 location_id FK "当前资产位置"
        引用 department_id FK "责任部门"
        引用 custodian_user_id FK "保管人"
        选项 status_code "资产状态"
        选项 registration_status_code "登记确认状态"
        引用 registered_by FK "登记确认人"
        引用 voided_by FK "登记作废人"
    }
    asset_handover["资产交接单"] {
        主键 id PK "主键"
        选项 source_type_code "来源类型"
        引用 transferor_user_id FK "交出人"
        选项 status_code "交接状态"
        引用 submitted_by FK "提交人"
        引用 completed_by FK "完成人"
        引用 voided_by FK "作废人"
    }
    asset_handover_line["资产交接明细"] {
        主键 id PK "主键"
        引用 handover_id FK "资产交接单"
        引用 asset_register_id FK "单件设备"
        引用 location_item_id FK "场所数量资产"
        选项 unit_code_snapshot "单位快照"
        选项 disposition_code "处理方式"
        引用 from_location_id FK "原资产位置"
        引用 from_department_id FK "原责任部门"
        引用 from_custodian_user_id FK "原保管人"
        引用 to_location_id FK "目标资产位置"
        引用 to_department_id FK "目标责任部门"
        引用 to_custodian_user_id FK "目标保管人"
        选项 status_code "接收状态"
        引用 confirmed_by FK "确认接收人"
    }
    asset_change_event["资产变更事件"] {
        主键 id PK "主键"
        引用 asset_register_id FK "单件设备"
        引用 location_item_id FK "场所数量资产"
        选项 event_type_code "变更类型"
        引用 from_location_id FK "变更前资产位置"
        引用 to_location_id FK "变更后资产位置"
        引用 from_department_id FK "变更前责任部门"
        引用 to_department_id FK "变更后责任部门"
        引用 from_custodian_user_id FK "变更前保管人"
        引用 to_custodian_user_id FK "变更后保管人"
        选项 from_status_code "变更前状态"
        选项 to_status_code "变更后状态"
        选项 source_type_code "来源类型"
        引用 operator_user_id FK "操作人"
    }
    asset_disposal["设备报废处置"] {
        主键 id PK "主键"
        编号 disposal_no "报废处置单号"
        引用 asset_id FK "关联单件资产"
        选项 category_code "设备类别"
        选项 status_code "处置状态"
        选项 disposal_method_code "处置方式"
        引用 disposed_by FK "完成处置人"
        引用 voided_by FK "作废人"
    }
    md_item["物料（其他领域）"]
    sys_department["部门（其他领域）"]
    sys_user["租户内用户（其他领域）"]
    asset_location |o--o{ asset_location : "上级资产位置"
    sys_department |o--o{ asset_location : "默认管理部门"
    sys_user |o--o{ asset_location : "默认现场负责人"
    asset_location ||--o{ asset_location_item : "资产位置"
    md_item ||--o{ asset_location_item : "物料"
    sys_department |o--o{ asset_location_item : "责任部门"
    sys_user |o--o{ asset_location_item : "保管人"
    sys_user |o--o{ asset_location_item : "登记确认人"
    sys_user |o--o{ asset_location_item : "登记作废人"
    md_item ||--o{ asset_register : "物料"
    asset_location ||--o{ asset_register : "当前资产位置"
    sys_department |o--o{ asset_register : "责任部门"
    sys_user |o--o{ asset_register : "保管人"
    sys_user |o--o{ asset_register : "登记确认人"
    sys_user |o--o{ asset_register : "登记作废人"
    sys_user |o--o{ asset_handover : "交出人"
    sys_user |o--o{ asset_handover : "提交人"
    sys_user |o--o{ asset_handover : "完成人"
    sys_user |o--o{ asset_handover : "作废人"
    asset_handover ||--o{ asset_handover_line : "资产交接单"
    asset_register |o--o{ asset_handover_line : "单件设备"
    asset_location_item |o--o{ asset_handover_line : "场所数量资产"
    asset_location ||--o{ asset_handover_line : "原资产位置"
    sys_department |o--o{ asset_handover_line : "原责任部门"
    sys_user |o--o{ asset_handover_line : "原保管人"
    asset_location ||--o{ asset_handover_line : "目标资产位置"
    sys_department ||--o{ asset_handover_line : "目标责任部门"
    sys_user |o--o{ asset_handover_line : "目标保管人"
    sys_user |o--o{ asset_handover_line : "确认接收人"
    asset_register |o--o{ asset_change_event : "单件设备"
    asset_location_item |o--o{ asset_change_event : "场所数量资产"
    asset_location |o--o{ asset_change_event : "变更前资产位置"
    asset_location |o--o{ asset_change_event : "变更后资产位置"
    sys_department |o--o{ asset_change_event : "变更前责任部门"
    sys_department |o--o{ asset_change_event : "变更后责任部门"
    sys_user |o--o{ asset_change_event : "变更前保管人"
    sys_user |o--o{ asset_change_event : "变更后保管人"
    sys_user ||--o{ asset_change_event : "操作人"
    asset_register |o--o{ asset_disposal : "关联单件资产"
    sys_user |o--o{ asset_disposal : "完成处置人"
    sys_user |o--o{ asset_disposal : "作废人"
```

<a id="t-asset_location"></a>

### 资产位置　`asset_location`

资产专用位置树；独立于排课教室、住宿床位和仓库库位，避免不同业务生命周期相互覆盖。

**一行代表**：一个用于资产管理的校区、楼栋、房间或区域　·　**分类**：维度　·　**位置**：`t_edu.asset_location`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 资产位置编号 | `location_no` | 编号 | 是 |  |
| 资产位置名称 | `location_name` | 文本 | 是 |  |
| 位置类型 | `location_type_code` | 选项：[资产位置类型](#d-asset_location_type) | 是 |  |
| 上级资产位置 | `parent_id` | 引用：[资产位置](#t-asset_location) |  |  |
| 默认管理部门 | `default_department_id` | 引用：[部门](#t-sys_department) |  | 新登记资产未指定责任部门时使用 |
| 默认现场负责人 | `default_custodian_user_id` | 引用：[租户内用户](#t-sys_user) |  | 敏感：个人；新登记资产未指定保管人时使用；租户内用户 |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |
| 乐观锁版本号 | `version_no` | 整数 | 是 |  |
| 备注 | `remark` | 长文本 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、资产位置编号）

<a id="t-asset_location_item"></a>

### 场所数量资产　`asset_location_item`

桌、椅、床、柜等按位置和数量管理，不生成逐件资产卡；每次调整、调拨或移交写入资产变更事件。

**一行代表**：一种物品在一个资产位置的当前数量　·　**分类**：事实　·　**位置**：`t_edu.asset_location_item`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 资产位置 | `location_id` | 引用：[资产位置](#t-asset_location) | 是 |  |
| 物料 | `item_id` | 引用：[物料](#t-md_item) | 是 | 定义资产名称、规格和基本单位 |
| 资产类型 | `asset_type_code` | 选项：[资产类型](#d-asset_type) | 是 |  |
| 当前数量 | `quantity` | 数量 | 是 | 按物料基本单位计量；不得小于零 |
| 单位快照 | `unit_code_snapshot` | 选项：[计量单位](#d-md_unit) | 是 | 快照：保存当时的值，不随来源变化；保存建档时的物料基本单位 |
| 责任部门 | `department_id` | 引用：[部门](#t-sys_department) |  |  |
| 保管人 | `custodian_user_id` | 引用：[租户内用户](#t-sys_user) |  | 敏感：个人；租户内用户 |
| 使用状态 | `status_code` | 选项：[资产状态](#d-asset_status) | 是 |  |
| 登记确认状态 | `registration_status_code` | 选项：[资产登记确认状态](#d-asset_registration_status) | 是 | 确认后原始登记信息不可修改 |
| 登记确认时间 | `registered_at` | 日期时间 |  |  |
| 登记确认人 | `registered_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 登记作废时间 | `voided_at` | 日期时间 |  |  |
| 登记作废人 | `voided_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 登记作废原因 | `void_reason` | 长文本 |  |  |
| 乐观锁版本号 | `version_no` | 整数 | 是 |  |
| 备注 | `remark` | 长文本 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（资产位置、物料）

<a id="t-asset_register"></a>

### 单件设备台账　`asset_register`

适用于设备、器材等单件资产；数量恒为一，可关联维修工单和报废处置。

**一行代表**：一件需要独立编号和生命周期跟踪的资产　·　**分类**：实体　·　**位置**：`t_edu.asset_register`　·　**软删除**：是

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 资产编号 | `asset_no` | 编号 | 是 | 组织内有效记录唯一 |
| 物料 | `item_id` | 引用：[物料](#t-md_item) | 是 | 定义资产名称、规格和基本单位 |
| 资产类型 | `asset_type_code` | 选项：[资产类型](#d-asset_type) | 是 |  |
| 生产序列号 | `serial_no` | 编号 |  | 出厂编号 |
| 当前资产位置 | `location_id` | 引用：[资产位置](#t-asset_location) | 是 |  |
| 责任部门 | `department_id` | 引用：[部门](#t-sys_department) |  |  |
| 保管人 | `custodian_user_id` | 引用：[租户内用户](#t-sys_user) |  | 敏感：个人；租户内用户 |
| 资产状态 | `status_code` | 选项：[资产状态](#d-asset_status) | 是 |  |
| 购置日期 | `acquired_date` | 日期 |  |  |
| 购置原值 | `original_amount` | 金额 |  | 人民币元；一期仅记录，不计提折旧 |
| 登记确认状态 | `registration_status_code` | 选项：[资产登记确认状态](#d-asset_registration_status) | 是 | 确认后原始登记信息不可修改 |
| 登记确认时间 | `registered_at` | 日期时间 |  |  |
| 登记确认人 | `registered_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 登记作废时间 | `voided_at` | 日期时间 |  |  |
| 登记作废人 | `voided_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 登记作废原因 | `void_reason` | 长文本 |  |  |
| 乐观锁版本号 | `version_no` | 整数 | 是 |  |
| 备注 | `remark` | 长文本 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（所属组织、资产编号）

<a id="t-asset_handover"></a>

### 资产交接单　`asset_handover`

教师离职或人工发起的资产交接单；接任教师逐项接收，退回后勤的资产由后勤确认。

**一行代表**：一次固定资产责任关系交接　·　**分类**：事实　·　**位置**：`t_edu.asset_handover`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 交接单号 | `handover_no` | 编号 | 是 | 组织内唯一 |
| 来源类型 | `source_type_code` | 选项：[资产交接来源类型](#d-asset_handover_source_type) | 是 |  |
| 来源业务记录 | `source_id` | 标识 |  | 受控多态引用，不声明外键 |
| 交出人 | `transferor_user_id` | 引用：[租户内用户](#t-sys_user) |  |  |
| 交出人姓名快照 | `transferor_name_snapshot` | 文本 | 是 | 快照：保存当时的值，不随来源变化；敏感：个人 |
| 交接状态 | `status_code` | 选项：[资产交接单状态](#d-asset_handover_status) | 是 |  |
| 提交接收时间 | `submitted_at` | 日期时间 |  |  |
| 提交人 | `submitted_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 完成时间 | `completed_at` | 日期时间 |  |  |
| 完成人 | `completed_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 作废时间 | `voided_at` | 日期时间 |  |  |
| 作废人 | `voided_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 作废原因 | `void_reason` | 长文本 |  |  |
| 乐观锁版本号 | `version_no` | 整数 | 是 |  |
| 交接备注 | `remark` | 长文本 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（所属组织、交接单号）

<a id="t-asset_handover_line"></a>

### 资产交接明细　`asset_handover_line`

单件资产与场所数量资产二选一；保存交接发生时的责任关系与资产信息快照。

**一行代表**：资产交接单中的一个资产接收项　·　**分类**：事实　·　**位置**：`t_edu.asset_handover_line`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 资产交接单 | `handover_id` | 引用：[资产交接单](#t-asset_handover) | 是 |  |
| 单件设备 | `asset_register_id` | 引用：[单件设备台账](#t-asset_register) |  | 与场所数量资产二选一 |
| 场所数量资产 | `location_item_id` | 引用：[场所数量资产](#t-asset_location_item) |  | 与单件设备二选一 |
| 资产编号快照 | `asset_no_snapshot` | 编号 |  | 快照：保存当时的值，不随来源变化 |
| 资产名称快照 | `asset_name_snapshot` | 文本 | 是 | 快照：保存当时的值，不随来源变化 |
| 规格快照 | `specification_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 交接数量 | `quantity` | 数量 | 是 | 正数；单件资产恒为一 |
| 单位快照 | `unit_code_snapshot` | 选项：[计量单位](#d-md_unit) | 是 | 快照：保存当时的值，不随来源变化 |
| 处理方式 | `disposition_code` | 选项：[资产交接处理方式](#d-asset_handover_disposition) | 是 |  |
| 原资产位置 | `from_location_id` | 引用：[资产位置](#t-asset_location) | 是 |  |
| 原责任部门 | `from_department_id` | 引用：[部门](#t-sys_department) |  |  |
| 原保管人 | `from_custodian_user_id` | 引用：[租户内用户](#t-sys_user) |  | 敏感：个人 |
| 目标资产位置 | `to_location_id` | 引用：[资产位置](#t-asset_location) | 是 |  |
| 目标责任部门 | `to_department_id` | 引用：[部门](#t-sys_department) | 是 |  |
| 目标保管人 | `to_custodian_user_id` | 引用：[租户内用户](#t-sys_user) |  | 敏感：个人；移交接任教师时必填；退回后勤时为空 |
| 接收状态 | `status_code` | 选项：[资产交接明细状态](#d-asset_handover_line_status) | 是 |  |
| 拒收原因 | `rejection_reason` | 长文本 |  |  |
| 确认接收时间 | `confirmed_at` | 日期时间 |  |  |
| 确认接收人 | `confirmed_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 显示顺序 | `sort_no` | 整数 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

<a id="t-asset_change_event"></a>

### 资产变更事件　`asset_change_event`

只追加、不修改和删除；单件设备与场所数量资产二选一。来源业务记录使用受控多态引用。

**一行代表**：一次资产数量、地点、责任人或状态变化　·　**分类**：事实　·　**位置**：`t_edu.asset_change_event`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 单件设备 | `asset_register_id` | 引用：[单件设备台账](#t-asset_register) |  | 与场所数量资产二选一 |
| 场所数量资产 | `location_item_id` | 引用：[场所数量资产](#t-asset_location_item) |  | 与单件设备二选一 |
| 变更类型 | `event_type_code` | 选项：[资产变更类型](#d-asset_change_event_type) | 是 |  |
| 变更前数量 | `quantity_before` | 数量 |  | 单件设备为空 |
| 变更后数量 | `quantity_after` | 数量 |  | 单件设备为空 |
| 变更前资产位置 | `from_location_id` | 引用：[资产位置](#t-asset_location) |  |  |
| 变更后资产位置 | `to_location_id` | 引用：[资产位置](#t-asset_location) |  |  |
| 变更前责任部门 | `from_department_id` | 引用：[部门](#t-sys_department) |  |  |
| 变更后责任部门 | `to_department_id` | 引用：[部门](#t-sys_department) |  |  |
| 变更前保管人 | `from_custodian_user_id` | 引用：[租户内用户](#t-sys_user) |  | 敏感：个人 |
| 变更后保管人 | `to_custodian_user_id` | 引用：[租户内用户](#t-sys_user) |  | 敏感：个人 |
| 变更前状态 | `from_status_code` | 选项：[资产状态](#d-asset_status) |  |  |
| 变更后状态 | `to_status_code` | 选项：[资产状态](#d-asset_status) |  |  |
| 来源类型 | `source_type_code` | 选项：[资产变更来源类型](#d-asset_change_source_type) | 是 |  |
| 来源业务记录 | `source_id` | 标识 |  | 维修或报废等跨模块多态引用，不声明外键；由服务校验 |
| 变更原因 | `note` | 长文本 | 是 |  |
| 操作人 | `operator_user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 操作人姓名快照 | `operator_name_snapshot` | 文本 | 是 | 快照：保存当时的值，不随来源变化；敏感：个人 |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`flex_form`

<a id="t-asset_disposal"></a>

### 设备报废处置　`asset_disposal`

支持维修工单转入和后勤直接登记；附件通过统一文件服务关联。

**一行代表**：一台设备的一次报废处置过程　·　**分类**：事实　·　**位置**：`t_edu.asset_disposal`　·　**默认时间字段**：`created_at`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 报废处置单号 | `disposal_no` | 编号 | 是 |  |
| 关联单件资产 | `asset_id` | 引用：[单件设备台账](#t-asset_register) |  | 直接登记非台账设备时为空 |
| 来源维修工单 | `source_repair_order_id` | 标识 |  | 直接登记时为空；工单域不在本设计态字典范围，应用模型中声明外键 tkt_repair_order.id |
| 来源维修工单号 | `source_repair_order_no_snapshot` | 编号 |  | 快照：保存当时的值，不随来源变化 |
| 登记人姓名 | `applicant_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化；敏感：个人 |
| 设备名称 | `device_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 设备类别 | `category_code` | 选项：[设备资产类别](#d-asset_device_category) | 是 |  |
| 资产编号 | `asset_no_snapshot` | 编号 |  | 快照：保存当时的值，不随来源变化 |
| 品牌型号 | `brand_model_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 使用部门名称 | `department_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 设备存放地点 | `location_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 报废原因 | `disposal_reason` | 长文本 | 是 |  |
| 技术判断说明 | `assessment_note` | 长文本 |  |  |
| 备注 | `remark` | 长文本 |  |  |
| 处置状态 | `status_code` | 选项：[设备报废处置状态](#d-asset_disposal_status) | 是 |  |
| 处置方式 | `disposal_method_code` | 选项：[设备报废处置方式](#d-asset_disposal_method) |  |  |
| 实际处置日期 | `disposal_date` | 日期 |  |  |
| 处置人姓名 | `handler_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化；敏感：个人 |
| 处置说明 | `disposal_note` | 长文本 |  |  |
| 完成处置时间 | `disposed_at` | 日期时间 |  |  |
| 完成处置人 | `disposed_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 作废时间 | `voided_at` | 日期时间 |  |  |
| 作废人 | `voided_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 作废原因 | `void_reason` | 长文本 |  |  |
| 乐观锁版本号 | `version` | 整数 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（报废处置单号）；（来源维修工单）

<a id="dom-workflow"></a>

## 19. 审批流程

流程定义与版本、流程实例、审批任务、审批记录、抄送。

```mermaid
erDiagram
    wf_definition["流程定义"] {
        主键 id PK "主键"
        编号 definition_no "流程编号"
        选项 business_type_code "业务类型"
        引用 current_version_id FK "当前版本"
    }
    wf_definition_version["流程版本"] {
        主键 id PK "主键"
        引用 definition_id FK "流程定义"
        选项 status_code "状态"
    }
    wf_instance["流程实例"] {
        主键 id PK "主键"
        引用 definition_id FK "流程定义"
        引用 version_id FK "流程版本"
        选项 business_type_code "业务类型"
        选项 status_code "状态"
        引用 started_by FK "发起人"
        时间 started_at "发起时间"
    }
    wf_task["审批任务"] {
        主键 id PK "主键"
        引用 instance_id FK "流程实例"
        选项 assignee_type_code "审批人类型"
        选项 approval_mode_code "多人审批方式"
        引用 assignee_user_id FK "处理人"
        选项 status_code "状态"
        时间 arrived_at "到达时间"
        引用 completed_by FK "完成人"
        选项 outcome_code "审批结果"
    }
    wf_task_candidate["审批候选人"] {
        主键 id PK "主键"
        引用 task_id FK "审批任务"
        引用 user_id FK "候选人"
    }
    wf_task_action["审批记录"] {
        主键 id PK "主键"
        引用 instance_id FK "流程实例"
        引用 task_id FK "审批任务"
        选项 action_code "动作"
        引用 actor_user_id FK "操作人"
    }
    wf_cc_record["抄送记录"] {
        主键 id PK "主键"
        引用 instance_id FK "流程实例"
        引用 task_id FK "审批任务"
        选项 business_type_code "业务类型"
        选项 cc_type_code "抄送对象类型"
        引用 recipient_user_id FK "接收人"
        选项 status_code "阅读状态"
    }
    sys_user["租户内用户（其他领域）"]
    wf_definition_version |o--o{ wf_definition : "当前版本"
    wf_definition ||--o{ wf_definition_version : "流程定义"
    wf_definition ||--o{ wf_instance : "流程定义"
    wf_definition_version ||--o{ wf_instance : "流程版本"
    sys_user ||--o{ wf_instance : "发起人"
    wf_instance ||--o{ wf_task : "流程实例"
    sys_user |o--o{ wf_task : "处理人"
    sys_user |o--o{ wf_task : "完成人"
    wf_task ||--o{ wf_task_candidate : "审批任务"
    sys_user ||--o{ wf_task_candidate : "候选人"
    wf_instance ||--o{ wf_task_action : "流程实例"
    wf_task |o--o{ wf_task_action : "审批任务"
    sys_user ||--o{ wf_task_action : "操作人"
    wf_instance ||--o{ wf_cc_record : "流程实例"
    wf_task |o--o{ wf_cc_record : "审批任务"
    sys_user ||--o{ wf_cc_record : "接收人"
```

<a id="t-wf_definition"></a>

### 流程定义　`wf_definition`

**一行代表**：一个审批流程　·　**分类**：实体　·　**位置**：`t_edu.wf_definition`　·　**软删除**：是　·　**来自现有表**：`workflow_definitions`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 流程编号 | `definition_no` | 编号 | 是 |  |
| 流程名称 | `definition_name` | 文本 | 是 |  |
| 业务类型 | `business_type_code` | 选项：[审批业务类型](#d-wf_business_type) | 是 |  |
| 说明 | `description` | 长文本 |  |  |
| 当前版本 | `current_version_id` | 引用：[流程版本](#t-wf_definition_version) |  |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（流程编号）

<a id="t-wf_definition_version"></a>

### 流程版本　`wf_definition_version`

**一行代表**：流程的一个版本　·　**分类**：实体　·　**位置**：`t_edu.wf_definition_version`　·　**来自现有表**：`workflow_definition_versions`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 流程定义 | `definition_id` | 引用：[流程定义](#t-wf_definition) | 是 |  |
| 版本号 | `version_no` | 整数 | 是 |  |
| BPMN 流程标识 | `bpmn_process_no` | 文本 | 是 |  |
| BPMN 定义 | `bpmn_xml` | 长文本 |  |  |
| 引擎规格快照 | `spiff_spec_snapshot` | 结构化数据 |  | 快照：保存当时的值，不随来源变化 |
| 状态 | `status_code` | 选项：[流程版本状态](#d-wf_definition_version_status) | 是 |  |
| 发布时间 | `published_at` | 日期时间 |  |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（流程定义、版本号）

<a id="t-wf_instance"></a>

### 流程实例　`wf_instance`

**一行代表**：一次审批流程的运行　·　**分类**：事实　·　**位置**：`t_edu.wf_instance`　·　**默认时间字段**：`started_at`　·　**来自现有表**：`workflow_instances`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 流程定义 | `definition_id` | 引用：[流程定义](#t-wf_definition) | 是 |  |
| 流程版本 | `version_id` | 引用：[流程版本](#t-wf_definition_version) | 是 |  |
| 业务类型 | `business_type_code` | 选项：[审批业务类型](#d-wf_business_type) | 是 |  |
| 业务单据 | `business_id` | 标识 | 是 | 多态引用，类型见业务类型 |
| 状态 | `status_code` | 选项：[流程实例状态](#d-wf_instance_status) | 是 |  |
| 当前节点 | `bpmn_activity_no` | 文本 |  |  |
| 引擎状态 | `workflow_state_snapshot` | 结构化数据 |  | 快照：保存当时的值，不随来源变化 |
| 发起人 | `started_by` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 发起时间 | `started_at` | 日期时间 | 是 |  |
| 结束时间 | `ended_at` | 日期时间 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

<a id="t-wf_task"></a>

### 审批任务　`wf_task`

**一行代表**：流程中的一个待办审批任务　·　**分类**：事实　·　**位置**：`t_edu.wf_task`　·　**默认时间字段**：`arrived_at`　·　**来自现有表**：`workflow_tasks`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 流程实例 | `instance_id` | 引用：[流程实例](#t-wf_instance) | 是 |  |
| 节点标识 | `task_key` | 程序标识 | 是 | BPMN 中的任务节点 |
| 任务名称 | `task_name` | 文本 | 是 |  |
| 引擎任务标识 | `spiff_task_no` | 文本 |  |  |
| 审批人类型 | `assignee_type_code` | 选项：[审批人类型](#d-wf_assignee_type) | 是 |  |
| 审批人配置 | `assignee_value` | 文本 |  |  |
| 多人审批方式 | `approval_mode_code` | 选项：[多人审批方式](#d-wf_approval_mode) | 是 |  |
| 处理人 | `assignee_user_id` | 引用：[租户内用户](#t-sys_user) |  |  |
| 状态 | `status_code` | 选项：[审批任务状态](#d-wf_task_status) | 是 |  |
| 到达时间 | `arrived_at` | 日期时间 | 是 |  |
| 完成时间 | `completed_at` | 日期时间 |  |  |
| 完成人 | `completed_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 审批结果 | `outcome_code` | 选项：[审批结果](#d-wf_task_outcome) |  |  |
| 审批意见 | `comment` | 长文本 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

<a id="t-wf_task_candidate"></a>

### 审批候选人　`wf_task_candidate`

**一行代表**：一个审批任务的一个候选处理人　·　**分类**：桥接　·　**位置**：`t_edu.wf_task_candidate`　·　**来自现有表**：`workflow_tasks.candidate_profile_ids`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 审批任务 | `task_id` | 引用：[审批任务](#t-wf_task) | 是 |  |
| 候选人 | `user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（审批任务、候选人）

<a id="t-wf_task_action"></a>

### 审批记录　`wf_task_action`

**一行代表**：一次审批动作　·　**分类**：日志　·　**位置**：`t_edu.wf_task_action`　·　**来自现有表**：`workflow_task_actions`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 流程实例 | `instance_id` | 引用：[流程实例](#t-wf_instance) | 是 |  |
| 审批任务 | `task_id` | 引用：[审批任务](#t-wf_task) |  |  |
| 动作 | `action_code` | 选项：[审批动作](#d-wf_action) | 是 |  |
| 操作人 | `actor_user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 意见 | `comment` | 长文本 |  |  |
| 附加信息 | `payload` | 结构化数据 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`

<a id="t-wf_cc_record"></a>

### 抄送记录　`wf_cc_record`

**一行代表**：一次抄送给一个人　·　**分类**：事实　·　**位置**：`t_edu.wf_cc_record`　·　**来自现有表**：`workflow_cc_records`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 流程实例 | `instance_id` | 引用：[流程实例](#t-wf_instance) | 是 |  |
| 审批任务 | `task_id` | 引用：[审批任务](#t-wf_task) |  |  |
| 节点标识 | `task_key` | 程序标识 |  |  |
| 业务类型 | `business_type_code` | 选项：[审批业务类型](#d-wf_business_type) | 是 |  |
| 业务单据 | `business_id` | 标识 | 是 | 多态引用 |
| 抄送对象类型 | `cc_type_code` | 选项：[抄送对象类型](#d-wf_cc_type) | 是 |  |
| 接收人 | `recipient_user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 阅读状态 | `status_code` | 选项：[阅读状态](#d-wf_read_status) | 是 |  |
| 阅读时间 | `read_at` | 日期时间 |  |  |
| 附加信息 | `payload` | 结构化数据 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

<a id="dom-notify"></a>

## 20. 通知与公告

公告、通知场景与模板、站内通知、接收人、渠道绑定、投递日志。

```mermaid
erDiagram
    ntf_notice["公告"] {
        主键 id PK "主键"
        选项 notice_type_code "公告类型"
        选项 status_code "状态"
        引用 published_by FK "发布人"
        时间 published_at "发布时间"
    }
    ntf_notice_target["公告接收范围"] {
        主键 id PK "主键"
        引用 notice_id FK "公告"
        选项 target_type_code "对象类型"
        引用 role_id FK "角色"
        引用 user_id FK "用户"
    }
    ntf_notice_read["公告阅读记录"] {
        主键 id PK "主键"
        引用 notice_id FK "公告"
        引用 user_id FK "用户"
    }
    ntf_scene["通知场景"] {
        主键 id PK "主键"
        标识 scene_key "场景标识"
        选项 module_code "所属模块"
        选项 severity_code "重要程度"
        选项 fallback_policy_code "渠道降级策略"
    }
    ntf_scene_channel["场景渠道"] {
        主键 id PK "主键"
        引用 scene_id FK "通知场景"
        选项 channel_code "渠道"
    }
    ntf_template["通知模板"] {
        主键 id PK "主键"
        引用 scene_id FK "通知场景"
        选项 channel_code "渠道"
    }
    ntf_route["通知路由"] {
        主键 id PK "主键"
        引用 scene_id FK "通知场景"
        选项 target_type_code "接收对象类型"
        引用 role_id FK "角色"
        引用 user_id FK "用户"
        引用 permission_id FK "权限"
        选项 org_scope_code "组织范围"
    }
    ntf_notification["站内通知"] {
        主键 id PK "主键"
        引用 scene_id FK "通知场景"
        选项 severity_code "重要程度"
        选项 status_code "状态"
        选项 source_module_code "来源模块"
        选项 business_type_code "业务类型"
        标识 event_key "事件幂等键"
        时间 occurred_at "发生时间"
    }
    ntf_recipient["通知接收人"] {
        主键 id PK "主键"
        引用 notification_id FK "通知"
        引用 user_id FK "接收人"
        选项 status_code "阅读状态"
    }
    ntf_preference["通知偏好"] {
        主键 id PK "主键"
        引用 user_id FK "用户"
        引用 scene_id FK "通知场景"
        选项 channel_code "渠道"
    }
    ntf_channel_binding["通知渠道绑定"] {
        主键 id PK "主键"
        引用 user_id FK "用户"
        选项 channel_code "渠道"
        选项 provider_code "服务商"
    }
    ntf_delivery_log["通知投递日志"] {
        主键 id PK "主键"
        引用 recipient_id FK "通知接收人"
        选项 channel_code "渠道"
        选项 provider_code "服务商"
        选项 status_code "投递状态"
    }
    ntf_event_log["通知事件日志"] {
        主键 id PK "主键"
        引用 scene_id FK "通知场景"
        选项 business_type_code "业务类型"
        选项 status_code "处理结果"
    }
    sys_permission["权限（其他领域）"]
    sys_role["角色（其他领域）"]
    sys_user["租户内用户（其他领域）"]
    sys_user |o--o{ ntf_notice : "发布人"
    ntf_notice ||--o{ ntf_notice_target : "公告"
    sys_role |o--o{ ntf_notice_target : "角色"
    sys_user |o--o{ ntf_notice_target : "用户"
    ntf_notice ||--o{ ntf_notice_read : "公告"
    sys_user ||--o{ ntf_notice_read : "用户"
    ntf_scene ||--o{ ntf_scene_channel : "通知场景"
    ntf_scene ||--o{ ntf_template : "通知场景"
    ntf_scene ||--o{ ntf_route : "通知场景"
    sys_role |o--o{ ntf_route : "角色"
    sys_user |o--o{ ntf_route : "用户"
    sys_permission |o--o{ ntf_route : "权限"
    ntf_scene ||--o{ ntf_notification : "通知场景"
    ntf_notification ||--o{ ntf_recipient : "通知"
    sys_user ||--o{ ntf_recipient : "接收人"
    sys_user ||--o{ ntf_preference : "用户"
    ntf_scene ||--o{ ntf_preference : "通知场景"
    sys_user ||--o{ ntf_channel_binding : "用户"
    ntf_recipient ||--o{ ntf_delivery_log : "通知接收人"
    ntf_scene |o--o{ ntf_event_log : "通知场景"
```

<a id="t-ntf_notice"></a>

### 公告　`ntf_notice`

**一行代表**：一条通知公告　·　**分类**：实体　·　**位置**：`t_edu.ntf_notice`　·　**默认时间字段**：`published_at`　·　**软删除**：是　·　**来自现有表**：`notice_announcements`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 标题 | `title` | 文本 | 是 |  |
| 内容 | `summary` | 长文本 |  |  |
| 公告类型 | `notice_type_code` | 选项：[公告类型](#d-ntf_notice_type) | 是 |  |
| 是否在首页显示 | `is_shown_on_home` | 是 / 否 | 是 |  |
| 状态 | `status_code` | 选项：[公告状态](#d-ntf_notice_status) | 是 |  |
| 发布人 | `published_by` | 引用：[租户内用户](#t-sys_user) |  |  |
| 发布人姓名 | `publisher_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 发布时间 | `published_at` | 日期时间 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

<a id="t-ntf_notice_target"></a>

### 公告接收范围　`ntf_notice_target`

**一行代表**：一条公告的一个接收对象　·　**分类**：桥接　·　**位置**：`t_edu.ntf_notice_target`　·　**来自现有表**：`notice_announcement_targets`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 公告 | `notice_id` | 引用：[公告](#t-ntf_notice) | 是 |  |
| 对象类型 | `target_type_code` | 选项：[接收对象类型](#d-ntf_target_type) | 是 |  |
| 角色 | `role_id` | 引用：[角色](#t-sys_role) |  |  |
| 用户 | `user_id` | 引用：[租户内用户](#t-sys_user) |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

<a id="t-ntf_notice_read"></a>

### 公告阅读记录　`ntf_notice_read`

**一行代表**：一个用户阅读一条公告　·　**分类**：事实　·　**位置**：`t_edu.ntf_notice_read`　·　**来自现有表**：`notice_announcement_reads`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 公告 | `notice_id` | 引用：[公告](#t-ntf_notice) | 是 |  |
| 用户 | `user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 阅读时间 | `read_at` | 日期时间 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（公告、用户）

<a id="t-ntf_scene"></a>

### 通知场景　`ntf_scene`

`scene_key` 由代码定义，如 leave_approved。

**一行代表**：一个由业务代码触发的通知场景　·　**分类**：实体　·　**位置**：`t_edu.ntf_scene`　·　**软删除**：是　·　**来自现有表**：`notification_scenes`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 场景标识 | `scene_key` | 程序标识 | 是 |  |
| 场景名称 | `scene_name` | 文本 | 是 |  |
| 所属模块 | `module_code` | 选项：[系统模块](#d-sys_module) | 是 |  |
| 说明 | `description` | 长文本 |  |  |
| 重要程度 | `severity_code` | 选项：[重要程度](#d-ntf_severity) | 是 |  |
| 渠道降级策略 | `fallback_policy_code` | 选项：[渠道降级策略](#d-ntf_fallback_policy) | 是 |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（场景标识）

<a id="t-ntf_scene_channel"></a>

### 场景渠道　`ntf_scene_channel`

**一行代表**：一个通知场景启用的一个渠道　·　**分类**：桥接　·　**位置**：`t_edu.ntf_scene_channel`　·　**来自现有表**：`notification_scenes 渠道开关`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 通知场景 | `scene_id` | 引用：[通知场景](#t-ntf_scene) | 是 |  |
| 渠道 | `channel_code` | 选项：[通知渠道](#d-ntf_channel) | 是 |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（通知场景、渠道）

<a id="t-ntf_template"></a>

### 通知模板　`ntf_template`

**一行代表**：一个场景在一个渠道上的模板　·　**分类**：实体　·　**位置**：`t_edu.ntf_template`　·　**软删除**：是　·　**来自现有表**：`notification_templates`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 通知场景 | `scene_id` | 引用：[通知场景](#t-ntf_scene) | 是 |  |
| 渠道 | `channel_code` | 选项：[通知渠道](#d-ntf_channel) | 是 |  |
| 标题模板 | `title_template` | 文本 |  |  |
| 内容模板 | `content_template` | 长文本 |  |  |
| 微信模板标识 | `wechat_template_no` | 文本 |  |  |
| 字段映射配置 | `data_mapping_config` | 结构化数据 |  |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（通知场景、渠道）

<a id="t-ntf_route"></a>

### 通知路由　`ntf_route`

**一行代表**：一个场景的一条接收人规则　·　**分类**：实体　·　**位置**：`t_edu.ntf_route`　·　**软删除**：是　·　**来自现有表**：`notification_routes`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 通知场景 | `scene_id` | 引用：[通知场景](#t-ntf_scene) | 是 |  |
| 接收对象类型 | `target_type_code` | 选项：[接收对象类型](#d-ntf_target_type) | 是 |  |
| 角色 | `role_id` | 引用：[角色](#t-sys_role) |  |  |
| 用户 | `user_id` | 引用：[租户内用户](#t-sys_user) |  |  |
| 权限 | `permission_id` | 引用：[权限](#t-sys_permission) |  |  |
| 业务相关人标识 | `actor_key` | 程序标识 |  | 如 applicant、homeroom_teacher |
| 组织范围 | `org_scope_code` | 选项：[通知组织范围](#d-ntf_route_org_scope) | 是 |  |
| 是否启用 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

<a id="t-ntf_notification"></a>

### 站内通知　`ntf_notification`

**一行代表**：一次业务事件产生的一条通知　·　**分类**：事实　·　**位置**：`t_edu.ntf_notification`　·　**默认时间字段**：`occurred_at`　·　**来自现有表**：`notifications`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 通知场景 | `scene_id` | 引用：[通知场景](#t-ntf_scene) | 是 |  |
| 场景名称 | `scene_name_snapshot` | 文本 |  | 快照：保存当时的值，不随来源变化 |
| 标题 | `title` | 文本 | 是 |  |
| 内容 | `content` | 长文本 |  |  |
| 重要程度 | `severity_code` | 选项：[重要程度](#d-ntf_severity) | 是 |  |
| 状态 | `status_code` | 选项：[通知状态](#d-ntf_notification_status) | 是 |  |
| 来源模块 | `source_module_code` | 选项：[系统模块](#d-sys_module) |  |  |
| 业务类型 | `business_type_code` | 选项：[审批业务类型](#d-wf_business_type) |  |  |
| 业务单据 | `business_id` | 标识 |  | 多态引用 |
| 事件幂等键 | `event_key` | 程序标识 |  |  |
| 跳转地址 | `redirect_url` | 链接 |  |  |
| 附加信息 | `payload` | 结构化数据 |  |  |
| 发生时间 | `occurred_at` | 日期时间 | 是 |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（事件幂等键）

<a id="t-ntf_recipient"></a>

### 通知接收人　`ntf_recipient`

**一行代表**：一条通知的一个接收人　·　**分类**：事实　·　**位置**：`t_edu.ntf_recipient`　·　**来自现有表**：`notification_recipients`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 通知 | `notification_id` | 引用：[站内通知](#t-ntf_notification) | 是 |  |
| 接收人 | `user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 阅读状态 | `status_code` | 选项：[阅读状态](#d-ntf_recipient_status) | 是 |  |
| 阅读时间 | `read_at` | 日期时间 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（通知、接收人）

<a id="t-ntf_preference"></a>

### 通知偏好　`ntf_preference`

**一行代表**：一个用户对一个场景一个渠道的偏好　·　**分类**：实体　·　**位置**：`t_edu.ntf_preference`　·　**来自现有表**：`notification_preferences`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 用户 | `user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 通知场景 | `scene_id` | 引用：[通知场景](#t-ntf_scene) | 是 |  |
| 渠道 | `channel_code` | 选项：[通知渠道](#d-ntf_channel) | 是 |  |
| 是否接收 | `is_enabled_by_user` | 是 / 否 | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（用户、通知场景、渠道）

<a id="t-ntf_channel_binding"></a>

### 通知渠道绑定　`ntf_channel_binding`

**一行代表**：一个用户在一个外部渠道的绑定　·　**分类**：实体　·　**位置**：`t_edu.ntf_channel_binding`　·　**软删除**：是　·　**来自现有表**：`user_notification_channel_bindings`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 用户 | `user_id` | 引用：[租户内用户](#t-sys_user) | 是 |  |
| 渠道 | `channel_code` | 选项：[通知渠道](#d-ntf_channel) | 是 |  |
| 服务商 | `provider_code` | 选项：[通知服务商](#d-ntf_provider) | 是 |  |
| 应用 ID | `appid` | 文本 | 是 |  |
| 外部用户标识 | `external_user_no` | 文本 | 是 | 敏感：个人；如 openid |
| unionid | `unionid` | 文本 |  | 敏感：个人 |
| 绑定时间 | `bound_at` | 日期时间 |  |  |
| 是否有效 | `is_active` | 是 / 否 | 是 |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`flex_form`

**不能重复**：（渠道、服务商、应用 ID、外部用户标识）

<a id="t-ntf_delivery_log"></a>

### 通知投递日志　`ntf_delivery_log`

**一行代表**：一次渠道投递尝试　·　**分类**：日志　·　**位置**：`t_edu.ntf_delivery_log`　·　**来自现有表**：`notification_delivery_logs`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 通知接收人 | `recipient_id` | 引用：[通知接收人](#t-ntf_recipient) | 是 |  |
| 渠道 | `channel_code` | 选项：[通知渠道](#d-ntf_channel) | 是 |  |
| 服务商 | `provider_code` | 选项：[通知服务商](#d-ntf_provider) |  |  |
| 投递地址 | `target_address` | 文本 |  | 敏感：个人；openid 或手机号 |
| 投递状态 | `status_code` | 选项：[投递状态](#d-ntf_delivery_status) | 是 |  |
| 请求报文 | `request_payload` | 结构化数据 |  |  |
| 响应报文 | `response_payload` | 结构化数据 |  |  |
| 错误信息 | `error_message` | 长文本 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`

<a id="t-ntf_event_log"></a>

### 通知事件日志　`ntf_event_log`

**一行代表**：一次业务事件的处理记录　·　**分类**：日志　·　**位置**：`t_edu.ntf_event_log`　·　**来自现有表**：`notification_event_logs`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 通知场景 | `scene_id` | 引用：[通知场景](#t-ntf_scene) |  |  |
| 业务类型 | `business_type_code` | 选项：[审批业务类型](#d-wf_business_type) |  |  |
| 业务单据 | `business_id` | 标识 |  | 多态引用 |
| 处理结果 | `status_code` | 选项：[事件处理结果](#d-ntf_event_status) | 是 |  |
| 说明 | `message` | 长文本 |  |  |
| 事件内容 | `payload` | 结构化数据 |  |  |

通用字段：`id`、`org_id`、`created_at`、`created_by`

<a id="dom-audit"></a>

## 21. 审计与集成

操作日志、事件出站。

```mermaid
erDiagram
    audit_operation_log["操作日志"] {
        主键 id PK "主键"
        选项 module_code "模块"
        选项 action_code "操作类型"
        选项 target_type_code "操作对象类型"
        引用 actor_user_id FK "操作人"
    }
    int_outbox_event["事件出站"] {
        主键 id PK "主键"
        选项 producer_module_code "生产模块"
        选项 event_type_code "事件类型"
        选项 status_code "状态"
    }
    sys_user["租户内用户（其他领域）"]
    sys_user |o--o{ audit_operation_log : "操作人"
```

<a id="t-audit_operation_log"></a>

### 操作日志　`audit_operation_log`

只追加，不可修改、删除。

**一行代表**：一次写操作（含智能体代为操作）　·　**分类**：日志　·　**位置**：`t_edu.audit_operation_log`　·　**来自现有表**：`operation_logs + 各类 *_audits`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 模块 | `module_code` | 选项：[系统模块](#d-sys_module) | 是 |  |
| 操作类型 | `action_code` | 选项：[操作类型](#d-audit_action) | 是 |  |
| 操作对象类型 | `target_type_code` | 选项：[操作对象类型](#d-audit_target_type) |  |  |
| 操作对象 | `target_id` | 标识 |  | 多态引用 |
| 操作人 | `actor_user_id` | 引用：[租户内用户](#t-sys_user) |  |  |
| 是否智能体代为操作 | `is_agent_action` | 是 / 否 | 是 |  |
| 操作摘要 | `content` | 长文本 |  |  |
| IP 地址 | `ip_address` | 文本 |  | 敏感：个人 |

通用字段：`id`、`org_id`、`created_at`、`created_by`

<a id="t-int_outbox_event"></a>

### 事件出站　`int_outbox_event`

事务内写入，再由后台投递；通知、待办、智能体触发都从这里获取事件。

**一行代表**：一个待发送或已发送的领域事件　·　**分类**：事实　·　**位置**：`t_edu.int_outbox_event`　·　**来自现有表**：`message_outbox_events`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 生产模块 | `producer_module_code` | 选项：[系统模块](#d-sys_module) | 是 |  |
| 事件类型 | `event_type_code` | 选项：[事件类型](#d-int_event_type) | 是 |  |
| 交换机 | `exchange` | 文本 | 是 |  |
| 路由键 | `routing_key` | 文本 | 是 |  |
| 事件内容 | `payload` | 结构化数据 | 是 |  |
| 报文头 | `header_meta` | 结构化数据 |  |  |
| 状态 | `status_code` | 选项：[出站状态](#d-int_outbox_status) | 是 |  |
| 已重试次数 | `retry_count` | 整数 | 是 |  |
| 最多重试次数 | `max_retries` | 整数 | 是 |  |
| 下次尝试时间 | `next_attempt_at` | 日期时间 |  |  |
| 最近错误 | `last_error` | 长文本 |  |  |
| 发送时间 | `published_at` | 日期时间 |  |  |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

<a id="dom-ai"></a>

## 22. AI 资源检索

租户内审核资源的向量索引版本、定义与活动指针；只保存元数据向量，不保存业务记录或聊天。

```mermaid
erDiagram
    ai_resource_bundle["AI 资源索引版本"] {
        主键 id PK "主键"
    }
    ai_resource_document["AI 资源索引定义"] {
        主键 id PK "主键"
        引用 bundle_id FK "所属索引版本"
    }
    ai_resource_active["AI 资源活动索引"] {
        主键 id PK "主键"
        文本 namespace "目录命名空间"
        引用 bundle_id FK "活动索引版本"
    }
    ai_resource_bundle ||--o{ ai_resource_document : "所属索引版本"
    ai_resource_bundle ||--o{ ai_resource_active : "活动索引版本"
```

<a id="t-ai_resource_bundle"></a>

### AI 资源索引版本　`ai_resource_bundle`

只保存已审核元数据的向量模型身份和版本；不包含业务记录、聊天或模型密钥。

**一行代表**：当前租户一个命名空间的一次元数据索引发布　·　**分类**：实体　·　**位置**：`t_edu.ai_resource_bundle`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 目录命名空间 | `namespace` | 文本 | 是 | 服务端定义的资源目录命名空间 |
| 版本摘要 | `revision` | 文本 | 是 | 目录与向量模型身份的 SHA256 版本摘要 |
| 向量模型身份 | `model` | 长文本 | 是 | 包含接口、模型、维度和文本版本，不含密钥 |
| 向量维度 | `dimensions` | 整数 | 是 | 正整数；所属定义向量的实际维度 |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（目录命名空间、版本摘要）

- 规则：租户通过 schema 隔离；namespace 由服务端提供
- 规则：同一 namespace 与 revision 的模型身份和维度不可变
- 说明：ORM 定义由 app/modules/harness_discovery/index_models.py 维护；迁移由用户生成和执行

<a id="t-ai_resource_document"></a>

### AI 资源索引定义　`ai_resource_document`

只保存审核元数据的稠密向量和内容摘要，不包含业务记录。

**一行代表**：一个索引版本内的一份已审核表、接口或指标定义的向量　·　**分类**：实体　·　**位置**：`t_edu.ai_resource_document`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 所属索引版本 | `bundle_id` | 引用：[AI 资源索引版本](#t-ai_resource_bundle) | 是 | 引用 ai_resource_bundle.id；命名空间与版本摘要从所属版本取得 |
| 稳定定义标识 | `document_key` | 长文本 | 是 | 由服务端生成，如 resource:edu_teacher；不是业务实体主键 |
| 定义内容摘要 | `content_hash` | 文本 | 是 | 审核定义的 SHA256 摘要；检索时核对当前授权定义 |
| 元数据向量 | `embedding` | 稠密向量 | 是 | pgvector 稠密向量；维度由所属索引版本记录，不包含业务行 |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（所属索引版本、稳定定义标识）

- 规则：检索按当前用户的允许定义与内容摘要过滤后计算距离
- 规则：不重复存储 namespace 与 revision 字符串关联

<a id="t-ai_resource_active"></a>

### AI 资源活动索引　`ai_resource_active`

发布事务内原子切换；构建失败保留旧版本。

**一行代表**：当前租户一个目录命名空间的活动索引版本指针　·　**分类**：实体　·　**位置**：`t_edu.ai_resource_active`

| 中文名 | 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| 目录命名空间 | `namespace` | 文本 | 是 | 服务端定义的资源目录命名空间；租户内唯一 |
| 活动索引版本 | `bundle_id` | 引用：[AI 资源索引版本](#t-ai_resource_bundle) | 是 | 引用 ai_resource_bundle.id；发布事务内原子切换 |

通用字段：`id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`flex_form`

**不能重复**：（目录命名空间）

- 规则：活动版本的命名空间必须与指针一致，发布与检索均校验
- 规则：活动指针仍引用的版本不能删除

<a id="dicts"></a>

## 23. 数据字典取值

业务表中 `_code` 字段保存的是“取值编码”，界面显示“取值名称”。每个租户一份字典，下列为平台内置的取值；标为“学校可扩展”的字典，学校可以增加自己的取值。

<a id="d-adm_application_status"></a>

### 报名状态　`adm_application_status`

范围：平台统一　·　使用字段：`edu_adm_application.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `submitted` | 已报名 |
| `reviewing` | 审核中 |
| `approved` | 审核通过 |
| `rejected` | 未通过 |
| `cancelled` | 已取消 |

<a id="d-adm_campaign_status"></a>

### 招生计划状态　`adm_campaign_status`

范围：平台统一　·　使用字段：`edu_adm_campaign.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `draft` | 草稿 |
| `active` | 进行中 |
| `closed` | 已结束 |

<a id="d-adm_channel"></a>

### 招生渠道　`adm_channel`

范围：学校可扩展　·　使用字段：`adm_lead.channel_code`

| 取值编码 | 取值名称 |
|---|---|
| `school_visit` | 进校宣讲 |
| `referral` | 老生推荐 |
| `online` | 网络咨询 |
| `open_day` | 开放日 |
| `agent` | 合作机构 |
| `walk_in` | 自行到访 |

<a id="d-adm_follow_up_type"></a>

### 跟进方式　`adm_follow_up_type`

范围：学校可扩展　·　使用字段：`adm_follow_up.follow_up_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `phone` | 电话 |
| `visit` | 到校参观 |
| `home_visit` | 家访 |
| `message` | 微信或短信 |

<a id="d-adm_lead_status"></a>

### 线索状态　`adm_lead_status`

范围：平台统一　·　使用字段：`adm_lead.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `new` | 新线索 |
| `contacted` | 已联系 |
| `visited` | 已到校 |
| `applied` | 已报名 |
| `offered` | 已录取 |
| `enrolled` | 已报到 |
| `lost` | 流失 |

<a id="d-adm_offer_status"></a>

### 录取状态　`adm_offer_status`

范围：平台统一　·　使用字段：`adm_offer.offer_status_code`

| 取值编码 | 取值名称 |
|---|---|
| `offered` | 已录取 |
| `enrolled` | 已报到 |
| `declined` | 放弃 |

<a id="d-asset_change_event_type"></a>

### 资产变更类型　`asset_change_event_type`

范围：平台统一　·　使用字段：`asset_change_event.event_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `created` | 建档 |
| `updated` | 信息修改 |
| `registration_confirmed` | 登记确认 |
| `registration_voided` | 登记作废 |
| `quantity_adjusted` | 数量调整 |
| `transfer_out` | 调拨出 |
| `transfer_in` | 调拨入 |
| `handover` | 责任移交 |
| `transfer` | 位置调拨 |
| `status_changed` | 状态变更 |

<a id="d-asset_change_source_type"></a>

### 资产变更来源类型　`asset_change_source_type`

范围：平台统一　·　使用字段：`asset_change_event.source_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `manual` | 人工操作 |
| `asset_handover` | 资产交接 |
| `repair_order` | 维修工单 |
| `asset_disposal` | 报废处置 |

<a id="d-asset_device_category"></a>

### 设备资产类别　`asset_device_category`

范围：学校可扩展　·　使用字段：`asset_disposal.category_code`

| 取值编码 | 取值名称 |
|---|---|
| `teaching` | 教学设备 |
| `office` | 办公设备 |
| `it` | 信息化设备 |
| `utilities` | 水电设施 |
| `furniture` | 门窗家具 |
| `security` | 消防安防 |
| `other` | 其他 |

<a id="d-asset_disposal_method"></a>

### 设备报废处置方式　`asset_disposal_method`

范围：学校可扩展　·　使用字段：`asset_disposal.disposal_method_code`

| 取值编码 | 取值名称 |
|---|---|
| `recycle` | 回收 |
| `destroy` | 销毁 |
| `transfer` | 移交 |
| `other` | 其他 |

<a id="d-asset_disposal_status"></a>

### 设备报废处置状态　`asset_disposal_status`

范围：平台统一　·　使用字段：`asset_disposal.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `pending_disposal` | 待处置 |
| `disposed` | 已处置 |
| `voided` | 已作废 |

<a id="d-asset_handover_disposition"></a>

### 资产交接处理方式　`asset_handover_disposition`

范围：平台统一　·　使用字段：`asset_handover_line.disposition_code`

| 取值编码 | 取值名称 |
|---|---|
| `transfer_teacher` | 移交接任教师 |
| `return_logistics` | 退回后勤 |

<a id="d-asset_handover_line_status"></a>

### 资产交接明细状态　`asset_handover_line_status`

范围：平台统一　·　使用字段：`asset_handover_line.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `pending` | 待接收 |
| `rejected` | 已拒收 |
| `received` | 已接收 |

<a id="d-asset_handover_source_type"></a>

### 资产交接来源类型　`asset_handover_source_type`

范围：平台统一　·　使用字段：`asset_handover.source_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `manual` | 人工发起 |
| `teacher_offboarding` | 教师离职交接 |

<a id="d-asset_handover_status"></a>

### 资产交接单状态　`asset_handover_status`

范围：平台统一　·　使用字段：`asset_handover.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `draft` | 草稿 |
| `awaiting_receipt` | 待接收 |
| `completed` | 已完成 |
| `voided` | 已作废 |

<a id="d-asset_location_type"></a>

### 资产位置类型　`asset_location_type`

范围：学校可扩展　·　使用字段：`asset_location.location_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `campus` | 校区 |
| `building` | 楼栋 |
| `floor` | 楼层 |
| `room` | 房间 |
| `training_room` | 实训室 |
| `dormitory` | 宿舍 |
| `office` | 办公室 |
| `warehouse` | 仓库 |
| `public_area` | 公共区域 |
| `other` | 其他 |

<a id="d-asset_registration_status"></a>

### 资产登记确认状态　`asset_registration_status`

范围：平台统一　·　使用字段：`asset_location_item.registration_status_code`、`asset_register.registration_status_code`

| 取值编码 | 取值名称 |
|---|---|
| `pending_confirmation` | 待确认 |
| `confirmed` | 已登记 |
| `voided` | 已作废 |

<a id="d-asset_status"></a>

### 资产状态　`asset_status`

范围：平台统一　·　使用字段：`asset_location_item.status_code`、`asset_register.status_code`、`asset_change_event.from_status_code`、`asset_change_event.to_status_code`

| 取值编码 | 取值名称 |
|---|---|
| `in_use` | 在用 |
| `idle` | 闲置 |
| `maintenance` | 维修中 |
| `disposed` | 已报废 |

<a id="d-asset_type"></a>

### 资产类型　`asset_type`

范围：学校可扩展　·　使用字段：`asset_location_item.asset_type_code`、`asset_register.asset_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `furniture` | 家具 |
| `equipment` | 设备 |
| `instrument` | 器材 |
| `dormitory_facility` | 宿舍设施 |
| `teaching_equipment` | 教学设备 |
| `it_equipment` | 信息化设备 |
| `other` | 其他 |

<a id="d-audit_action"></a>

### 操作类型　`audit_action`

范围：平台统一　·　使用字段：`audit_operation_log.action_code`

| 取值编码 | 取值名称 |
|---|---|
| `create` | 新增 |
| `update` | 修改 |
| `delete` | 删除 |
| `submit` | 提交 |
| `approve` | 审批 |
| `export` | 导出 |
| `import` | 导入 |
| `login` | 登录 |

<a id="d-audit_target_type"></a>

### 操作对象类型　`audit_target_type`

范围：平台统一　·　使用字段：`audit_operation_log.target_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `user` | 用户 |
| `role` | 角色 |
| `student` | 学生 |
| `class` | 班级 |
| `score` | 成绩 |
| `leave_request` | 请假 |
| `fee_bill` | 账单 |
| `stock_order` | 库存单据 |
| `score_sheet` | 成绩单 |
| `lesson_evaluation` | 评课 |
| `survey` | 问卷 |

<a id="d-auth_tenant_plugin_provisioning_status"></a>

### 租户能力包开通状态　`auth_tenant_plugin_provisioning_status`

范围：平台统一　·　使用字段：`auth_tenant_plugin.provisioning_status_code`

| 取值编码 | 取值名称 |
|---|---|
| `pending` | 待开通 |
| `installing` | 开通中 |
| `ready` | 已就绪 |
| `failed` | 开通失败 |

<a id="d-edu_adm_category"></a>

### 招生类别　`edu_adm_category`

范围：平台统一　·　使用字段：`edu_adm_application.category_code`

| 取值编码 | 取值名称 |
|---|---|
| `unified` | 统招生 |
| `independent` | 单招生 |

<a id="d-edu_adm_residence_type"></a>

### 招生意向住宿类型　`edu_adm_residence_type`

范围：平台统一　·　使用字段：`edu_adm_application.residence_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `boarding` | 寄宿 |
| `day` | 走读 |

<a id="d-edu_attendance_session_type"></a>

### 点名类型　`edu_attendance_session_type`

范围：学校可扩展　·　使用字段：`edu_attendance_session.session_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `class` | 课堂 |
| `morning_reading` | 早读 |
| `evening_study` | 晚自习 |
| `activity` | 活动 |
| `dormitory` | 宿舍 |

<a id="d-edu_attendance_status"></a>

### 考勤结果　`edu_attendance_status`

范围：平台统一　·　使用字段：`edu_attendance_record.attendance_status_code`

| 取值编码 | 取值名称 |
|---|---|
| `present` | 出勤 |
| `late` | 迟到 |
| `early_leave` | 早退 |
| `absent` | 缺勤 |
| `on_leave` | 请假 |

<a id="d-edu_binding_status"></a>

### 家校绑定状态　`edu_binding_status`

范围：平台统一　·　使用字段：`edu_guardian_binding.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `pending_review` | 待审核 |
| `effective` | 已生效 |
| `rejected` | 已驳回 |
| `unbound` | 已解绑 |
| `expired` | 已过期 |

<a id="d-edu_class_member_role"></a>

### 班级成员角色　`edu_class_member_role`

范围：学校可扩展　·　使用字段：`edu_class_member.member_role_code`

| 取值编码 | 取值名称 |
|---|---|
| `student` | 学生 |
| `monitor` | 班长 |
| `league_secretary` | 团支书 |
| `committee` | 班委 |

<a id="d-edu_class_type"></a>

### 班级类型　`edu_class_type`

范围：学校可扩展　·　使用字段：`edu_class.class_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `administrative` | 行政班 |
| `teaching` | 教学班 |

<a id="d-edu_course_type"></a>

### 课程类型　`edu_course_type`

范围：学校可扩展　·　使用字段：`edu_course.course_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `professional` | 专业课 |
| `public` | 公共基础课 |
| `activity` | 活动课 |
| `self_study` | 自习 |

<a id="d-edu_delivery_mode"></a>

### 授课方式　`edu_delivery_mode`

范围：学校可扩展　·　使用字段：`edu_course_offering.delivery_mode_code`

| 取值编码 | 取值名称 |
|---|---|
| `offline` | 线下 |
| `online` | 线上 |
| `online_joint` | 线上联班 |

<a id="d-edu_education_level"></a>

### 学历　`edu_education_level`

范围：平台统一　·　使用字段：`edu_teacher.education_level_code`

| 取值编码 | 取值名称 |
|---|---|
| `high_school` | 高中及以下 |
| `junior_college` | 大专 |
| `bachelor` | 本科 |
| `master` | 硕士 |
| `doctor` | 博士 |

<a id="d-edu_employment_status"></a>

### 任职状态　`edu_employment_status`

范围：学校可扩展　·　使用字段：`edu_teacher.employment_status_code`

| 取值编码 | 取值名称 |
|---|---|
| `probation` | 试用 |
| `active` | 在职 |
| `resigned` | 离职 |

<a id="d-edu_evaluation_assignment_status"></a>

### 评课记录状态　`edu_evaluation_assignment_status`

范围：平台统一　·　使用字段：`edu_lesson_evaluation_assignment.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `pending_evaluation` | 待评课 |
| `evaluating` | 评课中 |
| `pending_review` | 待审核 |
| `approved` | 已通过 |
| `returned` | 已退回 |
| `voided` | 已作废 |

<a id="d-edu_evaluation_task_status"></a>

### 听评课任务状态　`edu_evaluation_task_status`

范围：平台统一　·　使用字段：`edu_lesson_evaluation_task.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `draft` | 草稿 |
| `pending_evaluation` | 待评课 |
| `evaluating` | 评课中 |
| `pending_review` | 待审核 |
| `approved` | 已通过 |
| `returned` | 已退回 |
| `voided` | 已作废 |

<a id="d-edu_evaluation_type"></a>

### 听评课类型　`edu_evaluation_type`

范围：学校可扩展　·　使用字段：`edu_lesson_evaluation_task.evaluation_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `academic_supervision` | 教学督导 |
| `leadership` | 领导听课 |
| `peer` | 同行互评 |

<a id="d-edu_exam_scope"></a>

### 考试范围　`edu_exam_scope`

范围：平台统一　·　使用字段：`edu_exam.scope_code`

| 取值编码 | 取值名称 |
|---|---|
| `school` | 全校 |
| `grade` | 年级 |
| `class` | 班级 |

<a id="d-edu_exam_type"></a>

### 考试类型　`edu_exam_type`

范围：学校可扩展　·　使用字段：`edu_exam.exam_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `midterm` | 期中 |
| `final` | 期末 |
| `monthly` | 月考 |
| `makeup` | 补考 |
| `quiz` | 随堂测验 |

<a id="d-edu_grad_asset_check_event"></a>

### 离校资产核查操作类型　`edu_grad_asset_check_event`

范围：平台统一　·　使用字段：`edu_grad_asset_check_action.event_code`

| 取值编码 | 取值名称 |
|---|---|
| `created` | 创建 |
| `homeroom_approved` | 班主任通过 |
| `homeroom_rejected` | 班主任退回 |
| `inspected` | 现场复查 |
| `rectification_required` | 要求整改 |
| `cleared` | 核查通过 |
| `cancelled` | 取消 |

<a id="d-edu_grad_asset_check_item_category"></a>

### 离校资产核查项目类别　`edu_grad_asset_check_item_category`

范围：学校可扩展　·　使用字段：`edu_grad_asset_check_line.category_code`

| 取值编码 | 取值名称 |
|---|---|
| `key` | 钥匙 |
| `access_card` | 门禁卡 |
| `textbook` | 教材 |
| `tool` | 工具 |
| `uniform` | 校服 |
| `inventory_item` | 库存借用物品 |
| `dorm_shared` | 宿舍共享资产 |
| `other` | 其他 |

<a id="d-edu_grad_asset_check_line_result"></a>

### 离校资产核查明细结果　`edu_grad_asset_check_line_result`

范围：平台统一　·　使用字段：`edu_grad_asset_check_line.result_code`

| 取值编码 | 取值名称 |
|---|---|
| `pending` | 待核查 |
| `returned` | 已归还 |
| `normal` | 正常 |
| `damaged` | 损坏 |
| `missing` | 缺失 |
| `waived` | 记录后放行 |

<a id="d-edu_grad_asset_check_result"></a>

### 离校资产核查结果　`edu_grad_asset_check_result`

范围：平台统一　·　使用字段：`edu_grad_asset_check.result_code`

| 取值编码 | 取值名称 |
|---|---|
| `passed` | 正常通过 |
| `passed_with_record` | 记录问题后通过 |
| `rectification_required` | 需要整改 |

<a id="d-edu_grad_asset_check_source"></a>

### 离校资产核查项目来源　`edu_grad_asset_check_source`

范围：平台统一　·　使用字段：`edu_grad_asset_check_line.source_code`

| 取值编码 | 取值名称 |
|---|---|
| `template` | 核查模板 |
| `inventory_lend` | 库存借用 |
| `manual` | 人工补录 |
| `dorm_shared` | 宿舍共享资产 |

<a id="d-edu_grad_asset_check_status"></a>

### 离校资产核查状态　`edu_grad_asset_check_status`

范围：平台统一　·　使用字段：`edu_grad_asset_check.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `pending_homeroom` | 待班主任审批 |
| `homeroom_rejected` | 班主任退回 |
| `pending_inspection` | 待后勤或宿管复查 |
| `rectification_required` | 待整改 |
| `cleared` | 已核查通过 |
| `cancelled` | 已取消 |

<a id="d-edu_guardian_relation"></a>

### 监护关系　`edu_guardian_relation`

范围：平台统一　·　使用字段：`edu_student_guardian.relation_code`、`edu_guardian_binding.claimed_relation_code`

| 取值编码 | 取值名称 |
|---|---|
| `father` | 父亲 |
| `mother` | 母亲 |
| `grandparent` | 祖父母或外祖父母 |
| `other_relative` | 其他亲属 |
| `other` | 其他 |

<a id="d-edu_homeroom_category"></a>

### 班主任类别　`edu_homeroom_category`

范围：学校可扩展　·　使用字段：`edu_homeroom_performance.category_code`、`edu_homeroom_base_allowance.category_code`、`edu_homeroom_allowance.category_code`

| 取值编码 | 取值名称 |
|---|---|
| `unassigned` | 未设置 |
| `full_time_first` | 专职班主任（首班） |
| `part_time` | 兼职班主任 |

<a id="d-edu_homeroom_ledger_type"></a>

### 班主任考核账本类型　`edu_homeroom_ledger_type`

范围：平台统一　·　使用字段：`edu_homeroom_ledger.ledger_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `quant` | 班级量化 |
| `routine` | 常规工作 |

<a id="d-edu_homeroom_performance_level"></a>

### 班主任绩效档次　`edu_homeroom_performance_level`

范围：平台统一　·　使用字段：`edu_homeroom_allowance.performance_level_code`

| 取值编码 | 取值名称 |
|---|---|
| `A` | A档 |
| `B` | B档 |
| `C` | C档 |

<a id="d-edu_homeroom_record_source"></a>

### 班主任考核登记来源　`edu_homeroom_record_source`

范围：平台统一　·　使用字段：`edu_homeroom_ledger.source_code`

| 取值编码 | 取值名称 |
|---|---|
| `pc` | 管理端 |
| `mobile` | 小程序 |

<a id="d-edu_homework_recipient_status"></a>

### 学生作业任务状态　`edu_homework_recipient_status`

范围：平台统一　·　使用字段：`edu_homework_recipient.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `pending` | 未提交 |
| `submitted` | 已提交 |
| `reviewed` | 已批阅 |

<a id="d-edu_homework_score_level"></a>

### 作业评价等级　`edu_homework_score_level`

范围：学校可扩展　·　使用字段：`edu_homework_submission.score_level_code`

| 取值编码 | 取值名称 |
|---|---|
| `excellent` | 优秀 |
| `good` | 良好 |
| `pass` | 合格 |
| `revise` | 需订正 |

<a id="d-edu_homework_task_status"></a>

### 作业收集任务状态　`edu_homework_task_status`

范围：平台统一　·　使用字段：`edu_homework_task.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `published` | 收集中 |
| `closed` | 已截止 |

<a id="d-edu_leave_applicant_type"></a>

### 请假申请人类型　`edu_leave_applicant_type`

范围：平台统一　·　使用字段：`edu_leave_request.applicant_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `student` | 学生本人 |
| `parent` | 家长 |
| `homeroom` | 班主任代填 |

<a id="d-edu_leave_status"></a>

### 请假状态　`edu_leave_status`

范围：平台统一　·　使用字段：`edu_leave_request.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `draft` | 草稿 |
| `submitted` | 待审批 |
| `approved` | 已批准 |
| `rejected` | 已驳回 |
| `cancelled` | 已撤销 |
| `returned` | 已销假 |

<a id="d-edu_leave_type"></a>

### 请假类型　`edu_leave_type`

范围：学校可扩展　·　使用字段：`edu_leave_request.leave_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `sick_leave` | 病假 |
| `personal_leave` | 事假 |
| `public_leave` | 公假 |
| `other` | 其他 |

<a id="d-edu_lesson_plan_requirement_status"></a>

### 应交教案状态　`edu_lesson_plan_requirement_status`

范围：平台统一　·　使用字段：`edu_lesson_plan_requirement.status_code`、`edu_lesson_plan_submission.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `pending` | 待提交 |
| `submitted` | 已提交 |
| `rejected` | 未通过 |

<a id="d-edu_lesson_plan_task_status"></a>

### 教案检查任务状态　`edu_lesson_plan_task_status`

范围：平台统一　·　使用字段：`edu_lesson_plan_check_task.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `draft` | 草稿 |
| `published` | 进行中 |
| `closed` | 已结束 |

<a id="d-edu_offering_status"></a>

### 开课计划状态　`edu_offering_status`

范围：平台统一　·　使用字段：`edu_course_offering.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `draft` | 草稿 |
| `ready` | 已确认 |
| `disabled` | 已停用 |

<a id="d-edu_offering_target_scope"></a>

### 授课对象范围　`edu_offering_target_scope`

范围：平台统一　·　使用字段：`edu_course_offering.target_scope_code`

| 取值编码 | 取值名称 |
|---|---|
| `whole_class` | 整班 |
| `major_group` | 专业方向组 |

<a id="d-edu_registration_change_type"></a>

### 学籍异动类型　`edu_registration_change_type`

范围：平台统一　·　使用字段：`edu_registration_change.change_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `suspend` | 休学 |
| `resume` | 复学 |
| `transfer_class` | 转班 |
| `transfer_major` | 转专业 |
| `transfer_out` | 转出 |
| `transfer_in` | 转入 |
| `withdraw` | 退学 |
| `graduate` | 毕业 |

<a id="d-edu_registration_status"></a>

### 学籍状态　`edu_registration_status`

范围：平台统一　·　使用字段：`edu_registration.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `enrolled` | 在籍 |
| `suspended` | 休学 |
| `transferred_out` | 转出 |
| `withdrawn` | 退学 |
| `graduated` | 毕业 |

<a id="d-edu_room_type"></a>

### 场地类型　`edu_room_type`

范围：学校可扩展　·　使用字段：`edu_room.room_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `classroom` | 普通教室 |
| `computer_lab` | 机房 |
| `training_room` | 实训室 |
| `playground` | 操场 |
| `hall` | 礼堂 |

<a id="d-edu_satisfaction_rating"></a>

### 满意度　`edu_satisfaction_rating`

范围：平台统一　·　使用字段：`edu_survey_answer.rating_code`

| 取值编码 | 取值名称 |
|---|---|
| `very_satisfied` | 非常满意 |
| `satisfied` | 满意 |
| `dissatisfied` | 不满意 |
| `very_dissatisfied` | 非常不满意 |

<a id="d-edu_schedule_change_status"></a>

### 调代课状态　`edu_schedule_change_status`

范围：平台统一　·　使用字段：`edu_schedule_change.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `draft` | 草稿 |
| `pending_counterpart` | 待对方确认 |
| `pending_approval` | 待审批 |
| `approved` | 已通过 |
| `rejected` | 已驳回 |
| `withdrawn` | 已撤回 |

<a id="d-edu_schedule_change_type"></a>

### 调代课类型　`edu_schedule_change_type`

范围：平台统一　·　使用字段：`edu_schedule_change.change_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `swap` | 调课 |
| `substitute` | 代课 |
| `self_study` | 改自习 |

<a id="d-edu_schedule_entry_source"></a>

### 课表条目来源　`edu_schedule_entry_source`

范围：平台统一　·　使用字段：`edu_schedule_entry.source_code`

| 取值编码 | 取值名称 |
|---|---|
| `manual` | 手工 |
| `automatic` | 自动排课 |
| `adjustment` | 调整 |
| `import` | 导入 |

<a id="d-edu_schedule_plan_status"></a>

### 课表方案状态　`edu_schedule_plan_status`

范围：平台统一　·　使用字段：`edu_schedule_plan.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `draft` | 草稿 |
| `published` | 已发布 |
| `archived` | 已归档 |

<a id="d-edu_scheduling_rule_type"></a>

### 排课规则类型　`edu_scheduling_rule_type`

范围：平台统一　·　使用字段：`edu_scheduling_rule.rule_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `hard` | 硬约束 |
| `soft` | 软约束 |

<a id="d-edu_score_level"></a>

### 成绩等级　`edu_score_level`

范围：学校可扩展　·　使用字段：`edu_score.score_level_code`、`edu_score_level_rule.level_code`、`edu_lesson_evaluation_assignment.score_level_code`

| 取值编码 | 取值名称 |
|---|---|
| `excellent` | 优秀 |
| `good` | 良好 |
| `pass` | 及格 |
| `fail` | 不及格 |

<a id="d-edu_score_sheet_source"></a>

### 成绩来源　`edu_score_sheet_source`

范围：平台统一　·　使用字段：`edu_score_sheet.source_code`

| 取值编码 | 取值名称 |
|---|---|
| `manual` | 手工录入 |
| `import` | 导入 |

<a id="d-edu_score_sheet_status"></a>

### 成绩单状态　`edu_score_sheet_status`

范围：平台统一　·　使用字段：`edu_score_sheet.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `draft` | 草稿 |
| `pending_review` | 待审核 |
| `published` | 已发布 |
| `returned` | 已退回 |
| `withdrawn` | 已撤回 |

<a id="d-edu_slot_type"></a>

### 节次类型　`edu_slot_type`

范围：学校可扩展　·　使用字段：`edu_time_slot.slot_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `class` | 上课 |
| `self_study` | 自习 |
| `break` | 课间 |
| `activity` | 活动 |

<a id="d-edu_student_status"></a>

### 学生在校状态　`edu_student_status`

范围：平台统一　·　使用字段：`edu_student.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `enrolled` | 在校 |
| `suspended` | 休学 |
| `left` | 已离校 |
| `graduated` | 已毕业 |

<a id="d-edu_study_mode"></a>

### 学习形式　`edu_study_mode`

范围：学校可扩展　·　使用字段：`edu_registration.study_mode_code`、`edu_class_major.study_mode_code`、`edu_adm_campaign_quota.study_mode_code`、`fee_standard.study_mode_code`

| 取值编码 | 取值名称 |
|---|---|
| `full_time` | 全日制 |
| `part_time` | 非全日制 |
| `enterprise` | 校企合作 |

<a id="d-edu_survey_identity_mode"></a>

### 提交方式　`edu_survey_identity_mode`

范围：平台统一　·　使用字段：`edu_survey_submission.identity_mode_code`

| 取值编码 | 取值名称 |
|---|---|
| `real_name` | 实名 |
| `anonymous` | 匿名 |

<a id="d-edu_survey_status"></a>

### 调查状态　`edu_survey_status`

范围：平台统一　·　使用字段：`edu_survey.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `draft` | 草稿 |
| `published` | 进行中 |
| `closed` | 已结束 |
| `cancelled` | 已取消 |

<a id="d-edu_teacher_capability"></a>

### 课程能力　`edu_teacher_capability`

范围：学校可扩展　·　使用字段：`edu_teacher_course.capability_code`

| 取值编码 | 取值名称 |
|---|---|
| `primary` | 主讲 |
| `qualified` | 可讲 |
| `substitute` | 可代课 |

<a id="d-edu_teacher_role"></a>

### 任课角色　`edu_teacher_role`

范围：学校可扩展　·　使用字段：`edu_offering_teacher.teacher_role_code`

| 取值编码 | 取值名称 |
|---|---|
| `lead` | 主讲 |
| `assistant` | 协助 |

<a id="d-edu_teacher_title"></a>

### 教师职称　`edu_teacher_title`

范围：学校可扩展　·　使用字段：`edu_teacher.title_code`

| 取值编码 | 取值名称 |
|---|---|
| `none` | 无 |
| `junior` | 初级 |
| `intermediate` | 中级 |
| `senior` | 高级 |
| `professor` | 正高级 |

<a id="d-edu_teacher_type"></a>

### 教师类型　`edu_teacher_type`

范围：学校可扩展　·　使用字段：`edu_teacher.teacher_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `full_time` | 专任 |
| `part_time` | 兼职 |
| `enterprise` | 企业导师 |
| `external` | 外聘 |

<a id="d-edu_week_pattern"></a>

### 周次规则　`edu_week_pattern`

范围：平台统一　·　使用字段：`edu_schedule_entry.week_pattern_code`

| 取值编码 | 取值名称 |
|---|---|
| `every` | 每周 |
| `odd` | 单周 |
| `even` | 双周 |

<a id="d-fee_approval_status"></a>

### 审批状态　`fee_approval_status`

范围：平台统一　·　使用字段：`edu_registration_change.status_code`、`fee_waiver.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `pending_approval` | 待审批 |
| `approved` | 已批准 |
| `rejected` | 已驳回 |

<a id="d-fee_bill_status"></a>

### 账单状态　`fee_bill_status`

范围：平台统一　·　使用字段：`fee_bill.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `unpaid` | 未缴 |
| `partially_paid` | 部分缴纳 |
| `paid` | 已缴清 |
| `waived` | 已免除 |
| `refunded` | 已退费 |
| `voided` | 已作废 |

<a id="d-fee_billing_cycle"></a>

### 计费周期　`fee_billing_cycle`

范围：学校可扩展　·　使用字段：`fee_standard.billing_cycle_code`

| 取值编码 | 取值名称 |
|---|---|
| `academic_year` | 学年 |
| `term` | 学期 |
| `month` | 月 |
| `once` | 一次性 |

<a id="d-fee_item_type"></a>

### 收费项目类型　`fee_item_type`

范围：学校可扩展　·　使用字段：`fee_item.item_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `tuition` | 学费 |
| `accommodation` | 住宿费 |
| `textbook` | 教材费 |
| `agency` | 代收费 |
| `other` | 其他 |

<a id="d-fee_pay_method"></a>

### 缴费方式　`fee_pay_method`

范围：学校可扩展　·　使用字段：`fee_payment.pay_method_code`

| 取值编码 | 取值名称 |
|---|---|
| `wechat` | 微信 |
| `alipay` | 支付宝 |
| `bank_transfer` | 银行转账 |
| `cash` | 现金 |
| `pos` | 刷卡 |

<a id="d-fee_payment_status"></a>

### 收款状态　`fee_payment_status`

范围：平台统一　·　使用字段：`fee_payment.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `pending` | 待确认 |
| `succeeded` | 已到账 |
| `failed` | 失败 |
| `voided` | 已作废 |

<a id="d-fee_refund_status"></a>

### 退费状态　`fee_refund_status`

范围：平台统一　·　使用字段：`fee_refund.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `pending_approval` | 待审批 |
| `approved` | 已批准 |
| `refunded` | 已退款 |
| `rejected` | 已驳回 |

<a id="d-fee_waiver_type"></a>

### 减免类型　`fee_waiver_type`

范围：学校可扩展　·　使用字段：`fee_waiver.waiver_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `financial_aid` | 助学减免 |
| `scholarship` | 奖学抵扣 |
| `policy` | 政策免除 |
| `other` | 其他 |

<a id="d-hr_employee_type"></a>

### 员工类型　`hr_employee_type`

范围：学校可扩展　·　使用字段：`edu_adm_teacher.employment_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `regular` | 正式 |
| `contract` | 合同制 |
| `part_time` | 兼职 |
| `intern` | 实习 |
| `dispatched` | 劳务派遣 |
| `rehired` | 返聘 |

<a id="d-int_event_type"></a>

### 事件类型　`int_event_type`

范围：平台统一　·　使用字段：`int_outbox_event.event_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `leave_approved` | 请假已批准 |
| `score_published` | 成绩已发布 |
| `bill_created` | 账单已生成 |
| `stock_confirmed` | 库存单据已确认 |

<a id="d-int_outbox_status"></a>

### 出站状态　`int_outbox_status`

范围：平台统一　·　使用字段：`int_outbox_event.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `pending` | 待发送 |
| `published` | 已发送 |
| `failed` | 失败 |
| `dead` | 死信 |

<a id="d-inv_handling_method"></a>

### 报损处理方式　`inv_handling_method`

范围：学校可扩展　·　使用字段：`inv_stock_order.handling_method_code`

| 取值编码 | 取值名称 |
|---|---|
| `scrap` | 报废 |
| `repair` | 维修 |
| `return_supplier` | 退回供应商 |
| `other` | 其他 |

<a id="d-inv_requisition_event_type"></a>

### 物资领用操作类型　`inv_requisition_event_type`

范围：平台统一　·　使用字段：`inv_material_requisition_event.event_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `submit` | 提交 |
| `approve` | 审批通过 |
| `reject` | 驳回 |
| `withdraw` | 撤回 |
| `issue` | 发放 |

<a id="d-inv_requisition_status"></a>

### 物资领用申请状态　`inv_requisition_status`

范围：平台统一　·　使用字段：`inv_material_requisition.status_code`、`inv_material_requisition_event.from_status_code`、`inv_material_requisition_event.to_status_code`

| 取值编码 | 取值名称 |
|---|---|
| `submitted` | 待审批 |
| `approved` | 待发放 |
| `rejected` | 已驳回 |
| `issued` | 已发放 |
| `withdrawn` | 已撤回 |

<a id="d-inv_source_doc_type"></a>

### 上游业务单据类型　`inv_source_doc_type`

范围：平台统一　·　使用字段：`inv_stock_order.source_doc_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `pur_order` | 采购订单 |
| `inv_requisition` | 领用申请 |
| `inv_lend_request` | 借用申请 |
| `mes_work_order` | 生产工单 |

<a id="d-inv_stock_direction"></a>

### 库存方向　`inv_stock_direction`

范围：平台统一　·　使用字段：`inv_stock_order_type.direction_code`

| 取值编码 | 取值名称 |
|---|---|
| `in` | 入库 |
| `out` | 出库 |
| `move` | 调拨 |
| `status` | 状态转换 |
| `adjust` | 调整 |

<a id="d-inv_stock_order_status"></a>

### 库存单据状态　`inv_stock_order_status`

范围：平台统一　·　使用字段：`inv_stock_order.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `draft` | 草稿 |
| `submitted` | 待审批 |
| `approved` | 已审批 |
| `confirmed` | 已确认 |
| `voided` | 已作废 |

<a id="d-inv_stock_status"></a>

### 库存状态　`inv_stock_status`

范围：平台统一　·　使用字段：`inv_stock_balance.stock_status_code`、`inv_stock_transaction.from_stock_status_code`、`inv_stock_transaction.to_stock_status_code`、`inv_stock_order_type.default_from_status_code`、`inv_stock_order_type.default_to_status_code`、`inv_stock_order_line.from_stock_status_code`、`inv_stock_order_line.to_stock_status_code`

| 取值编码 | 取值名称 |
|---|---|
| `available` | 可用 |
| `lent` | 借出 |
| `quarantine` | 待检 |
| `blocked` | 冻结 |
| `defective` | 不合格 |

<a id="d-inv_transaction_type"></a>

### 库存流水方向　`inv_transaction_type`

范围：平台统一　·　使用字段：`inv_stock_transaction.transaction_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `in` | 入库 |
| `out` | 出库 |
| `move` | 移位 |
| `status` | 状态转换 |
| `adjust` | 调整 |

<a id="d-inv_warehouse_type"></a>

### 仓库类型　`inv_warehouse_type`

范围：学校可扩展　·　使用字段：`inv_warehouse.warehouse_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `general` | 综合仓 |
| `raw_material` | 原料仓 |
| `finished_goods` | 成品仓 |
| `quarantine` | 待检仓 |

<a id="d-md_contact_purpose"></a>

### 联系方式用途　`md_contact_purpose`

范围：平台统一　·　使用字段：`md_person_contact.purpose_code`

| 取值编码 | 取值名称 |
|---|---|
| `notify` | 接收通知 |
| `emergency` | 紧急联系 |
| `general` | 一般联系 |

<a id="d-md_contact_type"></a>

### 联系方式类型　`md_contact_type`

范围：平台统一　·　使用字段：`md_person_contact.contact_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `mobile` | 手机 |
| `phone` | 固定电话 |
| `email` | 邮箱 |
| `wechat` | 微信 |
| `home_address` | 家庭住址 |
| `household_address` | 户籍地址 |

<a id="d-md_currency"></a>

### 币种　`md_currency`

范围：平台统一　·　使用字段：`fee_standard.currency_code`、`fee_bill.currency_code`、`fee_payment.currency_code`、`inv_stock_order.currency_code`

| 取值编码 | 取值名称 |
|---|---|
| `CNY` | 人民币 |

<a id="d-md_gender"></a>

### 性别　`md_gender`

范围：平台统一　·　使用字段：`md_person.gender_code`

| 取值编码 | 取值名称 |
|---|---|
| `male` | 男 |
| `female` | 女 |
| `unknown` | 未说明 |

<a id="d-md_identity_type"></a>

### 证件类型　`md_identity_type`

范围：平台统一　·　使用字段：`md_person_pii.identity_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `id_card` | 居民身份证 |
| `passport` | 护照 |
| `hk_macao_pass` | 港澳居民来往内地通行证 |
| `taiwan_pass` | 台湾居民来往大陆通行证 |
| `residence_permit` | 外国人永久居留身份证 |

<a id="d-md_organization_type"></a>

### 外部机构类型　`md_organization_type`

范围：平台统一　·　使用字段：`md_organization.organization_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `school` | 学校 |
| `enterprise` | 企业 |
| `government` | 政府机关 |
| `supplier` | 供应商 |
| `other` | 其他 |

<a id="d-md_party_type"></a>

### 主体类型　`md_party_type`

范围：平台统一　·　使用字段：`md_party.party_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `person` | 自然人 |
| `organization` | 机构 |

<a id="d-md_settlement_cycle"></a>

### 结算周期　`md_settlement_cycle`

范围：学校可扩展　·　使用字段：`md_supplier.settlement_cycle_code`

| 取值编码 | 取值名称 |
|---|---|
| `per_order` | 按单 |
| `monthly` | 月结 |
| `quarterly` | 季结 |

<a id="d-md_settlement_method"></a>

### 结算方式　`md_settlement_method`

范围：学校可扩展　·　使用字段：`md_supplier.settlement_method_code`

| 取值编码 | 取值名称 |
|---|---|
| `bank_transfer` | 银行转账 |
| `cash` | 现金 |
| `online` | 线上支付 |

<a id="d-md_unit"></a>

### 计量单位　`md_unit`

范围：平台统一　·　使用字段：`md_item.unit_code`、`md_item.sub_unit_code`、`inv_stock_order_line.unit_code`、`inv_material_requisition_line.unit_code_snapshot`、`asset_location_item.unit_code_snapshot`、`asset_handover_line.unit_code_snapshot`

| 取值编码 | 取值名称 |
|---|---|
| `piece` | 件 |
| `box` | 箱 |
| `pack` | 包 |
| `set` | 套 |
| `ream` | 令 |
| `bottle` | 瓶 |
| `kg` | 千克 |
| `meter` | 米 |

<a id="d-ntf_channel"></a>

### 通知渠道　`ntf_channel`

范围：平台统一　·　使用字段：`ntf_scene_channel.channel_code`、`ntf_template.channel_code`、`ntf_preference.channel_code`、`ntf_channel_binding.channel_code`、`ntf_delivery_log.channel_code`

| 取值编码 | 取值名称 |
|---|---|
| `in_app` | 站内信 |
| `wechat_service` | 微信服务号 |
| `wechat_miniapp_subscribe` | 小程序订阅消息 |
| `sms` | 短信 |
| `email` | 邮件 |

<a id="d-ntf_delivery_status"></a>

### 投递状态　`ntf_delivery_status`

范围：平台统一　·　使用字段：`ntf_delivery_log.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `pending` | 待发送 |
| `sent` | 已发送 |
| `failed` | 失败 |
| `skipped` | 已跳过 |

<a id="d-ntf_event_status"></a>

### 事件处理结果　`ntf_event_status`

范围：平台统一　·　使用字段：`ntf_event_log.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `processed` | 已处理 |
| `skipped` | 已跳过 |
| `failed` | 失败 |

<a id="d-ntf_fallback_policy"></a>

### 渠道降级策略　`ntf_fallback_policy`

范围：平台统一　·　使用字段：`ntf_scene.fallback_policy_code`

| 取值编码 | 取值名称 |
|---|---|
| `none` | 不降级 |
| `all` | 全部渠道 |

<a id="d-ntf_notice_status"></a>

### 公告状态　`ntf_notice_status`

范围：平台统一　·　使用字段：`ntf_notice.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `draft` | 草稿 |
| `published` | 已发布 |
| `offline` | 已下线 |

<a id="d-ntf_notice_type"></a>

### 公告类型　`ntf_notice_type`

范围：学校可扩展　·　使用字段：`ntf_notice.notice_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `notice` | 通知 |
| `announcement` | 公告 |

<a id="d-ntf_notification_status"></a>

### 通知状态　`ntf_notification_status`

范围：平台统一　·　使用字段：`ntf_notification.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `created` | 已创建 |
| `cancelled` | 已取消 |

<a id="d-ntf_provider"></a>

### 通知服务商　`ntf_provider`

范围：平台统一　·　使用字段：`auth_identity.provider`、`ntf_channel_binding.provider_code`、`ntf_delivery_log.provider_code`

| 取值编码 | 取值名称 |
|---|---|
| `wechat` | 微信 |
| `aliyun_sms` | 阿里云短信 |
| `smtp` | 邮件服务 |

<a id="d-ntf_recipient_status"></a>

### 阅读状态　`ntf_recipient_status`

范围：平台统一　·　使用字段：`ntf_recipient.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `unread` | 未读 |
| `read` | 已读 |
| `archived` | 已归档 |

<a id="d-ntf_route_org_scope"></a>

### 通知组织范围　`ntf_route_org_scope`

范围：平台统一　·　使用字段：`ntf_route.org_scope_code`

| 取值编码 | 取值名称 |
|---|---|
| `none` | 不限 |
| `event_organization` | 事件所属组织 |

<a id="d-ntf_severity"></a>

### 重要程度　`ntf_severity`

范围：平台统一　·　使用字段：`ntf_scene.severity_code`、`ntf_notification.severity_code`

| 取值编码 | 取值名称 |
|---|---|
| `normal` | 普通 |
| `important` | 重要 |
| `urgent` | 紧急 |

<a id="d-ntf_target_type"></a>

### 接收对象类型　`ntf_target_type`

范围：平台统一　·　使用字段：`ntf_notice_target.target_type_code`、`ntf_route.target_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `all` | 全部 |
| `role` | 角色 |
| `user` | 用户 |
| `permission` | 权限 |
| `actor` | 业务相关人 |

<a id="d-sys_data_scope"></a>

### 数据范围　`sys_data_scope`

范围：平台统一　·　使用字段：`sys_role.data_scope_code`、`sys_role_permission.data_scope_code`

| 取值编码 | 取值名称 |
|---|---|
| `all` | 全部 |
| `organization` | 本组织 |
| `department` | 本部门 |
| `self` | 本人 |
| `related` | 关联关系（如班主任与本班学生、家长与子女） |

<a id="d-sys_menu_type"></a>

### 菜单类型　`sys_menu_type`

范围：平台统一　·　使用字段：`sys_menu.menu_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `directory` | 目录 |
| `menu` | 菜单 |
| `button` | 按钮 |

<a id="d-sys_miniapp_portal"></a>

### 小程序门户　`sys_miniapp_portal`

范围：平台统一　·　使用字段：`sys_miniapp_menu.portal_code`

| 取值编码 | 取值名称 |
|---|---|
| `student` | 学生 |
| `parent` | 家长 |
| `teacher` | 教师 |
| `staff` | 科室 |
| `principal` | 校长 |

<a id="d-sys_module"></a>

### 系统模块　`sys_module`

范围：平台统一　·　使用字段：`sys_permission.module_code`、`ntf_scene.module_code`、`ntf_notification.source_module_code`、`audit_operation_log.module_code`、`int_outbox_event.producer_module_code`

| 取值编码 | 取值名称 |
|---|---|
| `system` | 系统管理 |
| `education` | 教务 |
| `student_affairs` | 学生事务 |
| `admission` | 招生 |
| `fee` | 收费 |
| `inventory` | 物资 |
| `workflow` | 审批 |
| `notify` | 通知 |
| `knowledge` | 企业知识库 |

<a id="d-sys_open_target"></a>

### 打开方式　`sys_open_target`

范围：平台统一　·　使用字段：`sys_menu.open_target_code`

| 取值编码 | 取值名称 |
|---|---|
| `self` | 当前页 |
| `blank` | 新窗口 |
| `iframe` | 内嵌 |

<a id="d-sys_org_access_mode"></a>

### 组织访问方式　`sys_org_access_mode`

范围：平台统一　·　使用字段：`sys_user.org_access_mode_code`

| 取值编码 | 取值名称 |
|---|---|
| `primary_only` | 仅主组织 |
| `assigned` | 授权的组织 |
| `all` | 全部组织 |

<a id="d-sys_org_type"></a>

### 组织类型　`sys_org_type`

范围：平台统一　·　使用字段：`sys_org.org_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `group` | 集团 |
| `school` | 学校 |
| `campus` | 校区 |

<a id="d-sys_setting_group"></a>

### 参数分组　`sys_setting_group`

范围：平台统一　·　使用字段：`sys_setting.setting_group_code`

| 取值编码 | 取值名称 |
|---|---|
| `security` | 安全 |
| `notify` | 通知 |
| `education` | 教务 |
| `fee` | 收费 |
| `inventory` | 物资 |
| `ai` | 智能体 |

<a id="d-sys_user_org_access_type"></a>

### 组织授权类型　`sys_user_org_access_type`

范围：平台统一　·　使用字段：`sys_user_org.access_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `primary` | 主组织 |
| `assigned` | 额外授权 |

<a id="d-sys_value_type"></a>

### 参数值类型　`sys_value_type`

范围：平台统一　·　使用字段：`sys_setting.value_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `string` | 文本 |
| `number` | 数值 |
| `boolean` | 是否 |
| `json` | 结构化 |

<a id="d-wf_action"></a>

### 审批动作　`wf_action`

范围：平台统一　·　使用字段：`wf_task_action.action_code`

| 取值编码 | 取值名称 |
|---|---|
| `submit` | 提交 |
| `approve` | 同意 |
| `reject` | 驳回 |
| `return` | 退回 |
| `transfer` | 转办 |
| `add_sign` | 加签 |
| `withdraw` | 撤回 |
| `cc` | 抄送 |
| `comment` | 评论 |

<a id="d-wf_approval_mode"></a>

### 多人审批方式　`wf_approval_mode`

范围：平台统一　·　使用字段：`wf_task.approval_mode_code`

| 取值编码 | 取值名称 |
|---|---|
| `single` | 单人 |
| `any` | 任一人通过 |
| `all` | 全部通过 |

<a id="d-wf_assignee_type"></a>

### 审批人类型　`wf_assignee_type`

范围：平台统一　·　使用字段：`wf_task.assignee_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `user` | 指定用户 |
| `department_manager` | 部门负责人 |
| `business_owner` | 业务负责人 |
| `initiator_leader` | 发起人上级 |
| `permission` | 拥有权限的用户 |
| `starter` | 发起人本人 |
| `starter_select` | 发起人自选 |

<a id="d-wf_business_type"></a>

### 审批业务类型　`wf_business_type`

范围：学校可扩展　·　使用字段：`wf_definition.business_type_code`、`wf_instance.business_type_code`、`wf_cc_record.business_type_code`、`ntf_notification.business_type_code`、`ntf_event_log.business_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `student_leave` | 学生请假 |
| `student_exit_asset_check` | 学生离校资产核查 |
| `schedule_change` | 调代课 |
| `score_change` | 成绩修改 |
| `fee_waiver` | 收费减免 |
| `fee_refund` | 退费 |
| `inventory_order` | 库存单据 |
| `registration_change` | 学籍异动 |

<a id="d-wf_cc_type"></a>

### 抄送对象类型　`wf_cc_type`

范围：平台统一　·　使用字段：`wf_cc_record.cc_type_code`

| 取值编码 | 取值名称 |
|---|---|
| `user` | 用户 |
| `department_manager` | 部门负责人 |
| `business_owner` | 业务负责人 |
| `initiator_leader` | 发起人上级 |
| `permission` | 拥有权限的用户 |
| `starter` | 发起人本人 |
| `starter_select` | 发起人自选 |

<a id="d-wf_definition_version_status"></a>

### 流程版本状态　`wf_definition_version_status`

范围：平台统一　·　使用字段：`wf_definition_version.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `draft` | 草稿 |
| `published` | 已发布 |
| `offline` | 已下线 |

<a id="d-wf_instance_status"></a>

### 流程实例状态　`wf_instance_status`

范围：平台统一　·　使用字段：`wf_instance.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `running` | 进行中 |
| `completed` | 已完成 |
| `rejected` | 已驳回 |
| `cancelled` | 已撤销 |

<a id="d-wf_read_status"></a>

### 阅读状态　`wf_read_status`

范围：平台统一　·　使用字段：`wf_cc_record.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `unread` | 未读 |
| `read` | 已读 |

<a id="d-wf_task_outcome"></a>

### 审批结果　`wf_task_outcome`

范围：平台统一　·　使用字段：`wf_task.outcome_code`

| 取值编码 | 取值名称 |
|---|---|
| `approved` | 同意 |
| `rejected` | 驳回 |
| `returned` | 退回 |

<a id="d-wf_task_status"></a>

### 审批任务状态　`wf_task_status`

范围：平台统一　·　使用字段：`wf_task.status_code`

| 取值编码 | 取值名称 |
|---|---|
| `pending` | 待处理 |
| `completed` | 已处理 |
| `cancelled` | 已取消 |
