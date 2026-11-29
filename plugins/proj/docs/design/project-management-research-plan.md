# 公司项目管理插件：调研与规划材料

| 项目 | 内容 |
| --- | --- |
| 文档状态 | 调研稿 / 规划基线 |
| 调研日期 | 2026-11-27 |
| 目标位置 | `ai-native-erp/plugins/proj/docs/design` |
| 目标产品 | 与 `inv`、`mes` 并列的公司级项目管理插件 |
| 建议插件 key | `project`（暂定） |

> 本文是产品与架构规划材料，不代表已经创建插件、执行数据库迁移或完成任何商业软件采购。产品排名是面向本公司场景的调研优先级，不是权威市场份额排名；商业产品的价格、套餐和 AI 能力需要在采购前重新核对。

## 1. 结论先行

建议建设一个“ERP 原生项目管理 / Project Operating System”，核心不是复制 Jira，而是把公司的项目目标、跨部门工作项、看板、计划、责任、风险、审批、证据和业务事实连接起来。

产品边界应当这样划分：

- **项目管理插件**负责“为什么做、做什么、谁负责、何时完成、是否延期、谁批准、依据是什么”。
- **MES**负责生产项目、生产工单、工序、报工、质量放行、生产排程和制造执行事实。
- **inv**负责物料、库存、仓库、领用、出入库、资产和供应商相关事实。

MES 当前已经有“生产项目”概念，但它是围绕客户需求和生产工单的制造对象；项目管理插件应拥有公司级项目对象，二者通过受控关联连接，不能把两个“项目”概念混成一张表。

### 1.1 推荐定位

第一版建议定位为：

> **看板优先、计划可视、业务可追溯、AI 可协作的 ERP 原生项目管理。**

产品差异化不在于堆叠白板、聊天或复杂配置，而在于：

1. 项目工作项可以直接关联库存申请、物料、生产项目、工单、异常、质量和交付节点。
2. 项目状态、风险、变更和审批都有审计链，能回答“为什么延期、谁批准、影响了什么”。
3. 同一份工作数据可切换看板、列表、日历、时间线 / 甘特和仪表盘，不复制数据。
4. 面向律师、工程、制造等场景提供模板和字段，而不是为每个行业复制一套独立系统。
5. AI 只在授权范围内生成摘要、拆解任务、发现阻塞和提出下一步；业务写入仍经过原业务服务和审批。

### 1.2 第一阶段建议做什么

P0 应先交付一个可用的横向闭环：

`项目 → 里程碑 → 工作项 → 看板执行 → 评论/附件/状态更新 → 项目结项`

首批必须包含：项目、成员与角色、工作项、父子层级、状态流转、负责人、优先级、标签、截止日期、看板、列表、基础依赖、里程碑、评论、附件、活动记录、权限、审计和 REST API。

首批不做：完整律师事务所计费、建筑现场离线采集、Primavera 级 CPM 排程、设备联网、完整预算核算。它们应通过领域模板和后续能力包演进。

## 2. 调研口径与市场分层

### 2.1 Top 5 的口径

本次排名采用“对本公司建设有参考价值”的综合判断，主要看：

| 维度 | 权重 | 关注点 |
| --- | ---: | --- |
| 项目与工作管理完整度 | 30% | 项目、任务、层级、状态、依赖、里程碑、模板 |
| ERP / 业务集成适配度 | 25% | API、Webhook、权限、扩展能力、数据可控性 |
| 看板与计划能力 | 20% | Kanban、列表、日历、时间线、甘特、资源 |
| 行业能力启发 | 15% | 法律 matter、工程 WBS、现场、成本、文档和审批 |
| 部署与长期拥有成本 | 10% | 自托管、许可证、生态、迁移和厂商依赖 |

“开源”指有可获得源码且支持自托管的产品；若核心产品存在商业版、闭源企业扩展或 Pro 功能，会在表中注明。商业产品指以商业授权 / SaaS 为主要交付方式的产品。

### 2.2 市场不是一个类别

| 类别 | 代表产品 | 适合解决的问题 | 对本项目的借鉴 |
| --- | --- | --- | --- |
| 通用 work management | Asana、monday.com、ClickUp、Microsoft Planner | 跨部门协作、项目组合、目标、资源和自动化 | 易用性、模板、仪表盘、表单和资源视图 |
| 软件研发 / issue tracking | Jira、Plane、Taiga、Redmine | Backlog、Scrum、Bug、版本、开发依赖 | 工作项模型、状态机、依赖、迭代和集成 |
| 律师事务所 / matter management | Clio Manage | 案件 / 事务、客户、截止日、文档、工时、账单和保密 | “一个 matter 汇聚所有记录”、权限隔离、证据和截止日 |
| 工程 / 建造项目管理 | Procore、Autodesk Forma Build | 图纸、RFI、提交审批、现场日志、成本、变更和安全 | 文档版本、现场事实、变更影响、成本与进度联动 |
| 企业级 PPM / 计划控制 | Oracle Primavera P6 | WBS、CPM、资源、基线、风险、成本和组合 | 基线、关键路径、资源容量、预测和变更控制 |

## 3. 开源项目管理软件 Top 5

### 3.1 总览

