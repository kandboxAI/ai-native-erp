# 接入 EDU 教育套件

先完成 [ERP 底座环境准备](../../../README.md)。在 ERP 根目录执行：

~~~powershell
.\scripts\erp.ps1 use edu
.\scripts\erp.ps1 check
~~~

命令自动加入共享库存和知识库依赖。合并保留现有选项。独立 EDU 环境可以使用 use edu --replace，随后重启后端与管理端。Linux 可用 sh scripts/erp.sh 执行相同参数。

## 开通租户

完成数据库迁移后，用管理员账户进入「系统管理 → 平台配置 → 应用管理」，为目标租户升级或开通 EDU 套件，核对角色权限后重新登录。全新租户先按底座 README 初始化。现有环境先备份，并按 [数据库维护](../../core/docs/database-workflow.md)核对该租户的底座、依赖和 EDU 模型差异。在隔离环境验证后生成、审阅并执行本地增量。例如，将 t_actual 换成你的目标租户 schema，在目标库执行以下命令。EDU 的依赖选择会覆盖 core、inv 和 knowledge 的模型差异。

~~~powershell
.\scripts\erp.ps1 db revision --plugin edu --schema t_actual
# 审阅生成的本地迁移后执行
.\scripts\erp.ps1 db upgrade --plugin edu --schema t_actual
~~~

迁移、演示数据导入和运行服务是独立操作。只运行原有库存或 MES 的环境也需要审核本次 core 和 inv 模型差异，使用 db revision --plugin inv 和 db upgrade --plugin inv 选择各自的租户。

已使用合并前 hr、ar、fac、tkt 插件的部署按 [EDU 归并说明](edu-consolidation.md)升级。

## 可选配置

- 课件、教案、作业等本地文件目录需要持久化。由运维人员填写后端运行环境中的配置值，不进入源码包。
- 只有需要录入或按证件号匹配时才配置 PERSON_IDENTITY_ENCRYPTION_KEY。使用单独保管的 Fernet 密钥，并与数据库备份一起保管密钥的恢复途径。批量招生自动创建的学生和家长账号使用随机初始密码，管理员需通过账号管理重置并安全交付首次登录密码。
- 课程资料和岗位知识功能使用实际组织的知识库连接。按 [知识库说明](../../knowledge/docs/README.md)配置服务与凭据。
- 班主任巡查使用 ICC 时按 [ICC 配置说明](head-teacher-supervision-icc.md)接入。默认使用浏览器原生或 HLS 播放路径。需要 h265web.js 软件解码时自行取得授权，在同源 edu-hevc-sdk/ 目录部署脚本和 WASM，再在管理端构建环境中启用 VITE_EDU_HEVC_SOFTWARE_DECODER。
- 使用外部模型、识别或搜索服务前，在目标环境单独配置模型、账号和网络权限。

## 工资导入兼容

工资导入模板使用「其他人员工作表」接收其他人员的明细。导入旧工作簿时，如提示分类无法识别，将对应工作表重命名为新版模板中的工作表名称后重试。已有工资条中的旧分类在工资管理页面归入「其他人员」，原导入记录保留。

## 源码包

~~~powershell
.\scripts\erp.ps1 pack edu
~~~

默认输出到 dist/suites/。目标端用 .\scripts\erp.ps1 install <套件 ZIP> 导入。套件包含 EDU、inv、knowledge 和各自公开基线，需使用支持 EDU 的配套开源底座。数据库、凭据、环境增量、检索快照和客户资料由部署方在其环境中管理。
