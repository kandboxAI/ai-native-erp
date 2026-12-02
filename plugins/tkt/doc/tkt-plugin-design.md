# TKT 通用工单插件与 Core 待办 / AI 自动验收设计（评审稿）

> 状态：已按本设计实现首版插件与迁移；业务集成和生产验收仍需在目标租户数据库执行。  
> 日期：2026-12-01

## 1. 结论摘要

| 事项 | 决策 |
| --- | --- |
| 工单归属 | 新建独立 L2 插件 tkt，不放入 core、mini 或行业插件。 |
| 插件依赖 | tkt 不依赖 inv；Core 是隐式底座。 |
| 工单定位 | tkt 是通用工单系统，可承载报修、服务请求、巡检整改、IT 支持和行政事项。 |
| 主表 | 统一使用 tkt_ticket，不创建或继续使用 tkt_repair_order。 |
| 工单事件 | 使用追加式 tkt_ticket_event 保存状态变更、进度和系统动作。 |
| 人员分配 | 使用 tkt_ticket_assignment 表达负责人、协作人和验收人；建单后给对应员工发 Core 待办。 |
| 工单类型 | 使用 tkt_ticket_type 配置类型、字段方案、状态方案、待办策略和自动检查策略。 |
| 待办归属 | sys_todo、sys_todo_assignee 继续由 Core 拥有，不新建 tkt_todo。 |
| AI 自动检查 | 每个可办理待办创建时都生成自动检查配置。AI 根据受控检查计划和业务证据判断是否完成；策略允许时，即使办理人没有手工确认，也可以自动完成待办。 |
| Mini 接入 | 使用 core + tkt + mini 组合；不把工单表复制到 mini_*，也不强制安装 inv。 |
| MES 边界 | MES 生产工单继续属于 mes，使用 mes_work_order，不与通用工单混表。 |

核心原则：统一待办能力和工单协议，不把所有业务事实压缩进一张含大量空字段的万能表。tkt_ticket 是统一工单主表，具体业务通过工单类型、事件、扩展字段和受控适配器表达。

## 2. 设计依据与插件边界

### 2.1 当前 osnative

- Core 已实现 SysTodo、SysTodoAssignee、TodoType 注册协议和待办生命周期服务。
- Inv 是独立库存与资产插件；tkt 不引用 Inv 的 ORM 表、Repository 或迁移。
- Mini 是业务套件，不承担跨业务事实表。
- MES 生产工单和工序继续由 MES 自己负责。

参考：[Core 数据库设计](foundation-platform/core-database-design.md)、[数据库命名规范](foundation-platform/database-naming-convention.md)、[Core 待办模型](../backend/app/modules/todo/models.py)、[待办注册协议](../backend/app/modules/todo/registry.py)。

### 2.2 目标插件清单

建议清单：

    source_layout = "contained"
    key = "tkt"
    name = "通用工单"
    layer = "L2"
    version = "0.1.0"
    requires = []
    module_codes = ["ticket"]
    module_names = ["tkt"]
    table_prefixes = ["tkt_"]
    routers = ["app.modules.tkt.api:router"]
    ai_providers = []
    migration_base = "core"
    migration_location = "alembic/versions/plugins/tkt"

requires = [] 表示 tkt 不依赖 inv。账号、组织、权限、附件、通知、待办和 AI 基础设施仍由 Core 提供。

education_web 的维修工单代码只作为兼容来源：[repair_order/models.py](/Users/qdev/git/edu/education_web/plugins/edu/backend/app/modules/repair_order/models.py)、[repair_order/service.py](/Users/qdev/git/edu/education_web/plugins/edu/backend/app/modules/repair_order/service.py)。新插件不能把它直接复制为 tkt_repair_order。

### 2.3 tkt 不依赖 inv 的关联方式

通用工单可能关联资产、房间、软件服务、合同或其他业务对象。tkt_ticket 不声明跨插件外键，使用受控多态引用：

    related_object_type_code
    related_object_id
    related_object_no_snapshot
    related_object_name_snapshot
    source_plugin_key

当 inv 启用时，tkt 可以通过 Inv 公开 Service 校验资产和跳转详情；没有 inv 时，工单仍可使用自由对象引用、位置描述或文字说明创建。

## 3. 通用工单数据模型

### 3.1 tkt_ticket：工单主表

一行代表一个通用工单，不限定为维修工单。

