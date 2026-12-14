# 维修工单 0.1.0：待迁移源码包

> 使用入口：[快速接入](../../docs/business-plugin-integration.md) · [统一命令（Windows/Linux）](../../docs/plugin-commands.md) · [套件](../../docs/business-suites.md) · [Harness 同步](../../docs/harness-sync.md)。以下适配记录仅说明业务范围，不代表当前目标库状态。


这是源码适配交付，不是已完成数据库开通的正式安装包。

- 职责层：L2；拥有模块：repair_order。
- 明确依赖：仅依赖 core；拥有 2 张业务表。
- 只适用于新的 core 基线开发；旧业务库仍沿用原迁移链，不能直接切换。
- 按用户要求尚未生成本插件迁移；没有升级数据库或启用任何租户。
- 使用 `plugin_cli install <包路径> --source-only` 导入待开发源码。此时不要添加到运行部署或尝试开通租户。
- 需要本轮更新的底座源码：身份提供器遵守租户启停，组合菜单按明确归属校验。
- 迁移准备完成、审核并正式打包后，才使用 `--deploy` 及应用管理中的启用。
- HTTP 快照由 CLI 离线生成；没有访问数据库生成表快照、调用向量模型或重建索引。
