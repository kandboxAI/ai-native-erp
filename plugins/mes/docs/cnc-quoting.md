# MES 加工询价与报价

运行配置模板随包位于 `plugins/mes/config/.env.example`，实际值放在宿主 `plugins/core/backend/config/plugin/mes.env`。原 `plugins/core/backend/.env` 继续兼容，独立文件同名项优先。`MES_CNC_MAX_CONCURRENT_JOBS` 每个后端进程默认 1，可设为 1～16。修改后需重启后端，启动日志会列出 `mes.cnc.analysis` 等核价通道。安装升级保留宿主配置，模型及 OCR 密钥只填写在目标环境。详情见[插件运行配置](../../core/docs/plugin-configuration.md)。

入口为 **生产管理 → 加工询价**（`/mes/quoting`），支持 `?part_id=<UUID>` 定位零件。

## 销售询价自动识别

在「销售管理 → 询价报价」提交工程报价后，每个有主附件的货品自动排队。只保存草稿不触发，历史询价不会批量补跑。新建后直接提交和草稿提交使用同一流程。任务按货品、主附件及制造要求去重，原件或要求变化后重新提交会重新识别。换补充附件不会重复计费。

管理员在宿主的 MES 配置中设置 `MES_CNC_QUOTATION_AUTO_RECOGNITION`，重启后端及任务进程后生效。此设置适用于该进程服务的所有 MES 租户。三维模型只在本地解析。

- `local` 为默认值，仅本地解析三维几何和 PDF 文字层中有明确标注的字段，扫描图可能无结果。
- `cloud` 允许将二维主图交给已配置的 OCR 和 AI 服务，可能产生费用。启用前须确认数据外发授权并配置两项服务凭据。缺少凭据时保留本地结果。关闭授权并重启后，尚未执行的旧任务也不再自动外发。
- `off` 关闭自动识别。具备加工核价权限的工程师仍可选择货品并确认手动识别。

后台任务 `mes.quotation.recognition` 在独立通道按租户领取任务，复核提交人权限、询价范围和主附件。排队任务重启后继续处理，超时任务需人工重试，避免重复产生外部费用。快速识别仅提取参数，不匹配工序或生成工时和价格。自动任务只写识别表，询价版本、价格及审批状态不变。

工作台顶部显示识别进度和「重试失败项」。未编辑且未报价的货品可自动带入建议，已开始录入时可点「补入识别空项」。已保存的报价不自动更新。识别失败时仍可按原规则手工填报、保存和提交审核。仅有识别建议的行不会随其他货品的「保存进度」批量报价。

升级时按[数据库维护](../../core/docs/database-workflow.md)生成并审核 MES 租户迁移，新增 `mes_quotation_recognition` 表，复用 `mes_cnc_job_status` 字典。未升级时自动识别不可用，仍可正常提交询价。启用 Harness 的环境按[同步说明](../../core/docs/harness-sync.md)更新表、接口快照及索引。

## PDF 中文预览

工单预览和加工核价都在后端渲染。对使用中文编码却指定未嵌入的 Segoe UI、Arial 等西文字体的图纸，渲染时在内存中替换单页字体。下载原件、文件摘要和核价识别文本仍使用原 PDF。

- Windows 简体中文使用宋体（SimSun），繁体中文使用细明体（MingLiU）。精简系统需安装对应的中文补充字体。
- Linux 在运行 API 和核价队列的环境中安装 Noto Sans CJK。Debian / Ubuntu 可运行 `apt-get install -y fonts-noto-cjk fontconfig`，再运行 `fc-cache -f`，用 `fc-match "Noto Sans CJK SC"` 核对。容器部署时在对应镜像中安装。

更新后重启后端和核价队列。旧核价整页图片在首次查看时按同一任务目录下的 PDF 生成独立缓存。原任务 PDF 缺失或目录只读时继续显示历史图片。历史 OCR、局部截图和报价结果不重写。

## 服务器端三维模型解析

在「生产管理 → 加工询价」或销售询价中上传单个零件即可发起核价。服务器在当前任务目录内离线读取副本，保留原附件。在线工艺分析和 OCR 仍沿用既有授权与服务。

### 选择解析器

在宿主 `plugins/core/backend/config/plugin/mes.env` 设置以下参数，修改后重启后端及核价队列。只对新发起的解析生效。

- 默认 `MES_CNC_CAD_ENGINE=open`，只使用开源路径。STEP、IGES 使用 Open CASCADE。X_T、X_B 先调用已配置的 parasolid-kit，转换校验失败时可回退 OpenSW，超时和取消不追加转换。SLDPRT、受支持的 NX PRT 依赖 OpenSW。保留的 HOOPS 和 ExchangerConv 路径在此模式不生效。
- `MES_CNC_CAD_ENGINE=auto` 为 HOOPS 优先模式。已有环境显式设置 auto 时仍沿用此配置，切到开源须改为 open。设置 `MES_CNC_HOOPS_READER_PATH` 为本机直读程序的绝对路径后，STEP/STP、IGES/IGS、SLDPRT、PRT、X_T、X_B 优先通过 HOOPS Exchange SDK 直接读取，无需中转 STEP。未配置直读时保留原流程。
- `MES_CNC_CAD_ENGINE=legacy` 跳过所有 HOOPS 路径，STEP 和 IGES 使用 Open CASCADE，原生格式需配置 ExchangerConv 或 OpenSW。可保留直读程序路径供以后切回。
- 三种模式均沿用原有 STL、PLY、3MF 网格解析和二维图纸处理。同名原生文件与配套 STEP 同时上传时优先读取 STEP。