| 排名 | 产品 | 许可证 / 部署 | 看板 | 甘特 / 时间线 | 亮点功能 | 适合本公司借鉴的方向 |
| ---: | --- | --- | :---: | :---: | --- | --- |
| 1 | [OpenProject](https://www.openproject.org/) | GPLv3；Community 可自托管，Enterprise 有附加能力和支持 | ✓ | ✓ | 项目组合、WBS、工作包、依赖、资源、Scrum、Kanban、工时、成本、预算、Wiki、文档、权限、API | 最接近“正式项目治理 + ERP 关联”的基线 |
| 2 | [Plane](https://plane.so/open-source) | AGPL-3.0；Docker 自托管；Commercial Edition 增加治理能力 | ✓ | ✓ | Work item、Epic、Cycle、Module、页面 / Wiki、List、Board、Table、Calendar、Gantt、Intake、Dashboard、API、Webhook、AI / MCP 方向 | 现代 Jira / Linear 交互、模块化工作项、AI-native 形态 |
| 3 | [Taiga](https://taiga.io/) | 开源、自托管；不同仓库组件许可证需逐项核对，后端仓库为 MPL-2.0 | ✓ | 部分 | Kanban、Scrum、Epic、子任务、泳道、WIP 限制、Backlog、Sprint、估算、燃尽图、Issue、Wiki、报告、角色和权限 | 看板、敏捷流程和低学习成本 |
| 4 | [Redmine](https://www.redmine.org/) | GPLv2；成熟自托管生态 | 基础能力较弱，通常依赖插件 | ✓ | 多项目、Issue、角色权限、甘特、日历、文档、文件、Wiki、论坛、工时、自定义字段、代码仓库集成、插件生态 | 稳定、可扩展、长期可维护的传统基线 |
| 5 | [Vikunja](https://vikunja.io/) | AGPLv3；自托管或云托管 | ✓ | ✓ | 项目层级、列表、表格、Kanban、Gantt、日历、子任务、标签、优先级、关系、重复任务、团队、CalDAV、导入 | 轻量看板、任务层级和数据主权 |

### 3.2 产品亮点与限制

#### 1. OpenProject：正式项目治理的最佳开源参考

亮点：

- 同时覆盖传统、敏捷和混合项目管理，不要求所有团队使用同一种方法。
- 有项目组合、项目层级、工作包、WBS、里程碑、依赖、手动 / 自动排程、基线和资源计划。
- 将 Kanban / Scrum、时间记录、单位成本、人工成本、预算和报告放在项目上下文中。
- 有文档、会议、Wiki、活动、工作流、自定义字段、细粒度角色权限和 REST API。
- 官方资料还展示了 MCP server 方向，说明项目数据正在面向 AI 助手开放。

限制与启示：

- 能力很完整，但实施和配置成本明显高于轻量看板工具。
- Enterprise add-ons 与 Community 版本需在采购和二次开发前逐项核对。
- 本项目可借鉴“工作包 + WBS + 成本 / 工时 + 权限”的骨架，但首版不应一次做成 OpenProject 的全部复杂度。

#### 2. Plane：现代 Jira / Linear 风格的开源参考

亮点：

- Work item 是统一的进度单元，可通过 Epic、Cycle、Module、父子项组织复杂工作。
- 同一数据支持 List、Board、Table、Calendar、Timeline / Gantt 等视图。
- 有 Intake / Triage、Pages / Wiki、Dashboard、Workflow、Approval、Automation、API、Webhook 和导入能力。
- 自托管路径清晰，适合研究“工作项 + 知识 + AI”的统一工作区。

限制与启示：

- 它更强在软件和跨职能工作管理，工程成本、现场事实、法律计费等行业对象仍需扩展。
- AGPL 和 Commercial Edition 的边界需要进行许可证审查，不能只按网站上的“开源”字样判断可复用范围。
- 本项目可借鉴其键盘优先、轻量导航和多视图复用方式。

#### 3. Taiga：敏捷看板与 Scrum 的清晰基线

亮点：

- Kanban 支持泳道、WIP 限制、Epic、子任务、自定义阶段、过滤和搜索。
- Scrum 支持 Backlog、Sprint、故事点、估算、Sprint board 和燃尽图。
- Issue、仪表盘、时间线、Wiki、权限、自定义字段和导入 / 导出较完整。

限制与启示：

- 项目组合、企业资源、预算、财务和跨业务审批不如 OpenProject / 商业 PPM 深。
- 许可证应按后端、前端和附属仓库逐项核对。
- 本项目可直接吸收其“看板先行、规则可见、阶段不复杂”的产品体验。

#### 4. Redmine：成熟稳定的传统工程协作基线

亮点：

- 多项目、Issue、Gantt、Calendar、Wiki、文档、文件、时间跟踪和自定义字段等基本能力稳定。
- GPLv2、跨平台、跨数据库，插件生态和历史数据经验丰富。
- 适合对稳定性、数据可控和长期维护优先的组织。

限制与启示：

- 原生 Kanban、现代资源规划、低代码工作流和现代化 UX 不是其最强项，往往依赖插件或二次开发。
- 本项目可参考其简单、显式、可追溯的数据模型，但不应复制其插件依赖式体验。

#### 5. Vikunja：轻量、数据主权和多视图任务管理

亮点：

- 自托管、AGPLv3，支持 List、Table、Kanban、Gantt 四类核心视图。
- 有项目层级、子任务、标签、优先级、关系、分派、附件、重复任务、分享链接和 CalDAV。
- 交互轻量，适合个人、小团队或需要快速落地的业务组。

限制与启示：

- 更像“可协作任务管理器”，项目组合、审批、成本、风险、正式文档治理和复杂资源管理相对弱。
- 自托管高级能力、云服务与 Pro 计划要分开看。
- 本项目可借鉴其低门槛、多视图和任务关系设计。

### 3.3 开源结论

若只选择一个开源参考，优先研究 **OpenProject + Plane**：前者提供正式治理和成本 / 计划深度，后者提供现代工作项和 AI-native 交互。Taiga、Redmine、Vikunja 分别作为敏捷看板、成熟扩展和轻量任务的补充参照。

不建议直接嵌入上述任一产品作为公司的核心模块，原因是：

1. 公司项目要与 `inv`、`mes` 的组织、权限、事务、审计和插件生命周期一致。
2. MES 和 inv 已经拥有领域事实，外部系统再维护一份“任务 / 工单 / 库存状态”会造成双写和口径冲突。
3. 许可证、企业扩展、数据迁移和升级责任会成为长期边界问题。

## 4. 商业项目管理软件 Top 5

### 4.1 总览

| 排名 | 产品 | 典型定位 | 亮点功能 | 适合本公司借鉴的方向 | 主要风险 / 边界 |
| ---: | --- | --- | --- | --- | --- |
| 1 | [Jira](https://www.atlassian.com/software/jira/features) | 软件研发和跨团队工作管理 | Backlog、Scrum、Kanban、Board、List、Timeline、Calendar、依赖、Forms、Workflow、Automation、报告、Goals、Rovo AI、3000+ 集成 | 工作项、状态机、权限、依赖、自动化、API 和开发集成 | 配置复杂；Issue-centric；企业能力和 AI 受套餐影响 |
| 2 | [Asana](https://asana.com/features) | 跨部门项目和目标管理 | Task、Project、List、Calendar、Timeline、Gantt、Kanban、Custom field、Goals、Portfolio、Dashboard、Forms、Rules、模板、Workload、Capacity、工时和预算 | 易用性、项目组合、目标对齐、表单、资源负荷、状态更新 | 制造、现场和法律专有对象不够原生；高级能力受套餐影响 |
| 3 | [monday.com Work Management](https://monday.com/product/project-management) | 可配置的视觉化工作平台 | Board、表格字段、Timeline / Gantt、Dashboard、依赖、自动化、表单、模板、跨部门工作流和集成 | 低代码字段、流程模板、可视化和非技术团队上手 | 灵活性可能导致数据模型失控；计费和企业权限需核价 |
| 4 | [ClickUp](https://clickup.com/features) | 一体化任务、文档和协作平台 | List、Board、Table、Gantt、Timeline、Workload、Docs、Whiteboards、Forms、Goals、Dashboard、时间跟踪、模板、自动化、AI | “任务 + 文档 + 白板 + 自动化”统一体验 | 功能密度高，治理、性能和用户心智负担需控制 |
| 5 | [Microsoft Planner / Project](https://www.microsoft.com/en-us/microsoft-365/planner/microsoft-planner) | Microsoft 365 生态中的计划与资源管理 | My Day、My Tasks、Plans、List、Board、Timeline、Sprint、依赖、Gantt、报表、People management、目标、资源请求、Program management、Teams / Outlook / Loop / Copilot | 企业协同集成、基础计划、资源和 Microsoft 生态连接 | 价值依赖 Microsoft 365；Project Online 生命周期和套餐边界需持续核对 |

### 4.2 产品亮点与限制

#### Jira

Jira 的核心价值是把“想法 / 需求 / Bug / 任务”统一成可追踪的工作项，并用 Backlog、Sprint、Board、Timeline、依赖、工作流、自动化和报告连接从计划到交付。当前官方页面还强调 Rovo AI、目标、Forms、跨工具上下文和 3000+ 集成。

对本公司的启示是：工作项必须是第一等公民，状态、权限、依赖和审计必须可配置；但项目管理插件不应把所有业务都改写成软件 Issue。

#### Asana

Asana 的强项是跨部门可理解的项目模型：任务、项目、目标、Portfolio、状态更新、表单、规则、模板、Workload、Capacity planning、时间和预算。它的 List / Calendar / Timeline / Gantt / Kanban 多视图是较好的交互基线。

对本公司的启示是：项目经理看到 Portfolio 和目标，执行人员看到自己的任务和负荷，管理层看到状态和风险，但这些视图应来自同一套工作项数据。

#### monday.com

monday.com 的强项是“视觉化表格 + 可配置流程”：用户可以通过列、状态、自动化、表单和 Dashboard 快速搭建不同部门的流程。它适合研究非技术部门如何定义项目字段、做请求入口和用看板协作。

对本公司的启示是：自定义字段必须有治理边界，重要业务字段不能只作为自由文本列存在；项目模板需要定义字段、状态、权限、通知和验收标准，而不是只复制几张卡片。

#### ClickUp

ClickUp 将任务、文档、白板、表单、时间跟踪、仪表盘、自动化和 AI 放在同一工作区。官方功能页展示了 Board、Gantt、Timeline、Workload、Docs、Whiteboards、Forms、模板和依赖等丰富能力。

对本公司的启示是：项目上下文要能承载说明、决策、会议纪要、交付物和工作项；但首版要保持信息架构克制，避免“什么都能配置、什么都找不到”。

#### Microsoft Planner / Project

Planner 当前统一了任务、计划、项目、Sprint、Board、Timeline、报表和目标，较高级套餐还包括 Gantt、依赖、人员管理、资源请求和 Program management，并深度连接 Teams、Outlook、Loop 和 Copilot。

对本公司的启示是：项目管理需要日程、会议、邮件和团队协作的连接；但本项目的业务事实、权限和审计仍应留在 ERP，不应把 Microsoft 生态当作唯一数据源。

### 4.3 商业结论

商业软件的共同趋势是：

- 从单一任务列表转向项目组合、目标、资源、自动化和 AI。
- 从单一 Board 转向同一工作项的多视图。
- 从“人工填状态”转向通过集成、规则和 AI 自动更新上下文。
- 通过表单、模板、审批和权限，把项目管理变成组织流程。

本项目应吸收这些能力，但保留自托管、数据主权、插件独立部署、组织范围和 ERP 事务一致性。

## 5. Vue.js + Python / JavaScript 开源项目技术专项

本节是本次规划的重点筛选。筛选条件为：源码公开、可自托管、前端明确使用 Vue.js，后端使用 Python 或 JavaScript / TypeScript，并且项目本身具备项目、任务或看板能力。以下“仓库规模”是 2026-11-27 的公开仓库快照，只用于判断成熟度，不能替代代码审计、许可证审查和实际试用。

### 5.1 严格符合条件的候选

| 优先级 | 项目 | 技术栈 / 许可证 | 主要亮点 | 适合借鉴 | 成熟度与限制 |
| ---: | --- | --- | --- | --- | --- |
| 1 | [Pulse](https://github.com/mithtech-is/Pulse) | Vue 3、frappe-ui、Python / Frappe；MIT | 项目与任务、Board / List、Sprint、Backlog、Dashboard、Analytics、OKR、风险、会议、回顾、工时、审计日志、MCP；自包含数据模型 | ERP 原生项目数据边界、现代任务详情、审计和 AI / MCP 入口 | Frappe v16 依赖；公开仓库仍很早期，约 2 stars / 17 commits；当前没有 Gantt 和 WIP 限制，不宜直接作为生产基座 |
| 2 | [NearBeach](https://github.com/nearbeach/NearBeach) | Vue 3、Django；MIT | 需求 / Requirement、项目、任务、Kanban、Sprint、RFC（变更请求）和项目跟踪 | Django + Vue 的业务 CRUD、权限和变更请求建模 | 官方 README 仍标注 alpha；约 222 stars / 4,099 commits，产品面比企业级 PPM 窄，资源、成本和组合能力有限 |
| 3 | [BatchProjects](https://github.com/BatchNepal/batch_projects) | Vue 3、Pinia、Frappe / ERPNext、Python；AGPL-3.0-only | 拖拽 Kanban、List、Gantt、Backlog、Sprint、模板、Saved view、实时同步、自定义字段 / 状态、项目角色权限；支持 Agile / Scrum、Waterfall、Kanban | ERP 原生项目与业务数据集成、多视图和实时协作 | 依赖 Frappe / ERPNext v15，约 9 stars / 154 commits；社区应用与可选的商业 gateway 需分开审查；不适合未经改造引入本仓库 |
| 4 | [Zyra](https://github.com/fauzanramadhani/Zyra) | Vue 3、TypeScript、Vite、Pinia；Express、TypeScript、Prisma、PostgreSQL、Redis；MIT | Workspace / Team / RBAC、多项目、Kanban / Scrum、Sprint、Epic、Issue 层级、依赖、实时协作、自动化、审计、Gantt / 关键路径、Dashboard、OKR、审批、Wiki、表单、工时、Git 集成 | Node.js + Vue 的模块拆分、实时事件、自动化、扩展型工作项模型 | 约 0 stars / 13 commits，明显偏早期；功能清单很宽但生产验证不足，适合作为架构和交互参考，不应直接承载公司数据 |
| 5 | [Simple Kanban](https://github.com/saamoff/simple-kanban) | Vue.js、Node.js；MIT | 项目 / 任务 CRUD、协作者、时间记录与冲突检测、实时统计、JWT、Swagger API、响应式界面 | 最小可行的全栈看板、鉴权和 API 文档 | 约 17 commits，能力面较小；只适合研究最小闭环，不适合做公司级项目管理基座 |

上述项目中，严格符合“Vue + Python / JS”的产品并不多，且成熟度差异很大。不要仅因为技术栈相同就把它们视为可直接复用的产品；真正需要复用的是数据模型、交互方式、权限边界和集成契约。

### 5.2 值得跟踪但不满足严格筛选的项目

| 项目 | 为什么值得看 | 为什么不列入严格 Top 5 | 规划结论 |
| --- | --- | --- | --- |
| [TaskView](https://taskview.tech/docs/getting-started) | Vue 3 / Nuxt UI、Node.js / Express / Drizzle / TypeScript、PostgreSQL；Kanban、依赖图、GitHub / GitLab 同步、RBAC、SSO / SCIM、Dashboard、移动端、MCP 和基础财务能力 | 官方定义为 source-available，许可证不是 OSI 认可的开源许可证，并限制把它作为竞争性 PM SaaS 提供 | 可研究产品体验、API 和企业能力；不直接复制代码或数据模型 |
| [Frappe / ERPNext](https://docs.erpnext.com/index) + [Frappe UI](https://github.com/frappe/frappe-ui) | Python / JavaScript 的 ERP 平台；Frappe UI 是 Vue 3 组件库，ERPNext 有项目、任务、工时和业务集成 | ERPNext 不是纯 Vue SPA，且 GPLv3 / Frappe 生态与本仓库插件架构不同 | 只吸收 ERP 原生数据、权限、事件和 Vue 组件思路，不为项目管理引入 Frappe 依赖 |
| [Vikunja](https://vikunja.io/) | Vue 前端、List / Table / Kanban / Gantt、任务层级和数据主权 | 后端是 Go，不满足 Python / JavaScript 后端条件 | 继续作为轻量多视图交互参考 |
| [Taiga](https://taiga.io/) | Django / Python 后端，敏捷、Scrum、Kanban、WIP 和燃尽图清晰 | 前端主要是 Angular，不满足 Vue 条件 | 继续作为敏捷流程参考，不作为 Vue 技术基线 |
| [Plane](https://plane.so/open-source) | 开源项目管理产品，Work item、Epic、Cycle、Module、Gantt、Wiki、API / Webhook 和现代交互完整 | 前端不是 Vue，技术路线与本仓库目标不同 | 继续作为产品和信息架构参考 |
| [Wekan](https://github.com/wekan/wekan) | JavaScript 生态、自托管、MIT、看板能力成熟 | 前端是否采用 Vue 不作为其官方定位，且主要是 Kanban 而非完整项目管理 | 仅参考看板、泳道和自托管运维 |

### 5.3 功能与技术矩阵

下表只按公开仓库 / 文档判断，`△` 表示有能力但依赖框架、插件或版本，`—` 表示未发现明确支持。它不是产品验收结论。

| 能力 | Pulse | NearBeach | BatchProjects | Zyra | Simple Kanban |
| --- | :---: | :---: | :---: | :---: | :---: |
| Vue 3 / Vue.js 前端 | ✓ | ✓ | ✓ | ✓ | ✓ |
| Python 后端 | ✓ | ✓ | ✓ | — | — |
| JavaScript / TypeScript 后端 | — | — | — | ✓ | ✓ |
| Kanban | ✓ | ✓ | ✓ | ✓ | ✓ |
| List / Table | ✓ | △ | ✓ | ✓ | — |
| Sprint / Backlog | ✓ | ✓ | ✓ | ✓ | — |
| Gantt / Timeline | — | — | ✓ | ✓ | — |
| 依赖 / 关系 | △ | △ | △ | ✓ | — |
| RBAC / 多团队 | △ | △ | ✓ | ✓ | △ |
| 审计 / 活动记录 | ✓ | △ | △ | ✓ | — |
| 实时协作 | — | — | ✓ | ✓ | △ |
| ERP 业务集成 | ✓（Frappe） | — | ✓（ERPNext） | — | — |

### 5.4 对本仓库的技术判断

#### 结论一：优先研究三条路线，而不是选择一个外部产品整体搬入

推荐形成“三件套”研究样本：

1. **Pulse**：研究 ERP 原生场景下的数据所有权、任务详情、审计、风险、OKR 和 MCP；它的“自包含数据模型”特别适合对照 `project` 与 `mes` / `inv` 的边界。
2. **NearBeach**：研究 Django + Vue 的业务型项目管理，重点看需求、项目、任务、Sprint、RFC 和权限如何落到常规业务 CRUD。
3. **Zyra**：研究 Node / TypeScript + Vue 的实时协作、自动化、依赖图、审计和扩展型工作项模型。

BatchProjects 适合研究“ERPNext 内的项目管理”，但它与 Frappe / ERPNext 的耦合很强；Simple Kanban 适合研究最小闭环。两者都不应被当成公司级生产基座。

#### 结论二：本仓库采用现有 Python + FastAPI + SQLModel + Vue 约定

本仓库已有 FastAPI、SQLModel 和插件化后端实现，`inv` / `mes` 也已经在使用这些约定。因此 `proj` 的最稳妥路径是：

- 后端继续使用当前 FastAPI 和 SQLModel / SQLAlchemy 模式，按插件模块拆分模型、Repository、Service、Router 和权限策略。
- 前端使用现有 Vue 3 / TypeScript / Pinia / Router 约定；看板拖拽、表格、时间线和详情抽屉都作为同一工作项数据的视图，不引入第二套任务数据。
- 使用 `project` 作为建议插件 key；若仓库已有 `proj` 作为目录缩写，目录名和业务 key 可分离，但对外 API、权限和表前缀必须保持一个稳定命名。
- 不为项目管理引入 Frappe / ERPNext，只借鉴 Pulse / BatchProjects 的 ERP 原生边界和 Frappe UI 的组件组织方式。

#### 结论三：P0 先做看板 + 列表 + 详情，时间线 / 甘特放 P1

看板是最容易验证业务闭环的入口，但不能只做拖卡片。P0 应同时具备：

- 项目、成员、角色、工作项、父子层级、状态、负责人、优先级、标签、截止日。
- 看板、列表、筛选、批量操作、评论、附件、活动记录、基础关系和项目状态更新。
- 状态变化的操作者、时间、前后值和来源；跨插件业务状态只能显示来源投影。

时间线 / 甘特、基线、资源容量、关键路径和计划 / 实际对比属于 P1；它们建立在稳定的父子关系、依赖和日期模型之上。

### 5.5 建议的技术设计基线

#### 前端

- Vue 3 + TypeScript + `<script setup>`，沿用仓库已有 UI、路由、状态和权限封装。
- Pinia 中按 `project_id`、`work_item_id` 规范化保存数据；看板、列表和详情共享同一缓存，避免拖拽后多页面状态不一致。
- 看板使用乐观更新，但失败时必须回滚并提示；批量移动、批量负责人和批量日期变更使用显式确认。
- 工作项详情采用抽屉 / 侧栏，集中展示描述、字段、子项、依赖、评论、附件、活动和来源业务链接。
- 权限不可只在按钮层隐藏；API 返回的字段、可见项目、可操作状态和附件下载都需要服务端再次校验。
- 实时协作作为 P1：优先同步状态、评论、负责人和通知，复杂冲突处理保持版本号和操作日志为准。

#### 后端与数据

建议的最小数据对象如下，实际字段需与现有底座命名、租户和软删除规则对齐：

| 表 / 对象 | 责任 |
| --- | --- |
| `pm_project` | 公司项目、目标、范围、负责人、状态、模板、组织和保密级别 |
| `pm_project_member` | 项目成员、角色、可见范围、外部协作者和加入 / 离开记录 |
| `pm_work_item` | 任务、交付物、问题、风险、变更、决策、审批等统一进度单元 |
| `pm_work_item_relation` | 父子、阻塞、前置、关联、重复和来源关系 |
| `pm_work_item_event` | 状态、负责人、日期、优先级、字段和权限变化的审计事件 |
| `pm_project_status_update` | 周报 / 月报、进展、风险、下一步和需要决策 |
| `pm_link` | 与 inv / mes / 其他插件对象的受控来源链接和展示快照 |

必须坚持以下约束：

- 看板是视图，列状态是工作项状态的一种呈现，不单独保存一份卡片事实。
- 所有业务主表带组织 / 租户范围、创建与更新时间、软删除标记和乐观锁 `version_no`，具体字段名遵循现有底座。
- 关系单独建表，不把父子、依赖和阻塞关系仅塞进 JSON；这样才能查询阻塞链、做审计和支持后续甘特。
- `pm_link` 保存 `source_type`、`source_id`、来源显示快照和链接类型；来源对象的真实状态仍由 inv / mes 拥有。
- 对跨插件写操作只暴露 Service / 事件契约，不允许 project 直接更新 inv / mes 业务表。
- AI 产生的任务、风险或状态草稿必须记录来源、模型 / 提示版本、确认人、确认时间和最终写入事件。

### 5.6 建议的验证顺序

1. 用一个真实制造交付项目分别在 Pulse、NearBeach、Zyra 中建模，记录项目、任务、依赖、状态更新、风险和变更的落点。
2. 检查三个候选的权限：项目成员、外部协作者、只读管理者、跨组织访问和附件下载。
3. 对照本仓库的插件生命周期，验证项目不安装 `inv` / `mes` 时能否独立启动；安装后只增加来源链接和投影。
4. 用同一套 P0 原型验证看板、列表、详情、状态更新和项目模板，不先验证完整甘特。
5. 在许可证、依赖、迁移和升级责任评审完成前，不复制任何外部产品的代码或核心表结构。

### 5.7 放宽技术条件后的 Star 排名

#### 筛选和排名口径

本轮把前端条件放宽为：React、Vue、Angular、Svelte 等现代 JavaScript / TypeScript Web 架构；后端条件放宽为 JavaScript / TypeScript 或 Python；项目需要有自托管能力，并且存在清晰的客户端 / 服务端、API 或服务边界。排名按项目主仓库的 GitHub Star 快照排序，日期为 2026-11-27。Star 只能反映关注度，不能直接代表产品成熟度、运行稳定性或适合公司二次开发。

#### 纯项目管理 / 工作管理产品 Top 5

| 排名 | 项目 | GitHub Star 快照 | 前端 / 后端 | 许可证 | 亮点功能 | 判断 |
| ---: | --- | ---: | --- | --- | --- | --- |
| 1 | [Plane](https://github.com/makeplane/plane) | 约 63.2k | React、TypeScript、Vite / Django、Python，并包含 TypeScript 服务 | AGPL-3.0 | Work item、Issue、Cycle、Module、Board、List、Table、Calendar、Gantt、Wiki / Pages、Dashboard、Analytics、Triage、API / Webhook、自托管 | **当前首选研究对象**；功能面、社区、现代交互和 ERP 扩展空间最均衡 |
| 2 | [Huly](https://github.com/hcengineering/platform) | 约 28.2k | Svelte / TypeScript、Node.js 服务体系 | EPL-2.0 | 项目管理、Issue、Wiki、Chat、CRM、HRM、ATS、实时协作、API Client、插件化业务平台 | Star 很高，但官方仓库明确标注已冻结且不再积极维护，Hosted Huly 也已关闭；只适合研究平台架构和交互，不作为新项目基座 |
| 3 | [WeKan](https://github.com/wekan/wekan) | 约 21.2k | Meteor 客户端 / 服务端、JavaScript、Node.js | MIT | Board、泳道、卡片、清单、标签、成员、评论、附件、通知、实时协作、导入导出、多种部署方式 | **看板能力最成熟的高 Star 参考**；但它更像 Kanban 产品，不足以覆盖公司级项目组合、成本、审批和业务对象 |
| 4 | [Kaneo](https://github.com/usekaneo/kaneo) | 约 9.9k | React、TypeScript / Hono、TypeScript；PostgreSQL | MIT | Board、List、Calendar、Gantt、Backlog、过滤搜索、子任务、依赖、时间记录、实时更新、自定义角色、GitHub / Gitea、REST API、Webhook、MCP | **现代轻量方案首选**；功能取舍清晰，适合研究本仓库 P0 / P1 的模块边界和 API 设计 |
| 5 | [Taiga](https://github.com/taigaio/taiga-back) | 后端仓库约 5.8k | AngularJS / CoffeeScript、JavaScript / Django、Python；前后端是独立仓库 | AGPL-3.0 / 组件需逐项核对 | Scrum、Kanban、Backlog、Sprint、Epic、Issue、WIP、燃尽图、Wiki、权限和报告 | **Python 项目管理参考**；仓库 Star 主要落在 `taiga-back`，不能与单仓库产品完全横比，但产品流程成熟、领域模型清楚 |

#### 平台型补充：ERPNext 不计入纯 PM Top 5

[ERPNext](https://github.com/frappe/erpnext) 的仓库 Star 约 41.6k，高于 Huly、WeKan、Kaneo 和 Taiga；它采用 Frappe 的 Python / JavaScript 体系，并包含项目、任务、工时、里程碑、制造、库存、采购、财务等业务模块。但 ERPNext 的主体是 ERP，不是专门的项目管理软件，因此不把它和 Plane、Kaneo 直接混排。

如果把“拥有项目管理模块的 ERP / 业务平台”也纳入，按关注度可单列：

| 平台 | GitHub Star 快照 | 项目管理相关能力 | 对本公司的价值 |
| --- | ---: | --- | --- |
| [ERPNext](https://github.com/frappe/erpnext) | 约 41.6k | Project、Task、Project Template、Milestone、Timesheet、Cost、Issue，并与制造、库存、采购、财务相连 | 研究 ERP 内项目对象如何连接业务事实；不建议因为 Star 高就引入 Frappe 作为 `proj` 依赖 |

#### 排除项

以下产品关注度也很高，但不满足本轮后端条件，因此保留为旁证，不进入排名：

| 产品 | 排除原因 |
| --- | --- |
| [OpenProject](https://github.com/opf/openproject) | 前端 TypeScript / Angular，但后端主要是 Ruby on Rails |
| [Vikunja](https://github.com/go-vikunja/vikunja) | 前端 Vue，但后端是 Go |
| [Focalboard](https://github.com/mattermost-community/focalboard) | 前端 React，但后端是 Go，且项目维护状态需要单独核对 |
| [Taskcafe](https://github.com/JordanKnott/taskcafe) | 前端 React，但后端是 Go |
| [Redmine](https://github.com/redmine/redmine) | 后端 Ruby on Rails，前端也不是本轮目标的现代前端 / API 分离基线 |

### 5.8 按 Star 与可落地性重新排序

Star 排名和本公司落地优先级不是同一个排序。建议采用以下研究顺序：

1. **Plane：产品和架构主参考。** 重点研究 Work item、Cycle / Sprint、Module、视图、Triage、权限、API、Webhook、文档和自托管部署。它的官方仓库同时明确展示 React、Django、Python、PostgreSQL、Redis、Gantt 和项目管理能力，且约 63.2k Star，是本轮最符合条件的高关注项目。
2. **Kaneo：轻量架构和 P0 / P1 参考。** 重点研究 Board、List、Calendar、Gantt、依赖、实时更新、Git 集成、REST API 和 MCP；它使用 MIT，边界比 Plane 更轻，适合对照本仓库插件化实现。
3. **Taiga：Python 敏捷流程参考。** 重点研究 Scrum / Kanban、Backlog、Sprint、WIP、Epic、Issue 和燃尽图；不要因为前端是 AngularJS 就照搬前端技术。
4. **WeKan：看板交互和自托管运维参考。** 重点研究泳道、拖拽、卡片详情、批量操作、导入导出和实时协作；不要把它的 Kanban 数据模型直接当成完整项目模型。
5. **ERPNext：ERP 集成边界参考。** 重点研究项目、任务、里程碑、工时和库存 / 制造 / 财务的连接方式；不引入 Frappe 运行时，不复制其权限和 DocType 机制。
6. **Huly：只做架构考古。** 虽然 Star 高、业务范围广，但由于官方已标注仓库冻结，不列入生产技术候选。

### 5.9 对 `proj` 的最终技术建议

即使筛选范围放宽，本仓库也不应简单选择 Star 最高的 React 或 Svelte 产品作为代码基座。`inv`、`mes` 当前已经使用 FastAPI、SQLModel 和 Vue 生态，`proj` 继续沿用现有技术可以降低插件接入、权限、迁移、部署和维护成本。

建议形成如下组合：

- **产品模型：**以 Plane 为主，吸收 Work item、Cycle / Module、多视图、Triage、Wiki 和 API 思路。
- **看板与轻量交互：**参考 Kaneo、WeKan，优先做 Board / List / Calendar，后做 Gantt。
- **Python 业务实现：**参考 Taiga 的 Scrum / Kanban 领域模型，并落到当前 FastAPI + SQLModel 规范。
- **ERP 集成：**参考 ERPNext 的 Project / Task / Milestone / Timesheet 关系，但让 `inv`、`mes` 分别拥有库存和制造事实。
- **Star 高但不纳入基座：**Huly 只做架构研究，不作为新系统依赖。

### 5.10 monday.com 风格的开源替代专项

#### 先理解 monday.com 的产品形态

截图所体现的核心不是传统 Jira 式的 Issue，而是：

- 以表格 / Board 为主界面，每一行是一个项目、任务、客户、订单或业务记录。
- 状态、负责人、日期、标签、数字、人员、文件等字段可以按列配置。
- 支持分组、筛选、排序、隐藏列、保存视图和多种视图切换。
- 同一份数据可以切换 Table、Kanban、Calendar、Timeline / Gantt、Chart 等视图。
- 通过表单、自动化、通知、审批和 Dashboard 把表格变成部门工作流。

因此，monday.com 的开源替代应分成两类：

1. **表格 / 数据库优先**：最接近截图，适合作为项目、客户交付、采购、质量或工程台账。
2. **项目 / 工作项优先**：更适合依赖、Sprint、Issue、版本和工程研发，但自由表格配置不如 monday.com。

#### 最接近 monday.com 的开源候选

| 优先级 | 产品 | GitHub Star 快照 | 技术栈 | monday.com 相似点 | 主要不足 / 许可证边界 |
| ---: | --- | ---: | --- | --- | --- |
| 1 | [Teable](https://github.com/teableio/teable) | 约 22.0k | Next.js、TypeScript / NestJS、TypeScript、PostgreSQL | Grid、Form、Kanban、Gallery、Calendar、分组、筛选、排序、公式、评论、记录历史、实时协作、图表、自动化、API、App Builder、AI 工作流 | Community Edition 核心为 AGPL-3.0，`packages/` 部分为 MIT；品牌和高级 AI / 企业能力需要单独核对；更像业务数据平台，不是完整 PM 套件 |
| 2 | [APITable](https://github.com/apitable/apitable) | 约 15.7k | React、Next.js、TypeScript / NestJS、TypeScript、部分 Java 服务 | 多维表格、Kanban、Gantt、Calendar、Gallery、表单、实时协作、跨表关联、行 / 列权限、API、自动化、BI Dashboard、嵌入和项目 / 任务管理模板 | AGPL-3.0；企业版 / Hosted 能力和自托管开源版需区分；功能面很广，运行和升级复杂度较高 |
| 3 | [Baserow](https://github.com/baserow/baserow) | 约 6.4k | Nuxt.js / Vue.js / Django、Python、PostgreSQL | 表格数据库、分组 / 筛选、API-first、应用 / 门户、自动化、Dashboard、表单、自托管，适合把表格变成部门应用 | Open-core；官方说明非 Premium / Enterprise 能力为 MIT，商业部分需逐项核对；原生项目依赖和计划控制不如 Plane |
| 4 | [Grist](https://github.com/gristlabs/grist-core) | 约 12.1k | TypeScript / Python 公式沙箱、关系型电子表格 | 表格 + 关系型数据、公式、引用、表单、权限、仪表盘、自托管；适合项目台账和管理报表 | Apache-2.0 Core；更偏关系型电子表格，缺少完整 Sprint、依赖传播、项目模板和项目组合治理 |
| 5 | [NocoBase](https://github.com/nocobase/nocobase) | 约 25.0k | Node.js / TypeScript 生态，插件化低代码平台 | 可配置数据表、页面、字段、权限、工作流、审批、操作、插件和 AI；可以搭建 monday 式项目工作台 | 它是低代码业务平台，不是开箱即用的 PM；Apache-2.0 标识需按版本和插件逐项审查；需要自行设计项目对象和视图 |

#### 高 Star 但不应直接称为“开源”的 NocoDB

[NocoDB](https://github.com/nocodb/nocodb) 约有 65.6k GitHub Star，表格、分组、筛选、Kanban、Calendar、表单、权限、REST API 和自动化都非常接近 monday.com / Airtable。但官方仓库当前使用 **Sustainable Use License**，不是标准 OSI 开源许可证，因此应归入 source-available，而不是本公司的严格开源候选。

如果只看产品体验，NocoDB 是值得试用的高关注样本；如果要复制代码、分发修改版或把它作为公司产品底座，必须先做许可证和商业使用审查。

#### 和 monday.com 的匹配度

| 能力 | Teable | APITable | Baserow | Grist | NocoBase | Plane |
| --- | :---: | :---: | :---: | :---: | :---: | :---: |
| 表格 / Grid 为主入口 | ✓ | ✓ | ✓ | ✓ | ✓ | △ |
| 自定义字段和字段类型 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| 分组、筛选、排序、保存视图 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Kanban / Calendar | ✓ | ✓ | △ | △ | △ | ✓ |
| Timeline / Gantt | — | ✓ | — | — | △ | ✓ |
| 跨表关联 / 关系数据 | ✓ | ✓ | ✓ | ✓ | ✓ | △ |
| 表单 / Intake | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| 工作流 / 自动化 | ✓ | ✓ | ✓ | △ | ✓ | △ |
| Dashboard / BI | ✓ | ✓ | ✓ | ✓ | △ | ✓ |
| 项目依赖 / Sprint / Issue | △ | △ | △ | — | △ | ✓ |
| REST API / Webhook | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| 开源许可证清晰度 | △ | ✓ | △ | ✓ | △ | ✓ |

#### 对公司 `proj` 的结论

如果目标是做出截图中这种项目管理，建议不要从“传统任务表”开始，而是建立一个受治理的 **Project Workspace / 项目工作台**：

- **主界面：**项目表格，支持分组、状态列、负责人、日期、优先级、来源业务、完成率和风险等级。
- **同一数据的视图：**Table、Kanban、Calendar、Timeline / Gantt、Dashboard、My Work。
- **业务类型：**项目、任务、里程碑、交付物、风险、问题、变更、决策、审批、会议。
- **模板：**研发项目、客户交付、工程项目、设备导入、质量改善、MES 生产准备。
- **自动化：**状态变化通知、逾期提醒、负责人变更、里程碑临近、缺料 / MES 阻塞生成风险草稿。
- **治理：**字段定义、状态机、角色权限、视图权限、审计日志和来源业务链接都必须由系统控制，不能完全交给自由配置。

推荐的产品借鉴顺序是：

1. **Teable：**研究最接近 monday.com 的表格、视图、记录、自动化和 AI 工作流。
2. **APITable：**研究跨表关系、Gantt、实时协作、API-first 和项目模板。
3. **Baserow：**研究 Vue + Django + PostgreSQL 的前后端分离、API-first 和插件化数据表。
4. **Plane：**补足项目管理深度，包括工作项、依赖、Sprint、Triage、项目组合和文档。
5. **NocoBase：**研究工作流、权限、审批和低代码业务对象，但不直接把它当 PM 产品。

最终建议：`proj` 可以采用“**monday 式表格工作台 + Plane 式项目对象 + ERP 原生业务链接**”的组合，而不是照搬 Jira 的 Issue 页面或单纯复制一个 Kanban。

## 6. 行业型项目管理参考

### 6.1 律师事务所：Matter 是业务主轴

[Clio](https://www.clio.com/features/) 代表的法律事务管理不是普通 Kanban。它以 matter / 案件为中心，把客户、联系人、截止日、任务、文档、沟通、日历、工时、费用、账单、信托账户和客户门户组织到同一条案件上下文中；企业版还强调 SSO、审计轨迹、伦理墙、工作流、审批和治理。

法律场景值得抽象成通用能力：

| 法律场景 | 通用项目能力 |
| --- | --- |
| Matter / 案件 | 项目或项目模板 |
| 客户、当事人、对手方 | 项目参与方 / 外部联系人 |
| 法院或合同截止日 | 里程碑、硬截止日、提醒和升级 |
| 证据、文书、版本 | 受控文档、附件、版本和访问审计 |
| 律师、助理、外部律师 | 项目成员、角色和可见性 |
| 工时、费用、账单 | 工时 / 成本记录，与财务模块对接 |
| 保密、利益冲突、伦理墙 | 项目级、工作项级和文档级权限隔离 |
| 事项状态和客户汇报 | 状态更新、审批、客户门户 / 外部只读视图 |

对本公司的直接启示：项目不能只有负责人和截止日期，还要能保存参与方、敏感级别、证据、版本、决策和审计；“外部协作者”必须是受限角色，不能因为被加入某个项目就获得组织内全部数据。

### 6.2 工程 / 建造：进度必须和现场、文档、成本联动

[Procore](https://www.procore.com/project-management) 代表建设项目管理：现场移动端、图纸与修订、每日记录、照片、RFI、提交审批、变更、成本、预算、文档控制、排程、Punch list、时间卡和离线能力共同围绕一个工程项目。

[Autodesk Forma Build](https://construction.autodesk.com/products/autodesk-build/) 的参考重点是把办公室、现场和项目文档连接起来，同时提供成本、质量、安全、RFI、Submittal、会议、进度和 AI 辅助。

工程场景值得抽象成通用能力：

- WBS、阶段门、基线、关键路径和依赖。
- 图纸 / 规格书 / 交付物的版本、批注、提交和审批。
- RFI、问题、变更单、风险、会议纪要和责任人。
- 现场日志、照片、位置、离线采集和回传冲突处理。
- 预算、承诺、实际成本、预测、变更影响和完工验收。
- 供应商、分包商、业主和内部团队的外部访问边界。

本项目第一版只需要提供“问题、变更、风险、文档、里程碑、责任和审批”的抽象骨架；现场离线、图纸批注和复杂成本控制应单独作为工程扩展。

### 6.3 企业级工程计划：Primavera P6 的边界

[Oracle Primavera P6 EPPM](https://www.oracle.com/construction-engineering/primavera-p6/) 的强项是大型项目与项目组合的 CPM 排程、资源 / 角色容量、成本与进度关联、基线、风险、变更影响、现金流和跨项目汇总。

它提示我们区分两个层次：

1. **工作管理时间线**：适合日常任务、负责人、依赖、截止日和看板。
2. **计划控制系统**：适合关键路径、基线比较、资源平衡、挣值、成本曲线和正式工程计划。

公司项目管理首版应先完成第一层，并预留第二层的数据模型，不要在没有真实项目控制需求前直接实现完整 CPM 引擎。

## 7. 对本公司产品的需求归纳

### 7.1 核心对象

| 对象 | 说明 | P0 |
| --- | --- | :---: |
| Project | 公司级项目，含目标、范围、阶段、成员、模板、组织和状态 | ✓ |
| Work item | 任务、需求、问题、风险、变更、决策、交付物等统一进度单元 | ✓ |
| Board / View | 看板、列表、表格、日历、时间线的保存视图 | ✓（Board/List） |
| Milestone | 阶段门、硬截止日、交付验收节点 | ✓ |
| Relation | 父子、阻塞、前置、关联、重复、来源引用 | ✓（基础关系） |
| Status update | 项目经理或负责人定期汇报：进展、风险、下一步、需要决策 | ✓ |
| Project link | 与 inv、mes 或后续业务模块的受控关联 | P1 |
| Document / Evidence | 项目文档、附件、决策依据、版本和权限 | ✓（复用 L1 文件能力） |
| Time / Cost | 工时、费用、预算、实际、预测 | P1 |
| Risk / Change / Approval | 风险登记、变更影响、审批链 | P1 |
| Portfolio / Goal | 多项目组合、战略目标、资源和优先级 | P2 |

### 7.2 工作项类型建议

第一版不要为每个行业创建硬编码表；以类型 + 模板 + 字段配置承载差异：

- `task`：普通执行任务。
- `deliverable`：可验收交付物。
- `issue`：问题、异常或阻塞。
- `risk`：潜在风险及应对措施。
- `change`：范围、时间、成本或质量变更。
- `decision`：需要明确结论的决策项。
- `approval`：审批 / 阶段门工作项。
- `meeting`：会议、议程和纪要。

后续领域模板可以将 `matter`、`engineering_work_package`、`production_readiness` 映射为带有专属字段和流程的项目 / 工作项类型，而不是另建第二套任务系统。

### 7.3 看板设计

看板是首版主入口，但要避免只做“拖卡片”：

- 每列对应可审计状态，状态变更保存操作者、时间、来源和备注。
- 支持 WIP 限制、泳道、筛选、排序、快速新建、批量操作和键盘操作。
- 卡片显示负责人、优先级、截止日、阻塞、依赖、子项进度、附件和来源业务。
- 支持从 Intake / 请求表单进入待分拣列，再由项目负责人分配、排期和承诺。
- 看板只改变工作项状态；涉及 inv / mes 的业务状态仍由来源模块的服务确认。

### 7.4 计划与汇报

P1 的时间线 / 甘特应支持：

- 里程碑、任务持续时间、父子层级、前置 / 后置关系和非工作日。
- 基线快照、计划与实际对比、延期影响和关键路径提示。
- 人员工作量、团队容量、占用和过载提示。
- 项目周报 / 月报：完成项、逾期项、阻塞项、风险、变更、下周期计划和需要决策。

## 8. 与 inv / mes 的边界与集成

### 8.1 总体关系

```mermaid
flowchart LR
    A[公司目标 / 客户承诺] --> P[project 项目]
    P --> M[里程碑 / 阶段门]
    M --> W[工作项 / 看板 / 风险 / 决策]
    W --> I[inv 物料申请 / 库存 / 资产]
    W --> E[mes 生产项目 / 工单 / 工序 / 报工]
    I --> S[库存与物资事实]
    E --> Q[制造执行与交付事实]
    S --> R[项目状态汇总]
    Q --> R
    R --> P
```

### 8.2 插件归属建议

建议新建：

```text
plugins/project/
  plugin.toml                 # key = project，暂定 L2，requires = []
  frontend.json
  docs/
  backend/app/modules/project/
  web/src/
  miniprogram/src/            # P1 再接入现场 / 移动场景
```

设计原则：

1. `project` 只依赖 L1；不强依赖 `inv` 或 `mes`，这样三者可以独立部署。
2. `inv`、`mes` 通过公开 Service、事件或受控关联接入，不由 project 直接写对方表。
3. 跨插件引用优先保存 `source_type`、`source_id`、展示快照和链接关系；来源业务的真实状态由来源插件拥有。
4. 若未来需要高性能报表，再由 inv / mes 自己拥有可选的 `project_id` 或关联表，并通过迁移和契约显式接入。
5. 组织范围、权限、软删除、乐观锁、附件和审计沿用当前底座规则；不按角色名称旁路授权。

### 8.3 inv 集成候选

P1 研究以下关联，不在 P0 直接改库存记账口径：

- 项目 / 工作项发起物资申请，申请单显示项目、交付节点和需求原因。
- 物料、库存预留、领用、出库、归还、资产交接可回链到项目或工作项。
- 项目看板显示“物资待审批、待发放、缺料、已领用”等投影状态。
- 库存预警可生成项目风险或阻塞项，但不自动把库存预警伪装成已确认项目风险。
- 项目预算和物资实际成本只引用 inv 的记账事实，不在 project 重算库存余额。

### 8.4 MES 集成候选

P1 / P2 研究以下关联，不在 project 中复制生产执行：

- 公司项目可以关联 MES 生产项目、生产工单、工序或交付批次。
- 项目里程碑可以绑定“工艺确认、排程发布、首件、质量放行、成品入库、出货”等 MES 事件。
- 项目状态只读取 MES 的公开服务投影；工单、报工、质量、排程仍由 MES 修改。
- 项目风险可关联制造异常、缺料、工序阻塞和交期风险，关闭风险前要求来源事实已处理或明确接受。
- 项目甘特展示业务承诺和里程碑；MES 的设备 / 人员排程继续使用自己的时间轴和排程方案。

### 8.5 与 MES 现有“生产项目”的命名规则

为避免歧义，建议前端和文档使用：

- `project.Project`：公司项目 / 客户项目 / 工程项目 / 内部项目。
- `mes.MesProductionOrder`：MES 生产项目，面向制造执行。
- `mes.MesProjectStage`：制造项目阶段档案，面向工艺归类，不是公司项目阶段。

关联字段显示“来源业务：MES 生产项目 / 生产工单”，不把 MES 对象直接改名为通用项目。

## 9. 分期规划

### P0：项目与看板闭环

- 项目创建、编号、名称、目标、范围、组织、阶段、状态、负责人、成员和角色。
- 工作项 CRUD、类型、父子项、负责人、优先级、标签、估算、开始 / 截止日、附件和评论。
- 状态机、看板、列表、过滤、排序、批量操作、保存视图和基础关系。
- 里程碑、逾期和阻塞提示；项目概览与活动时间线。
- 统一权限、组织数据范围、版本号、审计事件、通知和 REST API。
- 项目模板：研发迭代、工程交付、内部改善、设备 / 工艺导入四类起步模板。

**P0 不做**：预算记账、真实库存扣减、生产排程、复杂审批、现场离线、外部客户门户。

### P1：计划、资源和业务联动

- Calendar、Timeline / Gantt、依赖传播、基线和计划 / 实际对比。
- 团队工作量、容量、假期、工时记录和项目成本估算。
- Intake 表单、分拣队列、工作流自动化、审批、状态周报和订阅通知。
- `project_link` 与 inv / mes 的只读来源投影及可追溯跳转。
- 风险、变更、决策、会议纪要和项目文档版本。
- 管理端之外的移动端查看、评论、拍照附件和待办处理。

### P2：行业能力包与项目组合

- 法律 matter 模板：当事人、保密级别、期限规则、文档证据、工时 / 费用和外部协作者。
- 工程模板：WBS、阶段门、图纸 / 规格书、RFI、Submittal、现场日志、变更影响和验收。
- 制造项目模板：项目交付、工程变更、试制、生产准备、MES 工单和 inv 物料链路。
- Portfolio、目标、跨项目资源、预算、预测、风险热力图和管理驾驶舱。
- 对外只读门户、供应商协作、客户状态更新和访问审计。

### P3：AI-native 能力

AI 能力按“只读分析 → 草稿建议 → 人工确认写入”分级：

- 从会议纪要、邮件或上传文档提取工作项、负责人、截止日和风险草稿。
- 基于项目历史生成周报、状态摘要、延期原因候选和下一步建议。
- 自动识别阻塞链、重复工作项、逾期模式和负荷过高团队。
- 对 inv / mes 只调用已授权公开查询，生成“缺料风险 / 生产阻塞 / 交付风险”解释，不自行改变库存或生产状态。
- 所有 AI 建议保留来源、提示词版本、用户确认人、写入时间和可回滚记录。

## 10. 验收指标与非功能要求

### 10.1 产品验收

- 新用户能在 5 分钟内创建项目、添加成员、创建工作项并拖动完成一次状态流转。
- 同一工作项在看板、列表和项目概览中保持一致，不出现视图间状态漂移。
- 任意状态、负责人、截止日、依赖和权限变化都能追溯操作者、时间、前后值和原因。
- 逾期、阻塞、无负责人、未关闭风险和即将到期里程碑能在项目首页看到。
- 项目模板创建后，状态、字段、角色、视图、通知和验收标准一起生效。
- 外部来源关联失效时保留历史快照和失效原因，不删除项目历史。

### 10.2 架构与安全验收

- `project` 可独立部署，不因为未安装 inv / mes 而无法启动。
- project 不直接写 inv / mes 业务表；跨模块写入必须通过来源模块公开 Service 或明确事件契约。
- 所有查询同时经过租户、组织、项目成员和对象级权限校验；外部协作者只能访问被授权项目。
- 附件通过 L1 文件能力保存和下载，权限随项目 / 工作项范围校验。
- 关键写操作使用 `version_no` 或等价的乐观锁，避免并发拖拽和批量更新覆盖彼此修改。
- 迁移、菜单、权限、AI 资源和插件版本遵循现有插件四阶段生命周期；设计文档不等于目标库已升级。

### 10.3 业务指标

- 项目按期完成率、延期天数、里程碑按期率。
- 工作项周期时间、WIP、阻塞时长、逾期率和返工率。
- 有负责人 / 有截止日 / 有下一步的工作项比例。
- 风险识别到关闭的平均时长、变更批准时长、决策等待时长。
- inv 关联项目的缺料阻塞率、物资申请处理时长。
- MES 关联项目的生产准备完成率、工单阻塞时长、交付风险闭环率。

## 11. 下一步调研与决策清单

在开始编码前，建议先完成以下工作：

1. 访谈 3 类内部用户：项目负责人、执行人员、管理层；各收集 2 个真实项目。
2. 选一个制造交付项目、一个内部改善项目做纸面走查，记录现有 Excel、群聊、邮件和审批节点。
3. 确认公司项目类型：客户交付、研发、工程、设备、质量改善、内部 IT 是否共用一个项目模型。
4. 确认项目的组织边界、外部协作者、保密等级、文件归档和审计留存要求。
5. 对 inv / mes 公开 Service 做接口盘点，先定义只读投影和来源链接，再决定是否增加显式关联字段。
6. 做 OpenProject、Plane、Jira、Asana、Procore 的试用 / 沙盒验证，使用同一个真实项目样例，不只看宣传页。
7. 评审插件 key、层级、表前缀、权限编码、菜单位置、移动端边界和迁移策略。
8. 形成 P0 原型：项目首页、工作项详情、Kanban、项目模板、项目状态更新五个页面。

## 12. 参考资料

### 开源产品

- [OpenProject About / Open Source](https://www.openproject.org/about-us/)
- [OpenProject Collaboration Features](https://www.openproject.org/collaboration-software-features/)
- [OpenProject Pricing / Community and Enterprise comparison](https://www.openproject.org/pricing/)
- [Plane Open Source](https://plane.so/open-source)
- [Plane Operating Manual](https://plane.so/operating-manual)
- [Taiga Features](https://taiga.io/)
- [Taiga backend license](https://github.com/taigaio/taiga-back)
- [Redmine official overview and features](https://www.redmine.org/)
- [Redmine license](https://github.com/redmine/redmine/blob/master/LICENSE.txt)
- [Vikunja Features](https://vikunja.io/features/)
- [Vikunja Views](https://vikunja.io/help/views/)
- [Vikunja repository and license](https://github.com/go-vikunja/vikunja)

### Vue + Python / JavaScript 专项

- [Pulse repository](https://github.com/mithtech-is/Pulse)
- [NearBeach repository](https://github.com/nearbeach/NearBeach)
- [BatchProjects repository](https://github.com/BatchNepal/batch_projects)
- [Zyra repository](https://github.com/fauzanramadhani/Zyra)
- [Simple Kanban repository](https://github.com/saamoff/simple-kanban)
- [TaskView documentation](https://taskview.tech/docs/getting-started)
- [Frappe UI](https://github.com/frappe/frappe-ui)
- [ERPNext documentation](https://docs.erpnext.com/index)

### 放宽技术条件后的 Star 排名

- [Plane repository](https://github.com/makeplane/plane)
- [Huly Platform repository](https://github.com/hcengineering/platform)
- [WeKan repository](https://github.com/wekan/wekan)
- [Kaneo repository](https://github.com/usekaneo/kaneo)
- [Taiga backend repository](https://github.com/taigaio/taiga-back)
- [Taiga frontend repository](https://github.com/taigaio/taiga-front)
- [Taiga Docker deployment](https://github.com/taigaio/taiga-docker)
- [ERPNext repository](https://github.com/frappe/erpnext)

### monday.com 风格的表格工作台

- [Teable repository](https://github.com/teableio/teable)
- [APITable repository](https://github.com/apitable/apitable)
- [Baserow repository](https://github.com/baserow/baserow)
- [Baserow technical architecture](https://github.com/baserow/baserow/blob/develop/docs/technical/introduction.md)
- [Grist Core repository](https://github.com/gristlabs/grist-core)
- [NocoBase repository](https://github.com/nocobase/nocobase)
- [NocoDB repository and license](https://github.com/nocodb/nocodb)

### 商业产品与行业参考

- [Jira project management features](https://www.atlassian.com/software/jira/features)
- [Asana core features](https://asana.com/features)
- [monday.com project management](https://monday.com/product/project-management)
- [ClickUp product features](https://clickup.com/features)
- [Microsoft Planner / Project](https://www.microsoft.com/en-us/microsoft-365/planner/microsoft-planner)
- [Clio legal software features](https://www.clio.com/features/)
- [Clio matter management and legal case management guidance](https://www.clio.com/en-gb/features/case-management/)
- [Procore construction project management](https://www.procore.com/project-management)
- [Autodesk Forma Build](https://construction.autodesk.com/products/autodesk-build/)
- [Oracle Primavera P6 EPPM](https://www.oracle.com/construction-engineering/primavera-p6/)

### 本仓库相关设计

- [inv README](../../../inv/README.md)
- [MES 说明](../../../mes/docs/README.md)
- [MES 总体设计](../../../mes/docs/mes-design.md)
- [MES 数据库与实现映射](../../../mes/docs/database-design.md)
- [当前插件架构契约](../../../core/docs/foundation-platform/current-plugin-architecture.md)

