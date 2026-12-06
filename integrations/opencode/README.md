# OpenCode and Codex SDK comparison · OpenCode 与 Codex SDK 对照

**English** | [中文](#中文)

The workbench connects to ChatGPT through [the Codex App Server](../../docs/codex-local-connection.md). OpenCode is an optional runtime for API model providers. The separate comparison command uses OpenCode and the Codex SDK with matching inputs.

[The runtime adapter](../../src/spatial_harness/agent/coding_runtime.py) prepares configuration and records events and usage. Both runtimes use Pooh's workspace-scoped MCP tools, Blender runner and geometry checks. The OpenCode version and source are recorded in [upstream.json](upstream.json).

## Runtime setup

- Set `OPENCODE_BIN` to the installed OpenCode executable. Use `NODE_BIN` if Node.js is outside `PATH`.
- In a Git checkout, run `npm ci` in the repository root. The pinned SDK dependency and Node entry points are in [the Codex integration](../../src/spatial_harness/integrations/codex).
- For an installation from a Python package, activate its virtual environment and install the SDK alongside the bundled scripts:

```sh
codex_tools="$(python -c 'from spatial_harness.paths import CODEX_NODE_ROOT; print(CODEX_NODE_ROOT)')"
npm --prefix "$codex_tools" install
```

## Compare with identical inputs

```sh
python -m spatial_harness.compare_agents \
  --source runs/workbench/PROJECT_ID \
  --output runs/comparisons/NEW_TRIAL \
  --prompt-file /absolute/path/task.txt
```

This stages two independent copies and records input hashes. Add `--run --timeout 600` to execute both in sequence. For a like-for-like comparison, set `OPENAI_API_KEY` and `OPENAI_MODEL` in the command's environment. The Codex SDK comparison uses OpenAI. The workbench's sign-in session and saved API settings are separate from this command.

The output includes `comparison.json`, usage records and geometry checks for each copy. Codex SDK reports turn usage. Its underlying model request count stays unknown. Cost is reported when the required prices and usage are available. Treat local runtime logs as private project data. Use this workflow for trusted local workspaces.

## 中文

工作台通过 [Codex App Server](../../docs/codex-local-connection.md) 连接 ChatGPT。OpenCode 是 API 模型服务的可选运行时。独立对照命令让 OpenCode 和 Codex SDK 使用相同输入。

[运行时适配器](../../src/spatial_harness/agent/coding_runtime.py) 负责准备配置并记录事件与用量。两种运行时共用 Pooh 的工作区 MCP 工具、Blender 执行与几何检查。OpenCode 版本和上游来源见 [upstream.json](upstream.json)。

设置 `OPENCODE_BIN` 指向已安装的 OpenCode。Node.js 不在 PATH 时设置 `NODE_BIN`。在 Git 仓库根目录运行 `npm ci` 安装固定版本的 SDK。从 Python 安装包安装时，激活虚拟环境后执行 [上面的 SDK 安装命令](#runtime-setup)。

先运行 [对照命令](#compare-with-identical-inputs)，它会准备两份独立副本并记录输入哈希。设置 `OPENAI_API_KEY` 和 `OPENAI_MODEL`，加 `--run --timeout 600` 才会顺序执行。Codex SDK 对照使用 OpenAI，凭据从该命令的环境读取。

输出含 `comparison.json`、每份副本的用量和几何检查。Codex SDK 提供每轮用量，内部请求次数标记为未知。费用根据可用的用量和价格计算。运行时日志含项目数据，请留在可信的本地工作区。
