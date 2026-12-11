# 在 DSH 中运行 ERP 管理端

此本地组合包把现有 ERP Vue 管理端显示在 DSH 主面板，并加载受控 ERP 工具。安装试验包需要相邻的 Harness 源码和已构建的组件。ERP 前端、后端及其依赖按原方式独立部署。

## 原版 DSH 桌面端安装

1. 按 [ERP 开发上手](../../plugins/core/docs/developer-quickstart.md) 启动 ERP 后端，再在 ERP 仓库的 `plugins/core/web` 目录执行以下 PowerShell 命令启动管理端。这个配置同时允许原版 DSH 桌面端和本地 DSH Web 嵌入 ERP。

   ```powershell
   $env:VITE_DSH_EMBED_ORIGIN = 'dsh-app://app,http://127.0.0.1:3080'
   pnpm dev --host 127.0.0.1 --port 8848 --strictPort
   ```

   仅供桌面端使用时，变量值可设为 `'dsh-app://app'`。构建部署时也需要在构建前配置此变量。如果前端部署设置了嵌入策略，应允许实际使用的 DSH 来源。

2. 在原版 DSH 的 **插件 → 添加插件** 中输入 `.tgz` 的绝对路径，并安装启用。安装端只需要这个压缩包。包的 DSH 版本以文件名中的 `dsh-<版本>` 为准。可在桌面应用的「关于 DeepSeek Harness」中查看安装版本。
3. 创建或打开一条 DSH 会话，再点击左侧 **ERP** 进入现有管理端并用 ERP 账号登录。这样工具会把登录身份绑定到该会话。智能体使用 DSH 中配置的模型，可查询有权访问的业务数据，或打开 ERP 管理页面。

### 创建或修改 ERP 数据

在当前 DSH 会话的输入框旁将访问模式选为 **工作区内修改**，然后让智能体提交操作。确认卡出现后，核对待写入内容并允许本次操作。内置的 **完全权限** 预设采用「从不询问」审批策略，会自动拒绝 ERP 写入所需的确认请求。在聊天里回复「确认创建」不会替代确认卡。

智能体提交前应通过 `erp_discover` 核对接口和请求字段。遇到参数校验失败时，应先修正请求，再发起一次新的确认。

### 生成压缩包

先在配套 Harness 源码目录执行 `pnpm install --frozen-lockfile` 和 `pnpm build:artifacts`。再在 **ERP 仓库根目录**执行下列命令。将源码路径和目标 DSH 版本替换为实际值。

```powershell
node scripts/dsh-erp-poc/pack-desktop.mjs --harness-root 'D:/workspace/erp-agent-harness' --dsh-version 0.2.2-rc.5
```

压缩包生成在 `dist/`。默认连接 `http://127.0.0.1:8848/` 的 ERP 管理端和 `http://127.0.0.1:8000/` 的 API。异机部署用 `--web-url` 和 `--api-url` 在打包时填入 ERP 的实际地址。打包过程使用已构建的面板和工具，并将独立依赖纳入压缩包。DSH 的共享运行时由原版客户端提供。

## 本地试用

1. 按 [ERP 开发上手](../../plugins/core/docs/developer-quickstart.md) 启动有权使用的测试 ERP 后端。下例假设 API 地址为 `http://127.0.0.1:8000`。
2. 在 ERP 的 `plugins/core/web` 目录启动管理端。浏览器打开 DSH 时使用同一个地址来源，包括协议、主机名和端口。

   ```powershell
   $env:VITE_DSH_EMBED_ORIGIN = 'http://127.0.0.1:3080'
   $env:VITE_API_BASE_URL = 'http://127.0.0.1:8000'
   pnpm dev --host 127.0.0.1 --port 8848 --strictPort
   ```

3. 在 Harness 仓库根目录执行。首次使用 Harness 源码时先运行 `pnpm install --frozen-lockfile` 和 `pnpm build:artifacts`。将 `$erpRoot` 替换为这个 ERP 仓库的绝对路径。临时 DSH 主目录独立保存试验配置和会话。

   ```powershell
   $erpRoot = 'D:/workspace/ai-native-erp'
   $env:DSH_HOME = Join-Path ([System.IO.Path]::GetTempPath()) 'dsh-erp-poc'
   $env:ERP_DEV_URL = 'http://127.0.0.1:8848/'
   $env:ERP_API_URL = 'http://127.0.0.1:8000/'
   $pocPackages = @(
     'link:./packages/client/ui-erp-web'
     'link:./packages/integration/tool-erp'
     "link:$erpRoot/scripts/dsh-erp-poc"
   )
   pnpm dsh plugin --profile web add --offline @pocPackages
   pnpm dsh --profile web --port 3080
   ```

4. 完成 DSH 首次启动引导，打开左侧的 **ERP** 主面板，使用 ERP 测试账号登录。使用智能体前，在 DSH 配置可用模型并创建会话，按测试环境准备 [ERP 工具目录](../../plugins/core/docs/harness-sync.md)。然后在该会话中查询账号有权读取的业务数据，或请智能体打开 ERP 页面。从 ERP 面板登出后，再试一次查询，工具应要求绑定 ERP 登录。

源码试验使用单个本地 DSH 浏览器窗口。部署到其他地址时，`VITE_DSH_EMBED_ORIGIN` 需要包含用户访问的 DSH 地址来源。企业模型网关、岗位上下文及行业技能可按实际部署接入。
