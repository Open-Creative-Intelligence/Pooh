# Account-backed agents

Pooh can run scene modeling, animation edits, candidate refinement/correction and
director turns through **Codex**, **MiniMax Code**, or **DeepSeek Harness**.
MiniMax and DeepSeek use their official ACP stdio services. They do not launch
Codex and do not require a ChatGPT account or a manually entered API key.

## Connect

Install the official client on the **machine running the Pooh server**, following
its current Node.js and platform requirements:

- [MiniMax Code installation and login](https://github.com/MiniMax-AI/minimax-code):
  after installation, open **Accounts and connections** in Pooh, select MiniMax
  Code and your account region, then click **Sign in to MiniMax**. Open the official
  authorization page shown there and approve the displayed code. Pooh waits for
  the official client and checks the connection automatically. The fallback
  terminal commands are `mcode login` and `mcode login --region global`.
  Pooh starts `mcode acp` for scene work.
- [DeepSeek Harness installation and login](https://github.com/deepseek-ai/deepseek-harness):
  run `dsh web` and sign in to the DeepSeek account in its interface. Pooh starts
  `dsh --profile acp`. Harness remains a developer preview; use a version exposing
  the [ACP configuration and session-close contract](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/acp/acp/README.md).
- Codex keeps its existing [Pooh-managed sign-in](codex-local-connection.md).

If the executable is outside PATH, set `MINIMAX_CODE_BIN` or
`DEEPSEEK_HARNESS_BIN` to its executable path before starting Pooh. These values
are paths, not shell commands. Pooh uses the official runtime's account profile
and does not copy, read, export or modify its credentials. Sign out in the
official client. Restart the Pooh connection after changing the official login.

MiniMax browser sign-in requires a client with `login --no-browser` (verified with
the published `@minimax-ai/code` 0.8.5). Pooh invokes that official command and
shows only its official authorization URL and user code. It does not implement
token exchange or read the client's credential files. Login and ACP use the same
environment and official data directory; set `MINIMAX_DATA_DIR` before starting
Pooh to use a separate profile directory. The POSIX installer location
`~/.minimax-code/bin/mcode` is also detected when it is absent from PATH.
There is no additional local callback port to forward on remote installations.
Pending sign-in can be cancelled, expires after at most ten minutes, and prevents
scene execution until it completes. Closing the dialog hides the code; reopening
it resumes checking the pending sign-in. Changing accounts is blocked during a
running Agent task. Server restarts cancel pending sign-in.

In Pooh, open **Accounts and connections** and select the MiniMax or DeepSeek
service card. Complete sign-in or click **Check connection**, select an available
account model, then click **Use MiniMax** or **Use DeepSeek**. Switching cards only
changes the settings being shown; the execution service changes when you click
the use button. Installation instructions and re-login are under **Connection
settings**. For MiniMax the connection check also runs after browser sign-in.
Checking creates and closes a session without sending
a generation prompt; it does not verify remaining paid allowance or model quality.
The account must have access and sufficient allowance when a task runs.

The existing **DeepSeek API** option is separate from **DeepSeek Harness**.
Pooh filters the Harness catalog to the `deepseek-account` route and selects it
explicitly, even if the shipped ACP profile defaults to `deepseek-official`.
It never falls back to an API-key route or Codex if account access fails.
Model IDs come from the runtime catalog, including grouped and opaque ACP values;
Pooh does not assume a particular model release is available.

## Scope and validation

| Workflow | Codex | MiniMax Code / DeepSeek Harness |
| --- | --- | --- |
| Scene modeling and animation via spatial MCP | Existing adapter | ACP adapter |
| Continue refining/correcting a candidate | Existing adapter | Same candidate and review boundaries |
| Director staging | App Server | ACP, using the selected account/model |
| Image inputs | Selected model capabilities | Only when the runtime advertises support; unsupported input fails before the prompt |
| Native image generation, image review, video breakdown and video-prompt helpers | Existing dedicated connection | Still use their existing dedicated connection; not switched by the scene-agent picker |
| Usage | Reported Codex counters | Unknown unless reported as billing counters; ACP context occupancy is not token billing |

The adapter attaches the workspace-scoped spatial MCP server with secondary
API-based evidence agents disabled. Results still need a successful new Blender
execution and the normal candidate checks before review. Account selection is
captured per request and retained on continuation; accepting a candidate remains
an explicit workbench action.

ACP runtimes retain their own host tools, plugins and permission policies. Pooh
does not provide an OS sandbox for them. It tells them to use spatial tools,
denies client filesystem/terminal callbacks, and approves only one-shot permission
requests identified as tools from the attached spatial MCP server. For MiniMax,
it explicitly selects `default` permission mode rather than inheriting
`bypassPermissions`. Configure the official client's host policy for your
deployment. This differs from Codex's App Server sandbox configuration.

Offline tests exercise a real subprocess speaking synthetic ACP: account-model
selection, progress, tool permissions, failure/disconnection, cancellation, budget
handoff, usage handling, scene HTTP routing and the provider picker. They do not
certify live account access, model quality, or official-client compatibility.
MiniMax Code 0.8.5 has also been checked for mainland China and Global device
authorization, cancellation, a user-completed account login, the live ACP model
catalog, and the connected browser model picker. Paid scene generation and live
DeepSeek account access have not been verified.
Validate the chosen official release and account with a disposable Pooh project
before deployment; preserve unknown or failed checks.

## Implementation

`agent/acp_connection.py` translates ACP into Pooh's existing internal scene and
director runtime events. App Server method names in this internal adapter never
go to MiniMax or DeepSeek. Only ACP v1 JSON-RPC goes over stdio. The model/tool
loop stays in the official runtime. `app/agent_accounts.py` exposes guarded,
non-cacheable connection checks and MiniMax login/cancel actions without account
tokens or provider error bodies. `agent/minimax_login.py` manages the official
login subprocess; authorization links and user codes stay in memory only and are
cleared when the attempt completes, fails or is cancelled. Raw CLI output is
neither returned to the browser nor logged.

Scene requests use `engine: "acp"`, `backend: "minimax"` or
`"deepseek-harness"`, and optional `agent_model` / `agent_effort` fields.
Director requests use `agent` with the same backend ID and optional `model` /
`effort` fields. Existing Codex and API request formats remain compatible.