| 分组 | 字段 |
| --- | --- |
| 标识 | id、org_id、ticket_no、ticket_type_code |
| 内容 | title、description、priority_code、category_code、source_code |
| 发起人 | requester_user_id、requester_name_snapshot、requester_department_name_snapshot |
| 外部关联 | source_plugin_key、source_object_type_code、source_object_id、related_object_type_code、related_object_id、对象快照 |
| 位置与联系 | location_text、contact_name、contact_phone |
| 状态 | status_code、current_owner_user_id、due_at、started_at、completed_at、closed_at |
| 审计 | version_no、created_at、created_by、updated_at、updated_by、flex_form |

约束：ticket_no 在组织内唯一；外部对象 ID 不声明数据库外键；状态更新使用 version_no 乐观锁并追加事件；current_owner_user_id 只是当前负责人快照，真实分配以 tkt_ticket_assignment 为准。

### 3.2 tkt_ticket_type：工单类型

一行代表一个工单类型，例如 repair、facility_request、it_support、inspection_rectification。

    id、org_id、type_code、type_name、description
    status_scheme_code、field_schema、workflow_key
    todo_policy_key、automation_policy_key
    is_active、created_at、created_by、updated_at、updated_by、flex_form

平台内置类型可以由代码注册，租户自定义类型可以落表；二者统一解析为 ticket_type_code。

### 3.3 tkt_ticket_assignment：人员分配

    id、org_id、ticket_id、user_id、role_code
    is_primary、assignment_round、assigned_at、released_at
    user_name_snapshot、department_name_snapshot
    created_at、created_by、updated_at、updated_by、flex_form

role_code 至少支持 owner、collaborator、reviewer。每个分配轮次只能有一个有效主负责人和一个有效验收人，但可以有多个协作人。

### 3.4 tkt_ticket_event：事件和进度

一行代表一个不可变事件，替代维修专用的 repair_progress：

    id、org_id、ticket_id、event_type_code
    from_status_code、to_status_code
    actor_user_id、actor_name_snapshot
    note、payload、event_source_code
    created_at、created_by

事件类型可以包括 created、assigned、accepted、progressed、submitted、reviewed、reopened、cancelled、closed 和 auto_verified。事件只追加，不覆盖历史。

### 3.5 tkt_ticket_comment：评论

    id、org_id、ticket_id、author_user_id、author_name_snapshot
    visibility_code、content、created_at、created_by、flex_form

评论与状态事件分开；评论不自动改变工单状态，状态变化必须追加 tkt_ticket_event。附件继续使用 Core 的 file_attachment，不新建 tkt 附件表。

## 4. 状态流转与建单事务

基础状态建议为：

    draft → open → assigned → in_progress → pending_review → completed → closed
      └──────────────→ cancelled
      └──────────────→ rejected
    pending_review ──→ in_progress   （退回处理）
    completed ───────→ in_progress   （复开）

工单类型可以裁剪状态，但不能绕过事件、权限、数据范围和来源行锁。类型适配器负责定义具体动作，例如维修类型的转外派、IT 类型的转技术组和巡检类型的复核。

创建工单必须在一个业务事务中完成：

1. 校验类型、组织范围、请求数据和负责人；
2. 创建 tkt_ticket；
3. 创建 tkt_ticket_assignment；
4. 追加 created、assigned 事件；
5. 调用 Core 待办服务，为对应员工发布待办；
6. 为每个新待办生成自动检查配置；
7. 提交事务。

步骤失败时，工单、分配、事件和待办全部回滚。通知属于提交后的异步副作用，失败进入重试，不回滚工单。

## 5. Core 待办接入

### 5.1 待办类型

不新建 tkt_todo。工单使用 Core 的 sys_todo 和 sys_todo_assignee：

| 待办类型 | 来源状态 | 接收人 | 完成条件 |
| --- | --- | --- | --- |
| ticket.handling | assigned / in_progress | 主负责人和必要协作人 | 业务处理完成，或 AI 自动检查确认完成 |
| ticket.review | pending_review | 验收人/申请人 | 审核通过，或该类型允许 AI 自动验收并有充分证据 |

同一工单同一分配轮次使用一个 SysTodo，多人写入多个 SysTodoAssignee。转派时刷新分配，不重复创建待办；复开工单时使用新的 dedup_key 创建新轮次。

待办 present、execute 和 sources 处理器必须重新检查工单权限、组织范围、当前状态和人员角色。待办只是入口，不能代替工单业务动作。

