# mini ER 图构造规则

本文档记录 `er-diagram.html` 的唯一构造规则。ER 图不是旧版 core/教育设计文档的复制品，而是由当前 PostgreSQL 目录生成的 mini 数据模型快照。

关联页面：[er-diagram.html](./er-diagram.html)

## 1. 数据来源与范围

- 生成器：`tools/gen_mini_er.py`。
- 数据库：`erp_foundation`（本地默认值，可通过参数替换）。
- 租户业务 schema：当前开发环境为 `t_mini`；生成器通过 `--tenant-schema` 支持其他 `t_<tenant>` schema。
- `public` 只纳入 `auth_*` 认证与租户目录表。
- 排除迁移/模型版本元数据：`auth_alembic_version`、`auth_model_version`、`alembic_version`、`sys_model_*_version`。
- 表、字段、主键、外键、可空性和数据库注释全部读取 PostgreSQL 系统目录；不得从旧版 `dd_spec.py`、旧表清单或字段名推测关系。
- 当前本地快照的数量必须从 `t_mini` 与 `public` 的系统目录实时计算，不能写死；重新生成后应以命令输出为准。

## 2. mini 的物理命名兼容规则

- 页面展示 PostgreSQL 中的真实英文表名，不做别名改写。
- `mini_*` 是 mini 新库唯一的物理业务表前缀，业务表必须位于 `t_mini` schema；不保留旧兼容前缀。
- 表标题格式为 `english_table_name（中文名）`。中文名优先取 PostgreSQL 表注释第一个短句，没有注释时只显示英文表名。
- 跨领域实体追加 `，其他领域`；schema 仍在字段详情中明确显示。

## 3. 领域映射

领域映射必须覆盖生成范围内的每一张表。发现未归类表时，生成器必须报错，不得静默塞入 `other` 或默认领域。

| 标识 | 业务领域 | 归属规则 |
| --- | --- | --- |
| `auth` | 登录认证与租户目录 | `public.auth_*` |
| `org` | 组织 | `sys_org`、`sys_department`、`sys_position`、`sys_setting` |
| `rbac` | 用户与权限 | `sys_user*`、`sys_role*`、`sys_menu*`、`sys_permission` |
| `dict` | 数据字典 | `sys_dict`、`sys_dict_item` |
| `person` | 人员与主体 | `md_*` |
| `hr` | 人事与工资 | `mini_employee*`、考勤、薪资、工资册、社保、公积金、个税和发薪参数 |
| `project` | 项目与回款 | `mini_project*`、合同、项目成本、回款计划、实际收款、导入来源行 |
| `finance` | 资金与费用 | `mini_account*`、余额、资金流水、固定成本、借款、偿还、费用报销 |
| `expense` | 员工报销与软件费用 | `mini_employee_expense_*`、`mini_software_claim*`、自定义字段 |
| `workflow` | 审批流程 | `wf_*` |
| `notify` | 通知与公告 | `ntf_*` |
| `ai` | AI 资源检索 | `ai_*` |
| `platform` | 平台底座 | 文件、出站事件、操作日志、定时任务和通用待办 |

`sys_org` 只归属 `org`，`sys_user` 只归属 `rbac`，`md_party` 只归属 `person`。其他领域的初始图不自动带入这三张核心表，但关系选择面板仍必须允许手动加入。

## 4. 字段显示规则

ER 实体只显示有业务含义的字段，每行包含：短类型、英文列名、最多 8 个汉字的短注释。

- 字段注释优先使用 PostgreSQL `COMMENT`。
- 清理换行和多余空白；遇到冒号、分号、逗号、句号等分隔符时只取第一短句；没有注释时用字段名兜底。
- Mermaid 字段类型按以下规则归一化：`character varying`/`character`/`text` → `text`；`timestamp*` → `timestamp`；`numeric`/`decimal` → `numeric`；`double precision`/`real` → `number`；整数类型 → `integer`；布尔 → `boolean`；`json`/`jsonb` → `json`；日期/时间/UUID 保持 `date`/`time`/`uuid`。
- 主键追加 `PK`，业务外键追加 `FK`；主键优先显示 `PK`。
- 以下统一审计、软删除和扩展字段永不出现在 Mermaid 字段行中：`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`、`deleted_by`、`operator_id`、`flex_form`。
- 字段详情面板是完整目录视图，必须显示所有字段，包括上述统一字段、数据库原始类型、约束、可空性和完整注释。
- 初始图和动态“加入图”必须使用同一套过滤逻辑，不能因动态渲染重新出现统一字段。

