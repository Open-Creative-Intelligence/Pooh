# 本地 ChatGPT / Codex 场景编辑（2026-11-13）

网页反馈现可通过用户的 ChatGPT 登录交给 Codex App Server 执行。
本地使用无需注册 pooh 账号；云端注册、同步、团队权限不在本次实现内。
原 API Key / OpenCode 路径保留，选择 Codex 时不转换 OAuth 凭据、不调用其他模型 API。

## 语音输入

在「导演」「改模型」或出图画布的要求输入框旁点击「语音」。说完点「停止听写」，识别结果会填进原输入框，可以先修改文字，再使用原来的发送或准备按钮。听写语言跟随网页的中英文设置。

听写需要支持语音识别的浏览器、麦克风权限和 HTTPS 或 localhost。语音由浏览器识别服务处理，该服务可能在线处理音频。Pooh 的 Codex 请求只接收你随后提交的文字。浏览器不可用时仍可直接打字。

## 使用

1. 启动工作台时启用 `--allow-agent-execution`；安装 Codex CLI 与 Blender。
2. 侧栏“账号与 ChatGPT” → “Continue with ChatGPT”，在官方页面输入设备码授权。
3. 选择“使用 Codex 编辑”，在输入框下方“模型设置”中选择 Codex 模型。执行方式和模型偏好保存在浏览器中，凭据不存浏览器。
4. 打开项目，选中物体、指定视频时间或参考区域，输入修改要求并点击“生成”。
5. 查看工具进度和执行报告；新候选可预览、接受、舍弃。接受前当前场景不变，旧版本可恢复。

模型列表来自已登录账号的 `model/list`，分页读取并隐藏不可见条目；不支持图片的模型不能用于场景编辑。
选择只影响下一次生成；提交时后端重新验证，失效选择明确拒绝，不静默切换。
选择“默认模型”时使用 `POOH_CODEX_MODEL` 或 App Server 默认值；网页显式选择优先。
模型选择通过 `RunRequest.codex_model` 传给 `thread/start.model`，会话模型不匹配时在 turn 前停止。
运行记录同时保存 requested_model 与实际 model；不写入账号全局配置。
实际使用的模型、thread/turn ID 记录在任务中；不把未报告的模型调用次数记作零。
ChatGPT 套餐只展示服务返回的 token 用量，不套用 API 单价或声称有精确美元账单。

## 执行链路

网页反馈 → 原版本校验 → 独立任务副本 → Blender 启动检查 →
当前编辑上下文 → Skill 快照 → `thread/start` / `turn/start` →
空间 MCP 工具 → Blender → 几何/动画/范围检查 → 待确认候选。

`agent/codex_connection.py` 管认证、JSON-RPC、进程生命周期。
`agent/codex_runtime.py` 管会话配置、Skill 输入、通知、用量、取消和运行记录。
Codex 自己运行模型/工具循环；HTTP 路由不另写模型推理循环。
`app/workbench.py` 复用任务分支、候选、范围保护和版本接受/回退。
`cc_mcp.py --codex-local` 禁用另行付费的证据模型调用，证据整理在 Codex 当前会话内完成。

每个修改任务开启新会话，绑定当前场景版本和完整标记；不是无界累积旧聊天。
反馈包含选中节点、截图、参考区域、相机及 `camera.animation` 时间信息。
新候选仍保留几何未知/视觉未验收状态；缺失校准不再阻挡有效动态候选的展示。
范围外修改、输出文件不完整或版本过期仍不能接受。

## Skill 和记录

设置 `POOH_SKILL_DIR`，或将 pooh-world 安装到仓库 `.agents/skills` / 用户 `.codex/skills`。
每次复制 Skill 到任务的 `evidence/pooh-skill`，通过 `skill` 输入项明确加载。
`logs/codex-run-record.json` 保存 Skill 哈希、输入/输出哈希、模型及会话信息。
这份运行记录由适配器生成，无需 Agent 使用 shell 另跑 run_record.py。
执行完成不代表重建保真或跨视频质量通过。

## 登录与执行边界

Codex 独立登录目录默认 `~/.local/share/pooh/codex`，支持 `POOH_CODEX_STATE_DIR`。
`CODEX_BIN` 可指定 CLI。禁止将登录目录指向已有 CODEX_HOME、公共仓库、项目下载或共享目录。
本服务不读取/复制其他 Codex 登录的凭据；官方进程管理自己的凭据文件。
退出只影响 pooh 独立登录，重启不自动注销。未完成的设备码流程可取消/过期。

账号接口全部要求工作台令牌并拒绝跨站 Origin，返回 no-store；设备码仅在面板显示。
登录检查不发起模型任务；只有提交生成才启动 turn。执行中不能退出或重启登录流程。
Codex 内置 shell、网页搜索、其他 agent 和 apps 禁用，原生文件权限为只读。
Blender 修改通过现有工作区工具和脚本规则执行；这是本机单用户信任模型，
不是可以安全承载任意不可信用户 Python 的多租户沙箱。
未知审批/交互请求不会被自动批准；原始工具参数、图像和推理流不进入网页进度日志。
停止/超时会中断 turn、回收进程和 Blender，保留原场景。

本服务只绑定 loopback，供本地开源工作台使用。公共托管/商业认证需另行采用获准的
Sign in with ChatGPT 方案。官方协议：https://learn.chatgpt.com/docs/app-server

## 验证 / Validation

`python scripts/check.py` 覆盖登录和提交、提前到达的协议事件、会话隔离、用量去重、取消、
超时、Skill 快照、候选确认及恢复，以及模型选择。

The offline checks cover sign-in and submission, early protocol events, session
isolation, usage deduplication, cancellation, timeouts, skill snapshots, candidate
review, and model selection. Use a disposable project for a native end-to-end run.
