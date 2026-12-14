# 部署数据模板

岗位导入和安全通知初始化都通过 --file 指定部署方准备的 JSON。使用对应脚本的 --help 查看参数；预览后确认目标，再按需要执行写入。

岗位文件使用 format_version=2，包含 departments、positions、可选 assignment_candidates。用 --check-file 离线校验，或用 --write-mapping 生成环境映射。安全通知文件为模板数组，字段参照 SafetyTemplateInput。