### 安装 parasolid-kit

在 `plugins/core/backend` 使用独立的 Python 3.12 虚拟环境安装，避免转换器锁定的 OCCT 版本替换业务环境的 OCP。Windows 使用下面的命令。

```powershell
.venv/Scripts/python.exe -m venv .venv/parasolid
.venv/parasolid/Scripts/python.exe -m pip install "parasolid-kit[occt]==0.4.3"
(Resolve-Path .venv/parasolid/Scripts/python.exe).Path
```

Linux 使用以下命令。

```sh
.venv/bin/python -m venv .venv/parasolid
.venv/parasolid/bin/python -m pip install 'parasolid-kit[occt]==0.4.3'
printf '%s/.venv/parasolid/bin/python\n' "$PWD"
```

将输出的绝对路径写入 `MES_CNC_PARASOLID_PYTHON`，Windows 可用正斜杠，留空跳过此工具。按源文件导出约定设置 `MES_CNC_PARASOLID_UNIT`，默认 m，可选 mm、cm、in、ft。此值对这条路径的所有文件生效，不从几何猜测。转换启用装配实例定位和 STEP 回读校验，目标单位 mm。回读要求拓扑、单位、实体完整性校验通过，面积和体积积分相对偏差上限 0.05%，包围盒边界偏差另限 0.02 mm。核对已知尺寸后再采用，来源单位混用时优先上传配套 STEP。健康接口的 `parasolid_configured` 仅代表解释器可执行。上线前用目标版本样件验收。

### HOOPS 可选直读

直读成功时，几何结果的 `source` 为 `hoops_direct`，页面显示「HOOPS Exchange 直读」。体积和表面积取自 SDK 的单一闭合实体，包围盒由预览网格估算。模型自带的材料与密度仅供人工参考。面数上限 10000，预览三角形上限 500000。当预览网格与实体的体积或表面积相对偏差超过 2%、授权不可用、直读超时或结果无效时，改走备用解析并记录提示。此校验用于排查单位与几何异常，不能作为加工精度保证。用户停止任务时不重试。

### 构建 SDK 直读程序