## 5. 主键、外键和连线

- 关系只来自 PostgreSQL 已声明的真实外键，不能按 `*_id`、`org_id` 等命名猜测。
- 外键标签使用源表英文字段名；同一源表、目标表、字段组合只绘制一次。
- 非空外键使用必选的多端基数，允许为空的外键使用可选的多端基数。
- 统一审计动作人字段（包括这些字段上声明的外键）不绘制，避免审计关系淹没业务关系；它们仍在字段详情中可查。
- `ON DELETE` 等完整约束细节以字段详情/数据库为准，ER 连线只负责表达实体依赖。

## 6. 每个领域的初始图

- 每个领域独立生成一个 Mermaid `erDiagram`，初始包含本领域全部表。
- 本领域表通过业务外键直接指向的跨领域表可以出现在初始图中；跨领域表初始只显示紧凑节点，不展开字段。
- `sys_org`、`sys_user`、`md_party` 遵循第 3 节的归属例外，不因被引用而自动出现于其他领域。
- 初始图只绘制当前可见实体两端都存在的业务外键。
- 总览只显示 13 个领域及领域间依赖，不展开实体表字段。

## 7. 交互规则

点击领域图中的实体后：

- 显示该表完整字段详情，顺序保持 PostgreSQL 目录顺序。
- 显示该表的直接业务外键关联表，并标明英文表名、中文名、方向、字段和所属领域。
- 已在当前图中的关联表可“从图中删除”；未在图中的关联表可“加入图”。加入后展开字段；删除后同步移除相关连线。
- 关系操作只影响当前领域图；其他领域保持独立状态。
- “关闭”只关闭关系面板；“恢复初始视图”恢复该领域的初始实体集合和字段展开状态。
- 图表提供“原始大小 / 适应宽度”切换，图容器允许横向滚动。

## 8. 生成与校验

在本地 Docker PostgreSQL 已启动时：

```bash
python3 plugins/mini/docs/data-dictionary/tools/gen_mini_er.py \
  --container ai-native-erp-postgres-1 \
  --database erp_foundation \
  --db-user erp \
  --tenant-schema t_mini \
  --output plugins/mini/docs/data-dictionary/er-diagram.html
```

生成后至少检查：

- 输出统计来自当前目录，且 13 个领域全部有明确映射；
- HTML 含 1 个总览和 13 个领域面板；
- 页面实体 ID、领域映射和 Mermaid 内容不再包含旧 `t_edu`、`edu_*`、`hr_*` 教育模型表；数据库注释中的历史示例文字可以原样保留。
- Mermaid 初始字段和动态加入字段都不包含统一字段；
- 关系选择、加入、删除、恢复初始视图和字段详情功能存在；
- `python3 -m py_compile plugins/mini/docs/data-dictionary/tools/gen_mini_er.py` 通过；
- `git diff --check` 通过。

## 9. 相对旧 core/教育版规则的更新

本次更新的关键规则是：

1. 数据源从旧教育版设计清单和 `t_edu*` 快照改为当前 `erp_foundation.t_mini` 与 `public` 的实时 PostgreSQL 目录。
2. 业务领域从 24 个教育领域改为 mini 实际使用的 13 个领域，并规定 `mini_*` 为新库唯一物理表前缀。
3. 版本元数据表和统一审计动作人关系从业务 ER 图排除，但完整字段仍保留在详情面板。
4. 增加“未归类表必须报错”规则，避免未来新增 mini 表被静默放错领域。
5. 生成入口改为 `tools/gen_mini_er.py`；旧 `gen_dd.py`/`dd_spec.py` 仅作为历史教育设计资料，不再是 mini ER 图的数据来源。
