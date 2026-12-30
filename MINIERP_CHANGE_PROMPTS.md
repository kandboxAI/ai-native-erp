# Mini ERP 修改要求提示词汇总

本文档汇总本次对话中提出的、需要对代码、数据库、前端、文档或 Git 状态进行修改的要求，便于后续复用和验收。

## 一、原始修改要求

### 1. 启动应用并重建样例环境

> 请运行 `sample_app` 里面的 app 的前后端，Docker 里面 pg 和 redis 有了，请用新的 schema，灌入新的样例数据。

验收要点：

- 启动后端和前端。
- 使用 Docker 中已有的 PostgreSQL 和 Redis。
- 使用新的租户 schema，不复用旧业务 schema。
- 重新生成并灌入样例数据。

### 2. 登录配置

> 当前前端里面没有 mini 的模块了，请加上。

> 当前前端的 `admin@admin.com` 用原来的密码登录失败，请检查。

> 密码使用用户指定的开发环境密码（明文密码不写入仓库）。

验收要点：

- `admin@admin.com` 可以登录。
- Mini 模块出现在前端菜单和路由中。
- 开发环境密码不要写入生产配置或提交到版本库。

### 3. 员工删除关联保护

> 我要删除一个员工，报错：记录已有关联业务，请先处理关联记录；历史核算和资金记录不能级联删除。

验收要点：

- 员工存在历史核算、资金或其他业务关联时，不允许级联硬删除。
- API 返回明确的关联记录保护提示。
- 删除逻辑应保留历史数据完整性。

### 4. `sample_app` 重命名为 `mini`

> `ai-native-erp/plugins/sample_app` 这个名字改成 `mini`，目录和里面 app 模块的名字都改。

验收要点：

- 插件目录改为 `plugins/mini`。
- Python 模块路径改为 `app.modules.mini`。
- 前端、小游戏端、插件配置、路由、菜单、测试和文档中的运行时标识同步改为 Mini。
- 新 API 使用 `/api/mini`。

### 5. 更新 Mini ER 图

> 当前 `ai-native-erp/plugins/mini/docs/data-dictionary/er-diagram.html` 是原来 core 旧版本的 ER 图，请更新成 mini 的 ER 图。请参考 `ai-native-erp/plugins/mini/docs/data-dictionary/er-diagram-construction-rules.md` 的规则。必要的时候更新生成规则，确保一致，讲明更新了什么规则。

验收要点：

- ER 图从当前 PostgreSQL 的 `public` 和 `t_mini` 系统目录生成。
- 不再使用旧 core/教育版数据字典作为 Mini ER 图数据源。
- `mini_*` 是 Mini 新库唯一的业务表前缀。
- 表、字段、主键、真实外键、可空性和数据库注释来自数据库目录。
- 未归类表必须报错，不能静默归入其他领域。
- 统一审计字段和审计动作人关系不显示在 Mermaid 业务图中，但保留在详情面板。
- 当前 ER 图按 13 个实际业务领域生成。

### 6. Mini 数据库结构去重与 core 复用

> mini 里面设计数据库仍然是 `sample_app_` 开头的，请用一个新的 schema，mini 开头，重新生成库。里面跟 core 重复的，比如 employee 里面有人名 full name，就是重复信息，需要删除，要利用 `md_person` 的信息，core 里面已经有登录账号，也应该使用 core 的应用账号。

验收要点：

- 租户 schema 使用 `t_mini`。
- Mini 业务表使用 `mini_*` 前缀，不保留 `sample_app_*` 物理兼容前缀。
- `mini_employee` 删除 `full_name` 等与 core 重复的身份字段。
- `mini_employee.party_id` 引用 `md_person.party_id`，姓名从 core 人员主体读取。
- 租户内用户通过 `sys_user.auth_user_id` 复用 core `public.auth_user`。
- 重建迁移和样例数据，确保新库结构与代码一致。

### 7. 移除旧兼容入口并重新生成

> `sample_app` 不需要保留为旧 API/权限兼容标识，重新生成库和样例数据。

验收要点：

- 不保留 `sample_app` API 路径、权限键、菜单键或插件兼容标识。
- 使用 `mini:access`、`mini:bank:archive` 等 Mini 权限键。
- Mini 租户和插件绑定处于启用状态。
- 旧 `sample_app` 租户入口停用；旧 schema 如需保留，只能作为不可用历史数据，不作为兼容入口。
- 重新执行 Mini migration 和 demo seed。

### 8. 创建分支并提交当前修改

> 请把目前为止的修改提交到一个新的 branch，名字 `minierp`。

验收要点：

- 创建并切换到 `minierp` 分支。
- 提交当前工作区修改。
- 提交信息应能说明 Mini 重命名和 ERP schema 重建内容。
- 系统生成的 `.DS_Store` 等临时文件不纳入提交。

## 二、统一验收命令

```bash
# 源码、依赖和迁移检查
DEBUG=true APP_ENV=development \
  plugins/core/backend/.venv/bin/python scripts/erp.py check

# 后端测试
DEBUG=true APP_ENV=development \
  plugins/core/backend/.venv/bin/pytest -q

# 前端构建
cd plugins/core/web
pnpm build

# ER 图生成
plugins/core/backend/.venv/bin/python \
  plugins/mini/docs/data-dictionary/tools/gen_mini_er.py \
  --container ai-native-erp-postgres-1 \
  --database erp_foundation \
  --db-user erp \
  --tenant-schema t_mini \
  --output plugins/mini/docs/data-dictionary/er-diagram.html
```

## 三、当前结果摘要

- 前端地址：`http://127.0.0.1:8848`
- 后端地址：`http://127.0.0.1:8000`
- 当前租户：`mini` / `t_mini`
- Mini API 前缀：`/api/mini`
- Mini 权限前缀：`mini:`
- `mini_employee` 不包含 `full_name`。
- ER 图快照：89 张表、13 个领域、404 个数据库外键。
- 后端测试结果：247 passed、1 skipped。
- 当前 Git 分支：`minierp`。

