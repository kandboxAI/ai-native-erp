# 摄像头对接部署说明

主说明维护于仓库 `docs/foundation-platform/head-teacher-supervision-icc.md`。

摄像头配置、客户端、校准 CLI 与 HLS 播放支持随 EDU 插件交付。部署机在 `backend/.env` 设置 `ICC_*` 凭据；在 `backend/` 执行 `python -m app.modules.head_teacher_supervision.icc.discover --schema <目标租户schema>` 生成绑定模板。该操作会访问真实 ICC，需要先核对目标。绑定位于配置路径的租户子目录，不自动读取旧分支的全局绑定文件。

查看需要 `head_teacher_supervision:view`；诊断和生成模板需要 `head_teacher_supervision:configure`。代码不变更数据库结构，新增权限通过现有租户配置同步与授权流程生效。HTTPS 页面需可访问的 HTTPS ICC 流媒体地址，可选 HEVC WASM 软解按 [EDU 接入说明](edu-plugin-integration.md#可选配置)配置。TS 流的 query token 应在部署网关日志中隐藏。历史抓图依赖 ICC 抓图计划，不是即时抓拍。