### 5.2 创建工单即发待办

建单必须明确提供有效主负责人，或由工单类型的分派规则解析出至少一名有效员工。无法解析负责人时，不得静默创建无人负责的工单；应返回分派错误，或进入明确的 routing 状态并创建管理员分派待办。

负责人被禁用、撤权或离职时，后台扫描应重新分派或创建升级待办。工单创建和待办发布必须使用 Core 的生命周期服务，禁止直接写 sys_todo。

## 6. 每个待办的 AI 自动检查能力

### 6.1 设计原则

每个可办理待办创建时都必须生成自动检查配置。AI 不直接执行任意 SQL、shell 或模型生成代码，而是：

1. 待办类型提供受控的检查模板和证据读取器；
2. 为每个待办实例化一份检查配置；
3. AI 根据结构化证据输出判断；
4. 只有策略允许时，调用业务处理器自动完成待办。

### 6.2 Core 自动检查表

这些表属于 Core，因为审批、库存签收、请假和工单都可以使用相同能力。

#### sys_todo_automation

一行对应一个待办的检查配置：

    id、org_id、todo_id、todo_type_key
    checker_key、policy_code、trigger_code
    plan_version、plan_json、is_enabled
    last_run_at、next_run_at
    created_at、created_by、updated_at、updated_by、flex_form

policy_code：advisory（只建议）、auto_complete（允许自动完成）、human_required（必须人工确认）。plan_json 只能引用已注册检查器、字段路径、查询范围和规则，不能保存任意可执行代码。

#### sys_todo_automation_run

一行代表一次检查执行：

    id、org_id、automation_id、trigger_code
    status_code、decision_code、confidence
    model_key、prompt_version、started_at、finished_at
    result_summary、error_code、created_at、created_by

status_code 至少包括 queued、running、passed、failed、inconclusive 和 error；decision_code 至少包括 complete、not_complete 和 needs_human。

#### sys_todo_automation_evidence

一行代表一次判断使用的业务证据：

    id、org_id、run_id
    evidence_type_code、source_plugin_key、source_type_code、source_id
    content_snapshot、evidence_hash、is_sufficient
    created_at、created_by

证据可以来自业务状态、事件、附件解析结果、外部系统回执或评论。敏感内容必须脱敏，AI 只能读取当前租户和用户数据范围内的内容。

### 6.3 sys_todo 的完成来源审计

在 sys_todo 增加：

    completion_source_code   user / business_event / ai_check / system
    completion_check_run_id  nullable，引用 sys_todo_automation_run.id

AI 自动完成时：

- status_code = completed；
- completed_by = NULL；
- completion_source_code = ai_check；
- completion_check_run_id 指向通过的检查运行；
- 追加待办审计和业务来源的 auto_verified 事件。

不能只用 completed_by is null 判断自动完成来源。

### 6.4 自动检查流程

    创建/更新业务对象
        ↓
    创建 Core 待办 + 自动检查配置
        ↓
    事件触发 / 定时扫描 / 手工检查
        ↓
    受控检查器读取证据
        ↓
    AI 输出 complete / not_complete / needs_human
        ↓
    通过且策略允许？ ─ 否 → 保持 pending，提示人工
        │
       是
        ↓
    锁定来源对象和待办，重新校验状态
        ↓
    调用 TodoType 的 auto_complete 处理器
        ↓
    记录完成来源、检查运行、证据和事件

AI 只能提出结构化判定，不能直接修改 sys_todo.status_code 或 tkt_ticket.status_code。最终变更必须经过注册的业务处理器，并使用与人工办理相同的权限、数据范围、业务锁和状态校验。

### 6.5 tkt 的检查示例

ticket.handling 可以检查：

- 工单是否已离开 assigned / in_progress；
- tkt_ticket_event 是否存在明确完成动作；
- 工单类型要求的评论、附件或外部回执是否存在；
- 必填字段是否齐全；
- 是否存在复开、驳回或新的未处理事件。

若已有明确业务完成事件，即使员工没有点击“完成待办”，AI 可以将处理待办以 ai_check 来源完成。若只有模糊评论、证据不足或状态仍在处理中，必须返回 needs_human。

ticket.review 默认使用 human_required。只有工单类型明确声明允许自动验收，并且有结构化证据时，才允许 auto_complete。AI 自动完成待办不等于自动关闭工单，工单是否完成仍由类型策略决定。