Windows x64 已验证 HOOPS Exchange 2026.9.0。在仓库外配置 Tech Soft 3D 的 [SDK 和授权](https://docs.techsoft3d.com/hoops/exchange/tutorials/c/environment-setup.html)，授权由 SDK 的 `include/hoops_license.h` 提供。试用仅限内部评估。SDK、授权及含授权的编译产物均不得入库或随包分发。

在 Visual Studio 2022 开发者终端从仓库根目录执行，按实际安装位置修改示例路径。

```powershell
$sdk = 'D:/SDK/HOOPS_Exchange_2026.9.0'
$build = 'D:/SDK/mes-reader'
cmake -S plugins/mes/backend/hoops_exchange -B $build -G "Visual Studio 17 2022" -A x64 "-DEXCHANGE_ROOT=$sdk"
cmake --build $build --config Release --target mes_hoops
```

对应宿主配置示例

```dotenv
MES_CNC_CAD_ENGINE=auto
MES_CNC_HOOPS_READER_PATH='D:/SDK/mes-reader/Release/mes_hoops.exe'
```

直读程序按编译时的路径加载动态库，如需覆盖运行库目录可在配置 CMake 时指定 `-DEXCHANGE_BIN=绝对路径`。更换授权后重新编译。健康检查仅校验可执行路径，部署时应以队列运行账号实测已知尺寸的零件，例如 SDK 中的 `samples/data/solidworks/SLW_Diskbrakeassembly/captype2.SLDPRT`，参考包围盒为 17.78 × 17.78 × 7.62 mm。

### 旧版转换程序兼容

`MES_CNC_HOOPS_EXCHANGE_PATH` 可选，填写官方 [ImportExport 示例](https://docs.techsoft3d.com/hoops/exchange/tutorials/c/file-to-file-translation.html) 的可执行文件绝对路径，不可与直读程序混用。需要时在 SDK 根目录运行以下命令，生成 `../build/bin/Release/ImportExport.exe`。

```powershell
cmake -S samples -B ../build -G "Visual Studio 17 2022" -A x64 -DHOOPS_BUILD_PUBLISH=OFF
cmake --build ../build --config Release --target ImportExport
```

在 auto 模式下，若备用 Open CASCADE 解析 STEP 时只得到一个壳且文件声明一个实体，可用 ImportExport 将原件重读到独立副本，最多一次。复核实体闭合性和包围盒六个边界，任一边界偏移超过 0.02 mm 时不采用。成功时结果标记为 `normalized_step`。普通曲面和多实体不走此重试。

### OpenSW Linux 安装

在运行 MES 队列的 Linux 环境安装独立解释器。下列示例在宿主机的后端目录执行，要求 Python 3.12、venv 和 Git。容器部署时可在镜像构建阶段创建固定路径的独立虚拟环境，并在后端和队列进程中使用相同路径。

```sh
python3.12 -m venv .venv/opensw
.venv/opensw/bin/python -m pip install 'olefile==0.47' 'sldprt @ git+https://github.com/cehaho/OpenSW.git@45b4bc675c8c0b0f7f803e159bed7c094b1c7f54'
.venv/opensw/bin/python -I -c 'from sldprt.load import load_model; from sldprt.step import write_step'
printf 'MES_CNC_OPENSW_PYTHON=%s/.venv/opensw/bin/python\n' "$PWD"
```

将最后一行的输出填入 `config/plugin/mes.env`，保留虚拟环境路径，不要将解释器软链接解析成系统 Python。重启后端与队列。以低权限账户运行，限制任务的资源占用。转换子进程使用受限环境变量、独立超时和 Linux 文件大小、地址空间限制。健康接口只检查配置的解释器或程序可执行，上线前应使用目标版本的单件对照原厂 STEP 验收。外部工具 [OpenSW](https://github.com/cehaho/OpenSW/tree/45b4bc675c8c0b0f7f803e159bed7c094b1c7f54) 采用 AGPL-3.0-only。仓库不随包附带该工具。分发镜像或对外提供服务前请评估许可要求。

### 开源几何校验

- 仅 parasolid-kit 0.4.3 的特定圆角交线或参数面构造失败时，隔离进程对自动延长的曲线改用较短步长重试一次。不改变源采样和公差。单实体圆柱面上同一环沿同一直线边正反相邻折返、且端点无其他连接时，在副本中消除零面积支路。保留正常接缝和开孔。修复后仍须通过完整构造、STEP 回读和业务侧实体校验。更新转换器版本后应重新验收 X_T 和 X_B，其他版本不启用此兼容处理。
- 同一实体最多处理 8 个异常平面。极短首边引发内外环误判时只移动轮廓起点，自交修复后检查共享边和整体闭合性。网格与包围盒相差超过 0.5 mm 时触发裁剪面复核。对可证明沿参数方向单调的非有理 B 样条，用解析裁剪边界和反向变化余量限制范围。其余保留原包围盒。
- 高精度重读的体积和面积保留同一积分精度。多核机器可用隔离进程对 OCCT 二进制副本并行计算面积，异常时回退串行。拓扑检查和预览网格启用 OCCT 并行处理。

- STEP 声明一个实体但只读出一个壳时，尝试以 0.00001 mm 精度重读一次。IGES 独立曲面只允许在 0.01 mm 内完整缝合成一个闭壳，不补面。检查拓扑、闭合、包围盒边界变化（不超过 0.02 mm）和面积变化（不超过 0.1%），修复已有实体时也检查体积变化。
- 逐实体校验并积分，独立曲面不参与汇总。分离实体返回各实体体积及面积，整体尺寸为装配坐标下的包围盒，须人工复核毛坯用料。接触、重叠、嵌套或超出 32 对精确距离检查预算时，只提供预览，不输出计价尺寸、体积或面积。无法生成有效预览时按解析失败处理。
- 已通过实体校验的模型，预览网格遗漏面积同时不超过 0.01 mm² 和总面积的百万分之一时保留实体积分并提示复核，超限拒绝。所有转换和修复均保留原件。

### 解析范围与回退

- 使用 OpenSW 时，SLDPRT 读取文件保存的零件配置。X_T 和 X_B 支持 OpenSW 能解析的 Parasolid 版本。缺少格式定义时请提供 STEP。PRT 只接收已验证的 Siemens NX SPLMSSTR 单一完整几何流布局，不支持 Creo、旧式复合容器、装配和增量历史。
- 原生零件直读失败时，X_T / X_B 会先尝试已配置的 parasolid-kit。其他格式或转换校验失败时，使用已配置的 ExchangerConv 或 OpenSW 转为 STEP。两者均未配置时，auto 模式可使用已配置的 ImportExport。未配置直读的旧环境在 auto 模式下保留 ImportExport 优先的转换顺序。开放曲面不计价。三维解析失败且有配套 PDF 时，队列可以仅依据 PDF 和填写的参数生成参考报价，并提示未使用模型体积和表面积。
- 加工询价可另外提交同名 STEP，例如 `A.x_t + A.stp`、`A.sldprt + A.step` 或 `A_stp.prt + A.stp`。配套 STEP 优先，原件保留下载。请核对版本、配置、单位及尺寸。销售询价和工单只有一个模型位置，需要回退时直接选择 STEP。

## 在当前零件补充或替换图纸

在「加工询价」打开原零件，点击原件列表旁的「补充或替换图纸」。只选缺少的三维模型时，原二维图纸保留。选择同类文件时弹窗会标明将要替换的原件。更换原生模型时请一并选中新的配套 STEP，避免继续使用上一版本的几何数据。点击「更新并重新报价」后，在同一零件下创建新的在线解析任务，保留零件编号、名称、数量和历史报价快照。

首次分析失败且没有旧分析结果时，仅补件会保留已保存的人工输入。替换原件或已有分析结果时，清空当前参数和工序，重新生成并复核。请先保存未提交的编辑。排队中、运行中及当前已审核的报价不允许直接换图。销售询价生成的核价零件应回到来源销售询价更新附件，防止引用不一致。

## 业务范围

用户主流程为“上传并生成报价 → 修改完善 → 更新报价 → 审核与导出”；解析、规则补齐和首次核价在后台衔接：

- 加工询价每个零件可上传一份 PDF 和一份模型。若模型是 PRT、SLDPRT、X_T 或 X_B，可额外上传一份配套 STEP。销售询价、加工询价的单文件上限在 `plugins/core/backend/config/plugin/mes.env` 中设置，修改后重启后端。默认 `MES_CNC_PDF_MAX_MB=50`、`MES_CNC_MODEL_MAX_MB=100`、`MES_CNC_DXF_MAX_MB=30`、`MES_CNC_OTHER_MAX_MB=20`（图片、DWG、AI、PSD），取值 1～512 MB。反向代理的请求体上限须覆盖整次上传。生产工单新建、追加、替换及销售转生产均使用相同上限。PDF 按渲染总量和任务超时保护，不设固定 20 页上限。STEP（.step、.stp）及 IGES（.iges、.igs）通过 Open CASCADE 解析时支持最多 128 个闭合实体。STEP 的平面轮廓局部修复后，只有完整通过校验且几何尺寸、面积和体积变化在限制内，才会参与几何计价。存在闭壳实体但拓扑仍不通过时，若全部实体面可生成网格，则提供三维预览。可用二维图纸继续 AI 工艺分析，手动补齐毛坯和计价条件后可生成参考报价。
- 销售询价批量导入时，文件名去扩展名后先精确匹配图号或货品名称，再从货品名称中查找完整图号。多条命中时手动指定版本。仅匹配模式跳过未命中文件，新增模式按未命中的文件名建货品。点击单行上传可直接绑定该行，无需改名。
- 加工询价新建时，可一次选择一份合并 PDF 和多份模型。服务器在本地读取标题栏文字，同名页合组，按图号匹配模型。装配图、明细表和缺少文字的扫描件可能需要手动核对。提交前检查页码、文件和版本，按需勾选。多页同件可用逗号和范围调整页码，或合并整份为一件。只为勾选的组建件，按组保存拆出的 PDF 和分配的模型，同一批次共用询价数量。原始合并文件由上传者另行保管。
- 现有单件任务不会自动拆为多件。历史合并图纸包含多个图号时，请从新建入口重新选择原件分组。解析器逐页渲染，总计最多 10 亿像素。OCR 每批最多 10 页，视觉识别每批最多 3 页。远端 OCR 作业失败或返回页数不符、AI 图纸批次失败时，在时间预算内按单页重试一次。鉴权、限流等仍可能终止识别。未完整提取制造要求时不采用残缺的工艺规划。
- 三维转换或解析失败而 PDF 可读时，保留模型原件，改用 PDF，缺少参数仍需报价人员补齐。报价结果和导出标注参考报价，不使用失败模型的体积、表面积。仅有模型且无法解析时仍提示失败。
- 二维图纸支持 JPG、JPEG、PNG、DXF 和 DWG。在隔离进程中将单帧图片（最多 4000 万像素）或 CAD 布局渲染为 PDF 进行预览和 OCR。优先渲染非空图纸空间布局，无布局时使用模型空间，忽略外部图片。请检查字体、缩放和图幅。若同时提供原始 PDF 和其他二维图纸，仅以原始 PDF 为识别依据。加工询价可选择一份图片、DWG 或 DXF 搭配 STEP 或 IGES。
- DWG 依赖 [LibreDWG 的 dwg2dxf](https://github.com/LibreDWG/libredwg/releases/tag/0.15)。在运行后端的虚拟环境下放置 `libredwg/dwg2dxf.exe`（Linux 为 `libredwg/dwg2dxf`），或配置 `MES_CNC_DWG2DXF_PATH` 绝对路径。转换在当前任务目录执行，输出 DXF 上限 100 MB。OCR 发送派生 PDF，不发送 DWG 原件。
- STL、PLY 按毫米解释，3MF 读取单一模型中的单个直接网格及其构建变换并换算为毫米。不接受 3MF 组件装配、开放网格、多零件、反向或退化面。限 50 万三角面。体积、面积及外包尺寸是网格估值，不提供解析曲面或孔槽特征。报价前核对单位、尺寸及模型有效性。
- 询价、工单和核价也可保存 3MT、3DXML、SAT、AMF、AI、PSD、CGR、EPRT、SLDFTP、HCG、HSF、IFC、SLDLFP、XAML、PRTDOT、SMG。此类原件可下载，不做几何解析或 OCR。同时上传 PDF 时仅分析 PDF，单独上传时请人工报价或另行提供可解析文件。
- 已开通的开发租户用 `python scripts/erp.py dev sync --schema <实际租户> --plugin mes` 补齐 `mes_cnc_file_kind` 的 iges、drawing 和 source 字典项。
- PDF 原文、页面/局部视图、OCR 版面与 Markdown；STEP/IGES 净尺寸、体积、表面积、三维网格和几何面候选。
- 通过配置的文档/模型服务提取制造要求、整件工艺和小时/件估时，保留证据、假设和人工复核。
- 新组织首次打开报价规则时，只从当前组织已启用且有权限访问的正式工艺档案初始化自制及委外工序。初始材料清单为空。授权人员在「报价规则」中维护材料、密度、采购单价、工序费率和参考工时。已有组织的材料规则和历史报价快照继续使用原记录。
- 工序规则必须绑定真实 `process_id`，名称与加工类别取自档案；管理端取消通用规则新增、清空绑定及关键词计价入口。服务端拒绝未绑定规则，AI 仅选择绑定的正式工艺编号，核价只按该工艺取价，不按名称、类别或旧规则编号兜底。材料规则和历史报价快照保留。
- AI 生成或重新采用工艺建议时，已选用的下料、锯切制坯排在前面，其余工序保留建议中的相对顺序。待确认工序补录下料时插入首位。没有下料需求时不自动新增下料，已有人工路线保留原顺序。
- 已有环境升级前须备份并显式清理未绑定工艺的工序及外协规则；不自动删除其他租户的配置。
- 个别加工要求无法覆盖时不终止整件规划：`analysis.ai.uncovered_requirements` 逐项保留缺失内容及原因，`planning_status=partial`；已匹配正式工艺的工序仍保存、估时、补齐参数，也可单独采用。按报价人员先看价格、再人工修改的流程，未覆盖要求不阻断核价：先按已有材料及工序生成价格，快照标记 `is_reference=true` 并保存待核对项，页面及导出显示“参考报价”和未自动计入的要求。工时或费率等实际核算参数缺失仍按原机制提示补充，不虚构成本。模型优先按现有工艺的加工能力拆解，钻孔、攻丝等可归入适用加工中心工艺，不因档案没有同名条目就认定缺失；也不使用不适用的工艺凑数。
- Decimal 确定性核价、不含税报价快照、当前登录身份审核、Excel/PDF 导出、零件软删除及恢复。

加工询价用于工程核价。销售报价、客户订单及生产下达在各自的业务页面办理。

### 报价工作台交互

- 核心入口为“上传并生成报价”：提交文件、数量和可选名称后，直接衔接已有后台解析、规则补齐和自动核价。资料不足时显示待补充项，人工完善后重新核价；任务提交失败保留已上传零件，并提示从“生成报价”重试。
- 解析失败或工艺未生成时，报价区优先显示解析提示，可打开“识别依据”查看识别和工艺生成状态；空工序不显示已估算工时的成功文案。已有服务失败提示保留可排查的中文类别，不透传原始响应。
- 左侧询价任务默认收起，页头“任务列表 / 收起任务”控制展开；收起后空间交还图纸与报价编辑区。
- 在「加工与外协 → 加工工序」直接显示 AI 未选定档案的加工要求、正式工艺选择失败的工序，以及现有工序的档案绑定状态。可从待确认行选择档案并补录工序，原加工要求带入工序备注。工艺档案维护、报价编辑和报价规则维护权限齐备时，可点击「新增工艺档案并绑定」。系统在当前询价组织内新增档案和专属报价规则，并保存本次工序绑定。确认过的要求保留在原分析记录中；删除关联工序后会恢复待确认状态。
- 在「加工与外协」可上移、下移或删除工序，也可从正式工艺档案添加或替换工艺。替换时按档案切换自制或委外计价，并清空原工时、费率和计费参数。工程可手动录入或按报价规则补齐。
- 报价流程模板已从前后端移除：不再提供模板配置、追加参数、规则读写或模板明细模型，工序由图纸解析生成；保留工序参数、外协参数、材料价格及毛坯规则。生产管理的工艺路线独立保留。
- 上传、重新生成与选材不再重复展示联网授权提示。页面提示只说明业务进度、结果及下一步操作；服务密钥、环境变量、解析提供商与底层错误不在报价工作台直接展示。服务端原有权限、发送范围和 `cloud_allowed` 校验保留。
- 报价结果位于右侧顶部，优先显示不含税单价及数量合计；费用构成默认收起，“查看和修改报价明细”默认展开，切换零件时也展开。材料与费用单独成页，选材失败或有核价缺项时可从顶部进入完善页。
- AI 选材成功后，材料下拉框直接选中对应的有效规则，支持手动改选；不再只把名称放在提示或占位符里。仍按来源区分 AI 选择和人工固定绑定，材料、毛坯或规则变化后旧 AI 选择失效。材料牌号、模型净尺寸和长方体毛坯均归入“材料与费用”，制造要求页保留处理要求、公差和技术备注。
- 加工与外协按工序摘要卡片展示名称、计价方式、费率及本次核价金额，展开后编辑；外协不再展示加工类别和工时字段，计费单位、重量依据及单件最低收费均有明确标签。估时/计价依据保留在展开内容中。
- 修改后点击「更新报价」，按当前工序顺序保存并调用服务端重新核价。工程采用这版报价后，后续生成的生产工单沿用其中的工艺和顺序。编辑中保留上次总价并提示未更新，历史报价继续保留各自的核价快照。
- “材料与费用”增加“重量预估”，显示单件/整批预计净重和毛坯重量。复用当前选材/人工填写的密度，采用 `重量 kg = 体积 mm³ × 密度 g/cm³ ÷ 1,000,000`；不额外调用模型猜测重量或材料密度。STEP/IGES 净体积优先；仅有模型外接尺寸时按实心长方体计算，标为“外形估重（未扣孔槽）”，不冒充零件净重。只有毛坯尺寸时只提供毛坯重量，缺密度则提示补充。
- 零件详情的 `weight_estimate` 独立于报价费用是否齐全，`method_key` 为 `cad_volume` / `model_bounds` / `unavailable`；重量和密度以十进制字符串返回，重量单位 kg，保留 6 位小数。修改密度、毛坯或数量后提示更新；重量由服务端按保存后的参数重新计算。新报价将重量及依据固化在 `result_snapshot.weight_estimate`，报价摘要和导出沿用该快照，不回写历史；不增加数据库表字段、迁移或检索索引。
- 询价单的业务录入与 Excel 模板仅收集客户需求。工程人员确认采用 AI 报价时，系统从该报价快照带入单件预计净重，工程人员可继续调整。缺少可用净重时保留明细原值。旧版 Excel 可继续导入，重量列会被跳过。

## 实现位置与契约

后端位于 `plugins/mes/backend/app/modules/mes/cnc/`；前端位于 `plugins/mes/web/src/views/mes/quoting/`。接口统一 `/api/mes/cnc`，使用 `{code,message,data}`。通过 MES 原有清单、目录、租户任务和源码包机制接入，L1 不增加制造依赖。

`models.py` 定义表，`schemas.py` 校验输入，`repository.py`/`file_repository.py` 负责 SQL 与持久化，`service.py` 编排业务事务，`api.py` 负责参数和动作鉴权。`analysis.py` 在独立子进程计算 PDF/CAD；`ai.py`/`ocr.py`/`drafts.py` 保留云解析及工艺依据；`rules.py`/`pricing.py`/`material_matching.py` 保留规则和核价算法。产物、导出、日志分别由 `artifacts.py`/`exports.py`/`observability.py` 处理。

权限分为 `mes:quote:list`、`mes:quote:manage`、`mes:quote:analyze`、`mes:quote:approve`、`mes:quote:rules`。租户启停、动作权限及组织/本人/关联数据范围由服务端检查，下载沿父零件权限；未配置关联提供器时拒绝放行。规则按零件所属组织选用，不使用其他组织的默认价格。

上传复用 L1 文件场景、绑定与读取服务，校验文件头和 SHA256。预览/下载使用管理端现有会话刷新，令牌不放入 URL。原件由 L1 管理；解析副本及历史产物默认位于 `plugins/core/backend/storage/mes-cnc/<当前租户>/<零件>/<任务>/`，重解析不覆盖旧任务目录。

三维组件按需通过鉴权接口读取当前任务的网格，不依赖页面预取的 Blob 地址；重新解析后按任务标识更新预览。网格读取失败时显示明确提示，并可“重新加载预览”，无需为重新读取已有网格再次调用解析服务。

二维组件直接读取解析时生成的当前页预览图，保留页码切换、缩放与相对坐标标注；不再在浏览器重复下载原 PDF、启动 PDF.js 和重新渲染。解析时记录每页标题栏图号。打开零件时先按整串图号精确匹配，忽略大小写和首尾空格；没有整串命中时，再按名称末尾完整三位编号匹配。命中多页时进入第一页命中页，都未命中时仍从第 1 页开始。原 PDF 仍可单独下载。识别依据中的局部图、OCR 图片和文字稿在打开该页签时按当前页加载，不阻塞图纸及核价表单。预览图由服务器上的 PDF 渲染器生成；PDF 未嵌入字体时依赖系统中文字体。Linux 或容器缺少中文字体时，中文可能空白或乱码，需安装如 `fonts-noto-cjk` 一类字体后重新解析。生产工单图纸预览使用同一渲染方式。

## 当前 询价模型

业务表属于当前租户 schema，不含 `tenant_id`、不写死 schema；使用公共 UUIDv7/组织/审计字段工厂、中文注释、显式外键及删除行为。实际字段以 ORM 为准。

| 表 | 一行代表什么 | 关系和口径 |
| --- | --- | --- |
| `mes_cnc_part` | 一个询价零件及当前制造要求 | 组织、审计、`version_no`、成对软删除；材料、尺寸和金额输入为独立列 |
| `mes_cnc_operation` | 零件的一道当前工序 | `part_id`、可空 `source_job_id`；工时和费率为数值列 |
| `mes_cnc_drawing_file` | 一份绑定的图纸/模型 | `part_id`、`attachment_id → file_attachment`；同零件同类型唯一 |
| `mes_cnc_analysis_job` | 一次明确请求的解析任务 | 父零件、申请人认证身份和租户动作人；同零件仅一个活动任务 |
| `mes_cnc_quote` | 一次核价的历史快照 | 父零件及依据版本；单价/总价 `numeric(18,2)`；审核人引用 `sys_user`，名称按当时快照保存 |
| `mes_cnc_rule_set` | 一个组织的规则控制参数 | 每组织唯一；版本、材料/工序自动补齐开关；历史毛坯余量字段仅保留兼容 |
| `mes_cnc_rule_entry` | 一条材料/工序/外协定义 | `rule_set_id`；可配置编号 `rule_no` 组内唯一 |

报价流程模板已退役；接口不再接受 `config.templates` 或 `template_no`。规则读写仅处理材料、工序、外协三类，跳过旧模板数据，避免尚存的明细外键阻止普通规则保存。旧表不会由自动差异删除，须在目标租户备份后显式创建、审核并执行本地清理迁移。

毛坯采用固定规则：每个模型净尺寸先加 5 mm，再向上取到 5 mm 的整数倍，即 `ceil((净尺寸 + 5) / 5) × 5`。例如净尺寸 24 × 90 × 41.5 mm 对应毛坯 30 × 95 × 50 mm。解析完成后自动补齐空白尺寸，已有人工尺寸保留；材料/工序的自动补齐开关不影响毛坯。原 `stock_allowance` 字段和接口值保留兼容历史配置，不再参与计算，无新增数据库字段。

“按规则补齐毛坯”通过既有 `apply-rules` 接口的 `is_stock_only=true` 只补毛坯，不顺带补材料价格或工序费率。更改尺寸后需要重新人工确认并核价，历史报价快照不回写。已有解析结果可直接补齐，不需要重跑云端解析。

材料改为 AI 选材：`material_ai.py` 将材料牌号、硬度/状态、固定规则补齐后的毛坯尺寸，以及当前组织已启用材料规则的编号、名称、别名、形态、规格区间、计价单位和采购条件交给已配置模型；不发送密度、单价、来源文件或人工备注。

1. 已手选的有效规则优先，AI 不覆盖手选绑定。自动选材不再按字符串匹配或列表顺序取第一条，而由 AI 解释牌号对应、状态、板/棒/型材及采购条件，返回库内规则编号和中文理由；不能确定时返回 `uncertain`，没有适用条目时返回 `unmatched`。
2. 服务端校验结构、已启用编号及板材厚度范围；价格、密度和计价单位从选中规则读取，模型不能生成这些数值。自动补齐只写空白，保留已有数值；来源记录模型、理由、规则及版本，不写成用户手选绑定。
3. 解析任务在材料/工序自动补齐开启、没有手选绑定且密度或单价为空时自动选材。已有记录可在“材料与计价条件”点击“AI 选材”直接单独执行，无需重跑 OCR 或图纸解析；只补材料和空白毛坯，不改变工艺与费率。
4. 选材依据和结果保存在 `analysis.material_selection`；牌号、硬度、毛坯或规则版本变化后旧选择不可再取价，页面提示重新选材。单独选材在模型调用前后关闭/重开事务并核对输入及规则版本；失败不回写，页面显示可重试或手选的错误。解析任务内选材失败会保留图纸结果、显示原因，不自动重发请求。

5083 选材纠偏：供应商 [HABA 牌号资料](https://www.haba.ch/fileadmin/user_upload/Produktblaetter_engl/Alu_28_EN.pdf) 将 `3.3547 / AlMg4.5Mn / EN AW-AlMg4.5Mn0.7` 对应至 `EN AW-5083`，因此可以考虑库内 AL5083，无须规则别名逐字包含全部写法。未明确板/棒时优先考虑同牌号、无附加采购限制的通用参考规则，不主动选进口专用项；图纸和通用规则均未限定交货状态时，不把该空白作为报价参考的阻断条件。明确的状态、形态和采购要求仍须满足，无法区分且无通用条目时继续返回 uncertain。

规格区间的空边界代表不限制：`size_min=8 / size_max=null` 表示 8 mm 及以上，25 mm 符合该厚度范围；不能将没有上限解释为无法判断。价格和密度仍取当前组织已配置的规则，不采用资料中的物性替换客户配置。

密度和单价使用所选材料规则的配置。需要重新取值时先清空现有密度或单价，已手动绑定材料的记录先清除绑定。

工序为关系明细。规则的匹配词、来源、单位和参数由各自 Pydantic 模型校验，属于结构明确的配置定义。报价 `inputs_snapshot`/`result_snapshot` 是当时完整输入和计算依据，不冒充当前业务明细。`analysis` 保存解析证据文档，其页/区域/外部任务标签不是内部 UUID。规则业务编号的历史引用按参数来源快照解释。

业务字典在 MES `dictionary_specs.py` 注册；文件场景和业务访问使用 L1 现有注册契约。

## 后台解析和 AI 边界

`worker.py` 由 MES 的 `PeriodicJob` 按当前已启用租户轮询，每轮领取一个持久化任务，不增加 RQ 或独立业务数据库。行锁分领任务；超出执行租约的任务标记中断，须用户手动重试，不自动重复提交云请求。执行前及写回前通过认证 Service 重建申请人权限。

本地 PDF/STEP/IGES 解析沿用当前后端的 Python 解释器，以公共配置 `BASE_DIR`（当前为 `plugins/core/backend/`）作为子进程工作目录，不依赖插件目录层数或启动终端位置。迁移目录后若日志出现 `WinError 267`，更新插件代码并重启后端；失败任务由用户手动重新解析，不自动调用云服务重试。

重解析保留已有工序和人工参数；解析期间输入修改时不自动填表，建议留待复核采用。依据变更递增版本，使当前报价需要重新核算；历史快照不改写。审核先锁零件，检查最新快照、版本、无活动解析和人工确认；审核人来自当前登录身份。

只有用户确认的本次图纸/几何、必要工序定义及上述选材字段发送给配置的服务；单独选材须 `mes:quote:list/manage/analyze` 权限和 `cloud_allowed=true`。不附带 ERP 人员资料、其他组织规则、其他业务记录或人工自由备注。Harness 数据访问按已审查的权限与字段白名单配置。

## 依赖、配置与开通

后端使用 ERP 的 `plugins/core/backend/.venv`。底座依赖安装完成后，在仓库根目录安装 MES 依赖：

```powershell
& './plugins/core/backend/.venv/Scripts/python.exe' -m pip install -r plugins/mes/requirements.txt -c plugins/core/backend/requirements.txt
```

清单同时安装报价和排程所用的 Python 库。仅补装报价依赖时可将 `-r` 改为 `plugins/mes/docs/cnc-requirements.txt`。uv 环境的安装方式见 [MES 插件说明](../README.md#安装后端依赖)。

前端在 `plugins/core/web/` 运行 `pnpm install --frozen-lockfile`，安装 PDF.js、Three.js、marked、DOMPurify 及对应类型。宿主 Vite 已统一将插件源码的 npm 导入解析到管理端依赖；更新配置后重启 `pnpm dev`，无需创建根 `node_modules` 联接。见[插件依赖规则](../../core/docs/plugin-source-layout.md)。

模型和 OCR 凭据配置在宿主的 `plugins/core/backend/config/plugin/mes.env`：

```dotenv
MES_CNC_AI_API_KEY=<模型密钥>
MES_CNC_AI_BASE_URL=https://api.deepseek.com
MES_CNC_AI_MODEL=deepseek-flash
MES_CNC_PADDLEOCR_ACCESS_TOKEN=<文档解析凭据>
```

未填写专用模型密钥时使用现有 `LLM_GATEWAY_DEEPSEEK_API_KEY`。页面在主按钮下直接列出缺少的模型密钥或 PDF 文档解析凭据，并提供管理员配置说明及“重新检查”；修改配置后需重启后端。没有云凭据仍可人工编辑、核价、导出。

管理端只保留“解析并生成初稿”入口，提交后提示任务已进入后台。本地 PDF/CAD 解析仍是处理链路的内部步骤，接口保留 `mode=local`，但不再提供容易与工艺生成混淆的“仅本地解析”按钮。

核对目标库与租户后执行：

```powershell
python scripts/erp.py db revision --plugin mes --schema t_actual
# 审核新表、外键、索引和中文注释，再执行：
python scripts/erp.py db upgrade --plugin mes --schema t_actual
```

将 `t_actual` 换成实际租户。保留既有基线，不重建库、不 stamp。重启后端及管理端，在“应用管理”启用或升级 MES，然后分配菜单与动作权限。组织首次使用时初始化默认规则，后续不覆盖保存过的价格和开关，无需加载演示数据。

模型/接口目录更新使用 [Harness 同步流程](../../core/docs/harness-sync.md)，索引涉及模型调用，需确认目标后独立执行；自由文本、图纸正文和审核姓名不自动加入白名单。

部署验收可使用自制的 PDF 与 STEP 测试件，核对解析、材料匹配、人工修订、权限与导出的完整流程。
