# EDU 归并规则（0.2.0）

| 发布单元 | 包含内容 | 依赖 |
| --- | --- | --- |
| edu | 教育、人事 hr、应收 ar、后勤 fac、维修 tkt | inv、knowledge |
| inv | 物资与库存 | core |
| mes | 制造业务，仍独立发布 | inv |

教育套件包含 edu、inv、knowledge。L2/L3 表示模块职责，不要求各自发布插件。

## 开发规则

- 模块目录、公开 Service、表名、权限及 API 路径保留。
- 四个内部模块统一由 edu/plugin.toml 登记，统一版本、打包、租户启停和 AI 归属。
- 后续内部模块用 `db revision --plugin edu` 生成本环境差异，不提交增量；core、inv 按归属处理，见[数据库维护](../../core/docs/database-workflow.md)。
- 原清单和快照归档在 `plugins/edu/legacy/`，不参与活动注册。

## 旧实例兼容

- 先更新底座，再使用新 EDU；旧安装记录须显式升级至 0.2.0，才能访问归并后的模块。
- `replaces = ["hr", "ar", "fac", "tkt"]` 接管旧模块；旧租户记录保留，但不再独立授权。
- 已发布迁移及版本号保留；新流程按模型维护本环境，不追旧共享链最新头。旧未提交增量移到本地兼容目录，不删除版本记录、不使用 stamp。
- 停用 EDU 保留业务数据；升级保留原启停状态。导入保留本地修改保护。
- Harness 提供器统一归 edu，原权限、模块策略和字段白名单保留；迁移后需重新同步快照及索引。

[接入使用](edu-plugin-integration.md)