### 6.6 并发和可恢复性

- AI 与人工同时办理时使用固定锁序：来源工单锁 → 待办锁；后提交者重新读取状态并幂等返回。
- 工单复开、负责人变更或证据失效时，业务事件必须重新打开待办或创建新一轮待办。
- AI 判断为 inconclusive、模型超时或数据范围不完整时，保持待办未完成。
- AI 自动完成可以被人工复核和纠正，但不能删除原检查运行和证据。
- 模型、提示词、检查计划版本和证据摘要必须留痕，便于审计和复现。

## 7. education_web 兼容迁移

旧维修实现只作为迁移来源：

| 旧概念 | 新模型 |
| --- | --- |
| repair_order 主记录 | tkt_ticket，ticket_type_code = repair |
| repair_progress | tkt_ticket_event |
| 处理人/验收人字段 | tkt_ticket_assignment 的 owner / reviewer |
| 资产关联字段 | related_object_type_code = asset + related_object_id，无 inv 外键 |
| 报修受理待办 | ticket.handling |
| 报修验收待办 | ticket.review |

若历史库存在 tkt_repair_order 或其他旧维修表，执行一次性迁移到 tkt_ticket、tkt_ticket_event、tkt_ticket_assignment 和 Core 待办映射。新代码只读写通用表；新安装不创建 tkt_repair_order。

迁移时必须保存旧 ID 到新 ID 的映射。若要保持历史待办 source_id 和外部链接稳定，应让新 tkt_ticket.id 继承旧主记录 ID；否则必须提供明确的兼容映射，不能静默改变待办来源。

## 8. Mini 与鲲达智能体接入

    mini 基础套件：core + mini
    tkt 工单套件：core + tkt + mini

inv 是可选集成，不出现在 tkt 套件必要依赖中。鲲达智能体只能通过 tkt 注册的 Service / AI provider 读取当前用户有权限的工单、待办、事件和自动检查结果；不得直接查询 tkt_* 或 sys_todo_* 表，也不能绕过待办处理器修改状态。

## 9. 实施计划与验收标准

1. 创建 plugins/tkt/、清单、模块目录、前端清单和独立迁移目录，确认不声明 inv 依赖。
2. 实现 tkt_ticket、tkt_ticket_type、tkt_ticket_assignment、tkt_ticket_event、tkt_ticket_comment。
3. 实现工单类型注册、字段校验、状态方案、动作处理器和多态对象适配器。
4. 接入 ticket.handling、ticket.review，确保建单与发待办在同一事务内完成。
5. 在 Core 增加自动检查配置、运行、证据和完成来源审计；扩展 TodoType 检查器协议。
6. 将 education_web 维修工单迁移为 ticket_type_code = repair，不复制 tkt_repair_order。
7. 提供 core + tkt + mini 套件并接入管理端、小程序和鲲达智能体。
8. 验证建单发待办、转派、人工完成、AI 自动完成、证据不足、复开、权限撤回、并发和租户隔离。

验收必须满足：

- tkt 可以在没有 inv 的环境中安装、启动、建单、分派、办理和关闭；
- 新安装只创建 tkt_ticket 等通用表，不创建 tkt_repair_order；
- 每个工单待办都存在 sys_todo_automation 配置和可追溯的检查运行；
- AI 证据充分且策略允许时，待办可在没有人工确认的情况下以 completion_source_code = ai_check 完成；
- AI 证据不足或结论不确定时，待办保持 pending，不得自动关闭；
- AI 不得直接修改工单或待办状态，所有自动完成都经过注册处理器、权限校验和来源锁；
- 人工完成、AI 完成、业务事件完成三种来源可以在审计中明确区分；
- MES 的 mes_work_order、工序和生产排程不受 tkt 影响。

## 10. 评审重点

1. 是否确认 tkt 完全不依赖 inv，并使用多态关联承载资产/设备等外部对象？
2. 是否确认 tkt_ticket 是唯一规范主表，不再以 tkt_repair_order 作为新表或兼容主表？
3. 是否确认创建工单即给对应员工发待办，没有有效负责人的工单必须进入显式分派流程？
4. 是否确认 AI 可以在 auto_complete 策略下完成待办，但必须保留检查运行、证据和完成来源？
5. 是否确认 ticket.review 默认人工验收，只有类型明确允许并有结构化证据时才开放 AI 自动验收？
