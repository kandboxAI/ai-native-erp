# 课程协作试点

企业版 DSH 的侧栏提供「共享协作」。清单沿用当前 ERP 账号在「知识库 → 共享知识库」可见的知识库。选择条目后，DSH 在用户目录下的 `DSH/Collaboration/<知识库 ID>/<知识库名称>` 创建或复用本地目录，并注册到工作区选择器、直接打开。重名知识库的目录彼此独立，文件名包含系统保留字符时会替换非法字符。

## 共享会话服务

打开 DSH「共享协作 → 多人会话 → 课程试点记录」，选择课程空间和会话即可查看教师、AI 和人工支持的记录。最新一页自动补齐新消息，旧记录可以向前翻页。课程空间成员关系由 ERP 会话服务管理。新建共享知识库会话见[共享知识库协作](../../knowledge/docs/collaboration.md)。

### 开通共享会话后端

备份并核对目标租户。按现有租户迁移流程生成并审核 EDU 差异，新增的五张表是 `edu_res_chat_space`、`edu_res_chat_member`、`edu_res_chat_session`、`edu_res_chat_event_log`、`edu_res_chat_turn`。

```powershell
python scripts/erp.py db revision --plugin edu --schema t_actual
python scripts/erp.py db upgrade --plugin edu --schema t_actual
```

更新管理端和后端，在应用管理同步教育插件目录。验证目标租户已开通 AI 控制中心、文件中心正常上传和下载、组织模型网关已配置可用模型。

- 管理员分配 `education:course-chat:manage` 并配置实际管理范围。按课程使用 `PUT /api/education/course-chat/courses/{course_id}` 配置同组织教师和专用执行账号。
- 教师分配 `education:course-chat:view` 并加入对应空间。新成员可以读该空间的已有共享历史。移除成员后，服务端收回会话和文件访问，已经下载的副本仍留在设备上。
- 试点空间还没有会话时，已授权教师可使用 `POST /api/education/course-chat/spaces/{space_id}/sessions` 创建。DSH「多人会话」页签提供列表和历史查看。
- 专用账号分配 `education:course-chat:run` 并配置组织范围。在受管设备上以独立系统账号运行执行脚本。教师和执行账号应分开。
- 控制中心操作员沿用反馈处理权限和组织范围。认领后，可勾选「同时公开到原课程讨论」再提交回复或结论。操作员只读其获准处理的反馈摘要。

## 启动执行端

在受管设备的 Python 环境安装 `httpx`、`python-docx` 与相互匹配的 DSH Python SDK 和运行时。已装同版本 `dsh` 可执行文件时，可用 `--dsh-bin` 指定。

```powershell
python plugins/edu/scripts/course_chat_runner.py --erp-url https://erp.example.com --account runner-login --work-dir D:\dsh-course-scratch
```

根据终端提示输入专用账号密码和 ERP 验证码。多租户账号可加 `--tenant-id`，模型名不同可用 `--model`。凭证只在内存中轮换。任务执行通过专用 `sdk-minimal` 组合，模型调用 ERP 网关。模型只收到当前讨论串有限的已授权正文。Word 由执行端将回答正文渲染到模板，提问人预览并确认后，空间教师才能下载。教师可以停止自己发起的轮次。

执行端失联 45 秒后租约失效，ERP 结束该轮。重新发起请求会产生新的轮次，旧租约无法提交。试点通过短连接 SSE 按会话序号补拉消息和状态。

## 验收共享会话服务

1. 用三个成员和一个未入组账号验证可见性。两个成员同时勾选「@AI」发送，在不同终端等到同一条回答，并确认同一会话两次执行按队列顺序进入。
2. 中途关闭执行端，确认轮次超时和后续排队状态。恢复后验证旧租约提交被拒绝。教师主动停止一轮，并验证聊天界面同步。
3. 请求生成 Word，确认只有提问人可先下载候选件。发布后用另一成员登录下载，未入组账号应无法签发下载地址。
4. 从 AI 回答发起反馈，操作员认领并选择公开处理结论。三位成员在原讨论串看到署名回复。

课程资料可先通过现有共享知识库维护。试点上下文来自教师在讨论中明确提供的材料，自动检索课程知识库和交付件索引仍待接入。试点发布完整回答和轮次状态，多设备选举、逐字流式输出及内部支持讨论串属于后续范围。
