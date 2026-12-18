# 经营业务插件

经营插件提供内部员工与外包人员、月度考勤、定薪、工资核算、社保缴费、项目合同与回款、资金账户、往来款、费用报销及员工自助页面。插件标识为 `mini`，公开版本为 `0.1.3`，依赖 ERP 底座，采用 MIT 许可证。

菜单、权限和模块的默认名称是「经营」。登录页、管理端工作台眉题使用部署展示方案里的产品名称；未配置时为「综合管理系统」。在仓库根目录放置不提交的 `branding/profiles/<名称>.json`，并用环境变量 `ERP_BRANDING_PROFILE` 选择。方案的 `plugin_key` 必须是当前部署里的插件。修改后重新构建管理端并重启后端。已开通租户执行 `python scripts/erp.py dev sync --schema <租户 schema>` 后，仍使用旧默认名「快盒」的菜单、权限和模块名称会改为「经营」；已经改成其他名称的保持不变。

```json
{
  "plugin_key": "mini",
  "branding": {
    "title": "示例企业",
    "mark": "示"
  }
}
```

## 安装和开通

以下命令在仓库根目录执行。先完成根 README 中的底座环境准备。新库先执行 `python scripts/erp.py init`，已有库按数据库维护说明备份并升级。

```powershell
python scripts/erp.py use mini
python scripts/erp.py check
python scripts/erp.py db revision --plugin mini --schema t_default
# 审核目标环境生成的差异后执行
python scripts/erp.py db upgrade --plugin mini --schema t_default
```

`t_default` 替换为实际租户 schema。随包保留的 `6d6f916d9fdc` 是原有空基线，业务表由各环境按当前模型生成、审核和升级。初次启用也须完成上述数据库差异流程。已有库保留已执行迁移记录，增量文件随目标数据库备份。

更新后端并在 `plugins/core/web/` 安装依赖、执行 `pnpm build`。启动管理端，在应用管理启用经营插件。经营管理分配 `mini:access`；本人报销分配 `mini:reimbursement:self`。该权限只打开经营下的「连接 AI」「工资 / 工资核算」和「资金 / 费用报销」，接口只返回本人数据。员工角色还可进入「项目管理 / 任务」，项目筛选只包含本人作为项目成员的项目；「项目」台账仍仅管理员可见。日报保存时先给出 AI 评审，本人确认后才提交。评审只读取本人担任任务负责人或参与者的任务，并按正文关联多条任务；未开始或进行中、但今日工作和明日计划都没写到的任务列为未报告，明日计划里写到预计完成的任务算已报告。员工可在任务页修改自己可见任务的状态；分析完成后，也可在日报的关联任务上直接修改本人负责或参与的任务状态，未报告列表不能改状态。任务负责人必须是该项目的成员。管理员可在项目页生成进展说明，该说明不修改任务状态。历史来源台账另外需要 `mini:history`。内部员工登录账号关联在内部员工页维护。已开通租户不要使用 `dev sync`。部署版本高于已安装版本后，在应用管理对经营套件执行「升级整套」，补齐「连接 AI」菜单。版本号相同的再次启用不会重跑目录同步。

首次使用先维护组织、定薪和缴费基数。租户开通会幂等补齐必要字典、默认计薪参数，以及角色编号 `mini_employee`（员工）和已确认的本人菜单。开发环境还会补登录名 `employee`、员工编号 `E0001` 的预设账号，并绑定到该角色；已有账号不重置密码。正式环境不创建这个预设账号。演示种子目前为空，发布内容不附带客户账簿。

## 员工自助与 AI / MCP

员工与管理员共用管理端登录。员工在经营里查看并办理本人的费用报销、工资明细和软件报销；核算、封账、导出、驳回和付款入账仍仅管理员可用。MCP Streamable HTTP 挂在主后端同进程，地址为：

`{MINI_EMPLOYEE_MCP_PUBLIC_URL}/mcp/mini/employee`

复制公开参数模板到宿主的私有配置位置，已有文件直接编辑。

```powershell
New-Item -ItemType Directory -Force plugins/core/backend/config/plugin | Out-Null
if (Test-Path plugins/core/backend/config/plugin/mini.env) { throw "配置文件已存在，请直接编辑" }
Copy-Item plugins/mini/config/.env.example plugins/core/backend/config/plugin/mini.env -ErrorAction Stop
```

将 `MINI_EMPLOYEE_MCP_PUBLIC_URL` 设为管理端公网 HTTPS 源地址（无路径），例如 `https://k.kuaihe.tech`。不再单独监听员工端口，也不再运行 `python -m app.modules.mini.employee_mcp`。文件存储复用底座配置，直传服务需允许管理端来源 CORS。

登录管理端「经营 / 连接 AI」可复制 MCP 地址并签发短期凭证。需要访问本机发票的桌面客户端可配置 stdio 本地桥接 `python -m app.modules.mini.employee_mcp_local`，工作目录为 `plugins/core/backend/`。桥接需要明确设置 `KUAIHE_EMPLOYEE_MCP_URL` 和 JSON 数组形式的 `KUAIHE_INVOICE_ROOTS`。桥接仅读取授权目录内的原件。

AI 准备申请并上传原件后，本人在管理端核对并提交；管理端随后办理实际付款。软件报销沿其工资归属月份登记。金额、税率、费率和历史工资的完整性需由经办人员核对。

MCP 凭证与管理端登录凭证分别校验：人工确认使用正常登录 JWT；AI 工具调用使用 `aud=mini-employee-mcp` 的专用 Bearer。

## 验证和源码包

管理端回归在仓库根目录执行

```powershell
node --test plugins/mini/web/tests/organization-context.test.mjs
```

后端测试位于 `plugins/core/backend/tests/test_mini_*.py` 与 `test_sample_app_employee_mcp*.py`。配置独立测试环境后，在 `plugins/core/backend/` 运行对应 pytest 文件。测试使用 mock，不以真实客户数据库作为测试库。

```powershell
python scripts/erp.py pack mini
```

源码包收集插件、配置模板、许可证及原有迁移。包安装后仍需在目标环境生成并审核数据库差异，再由应用管理开通或升级。AI 表和接口快照通过独立 Harness 同步命令在目标环境生成。

小程序当前只提供插件可访问性检查入口，完整业务操作使用管理端。
