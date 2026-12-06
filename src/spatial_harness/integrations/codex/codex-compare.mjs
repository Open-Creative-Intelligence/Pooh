// SDK controls the upstream Codex loop; Blender tools are shared with OpenCode.
import { Codex } from '@openai/codex-sdk';
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
const emit = (event) => process.stdout.write(JSON.stringify(event) + '\n');
const config = JSON.parse(process.env.SPATIAL_CODEX_CONFIG);
// The user authorized the job's workspace-scoped Blender tools. Keep shell
// disabled; allow only this configured MCP server without interactive prompts.
config.mcp_servers.spatial.default_tools_approval_mode = 'approve';
config.mcp_servers.spatial.required = true;
writeFileSync(join(process.argv[2], 'logs/runtime-effective-config.json'), JSON.stringify(config, null, 2));
const codex = new Codex({ config, env: process.env });
const thread = codex.startThread({
  workingDirectory: process.argv[2], model: config.model,
  skipGitRepoCheck: true, sandboxMode: 'read-only',
  approvalPolicy: 'never', webSearchMode: 'disabled',
});
const result = { output: '', call_count: 0, tool_calls: 0, cost_usd: null };
try {
  const stream = await thread.runStreamed(readFileSync(0, 'utf8'));
  for await (const event of stream.events) {
    if (event.type === 'turn.started') emit({ type: 'step_start', part: {} });
    if (event.type === 'item.completed' && event.item.type === 'mcp_tool_call') {
      result.tool_calls++;
      emit({ type: 'tool_use', part: {} });
    }
    if (event.type === 'item.completed' && event.item.type === 'agent_message') result.output = event.item.text;
    if (event.type === 'turn.completed') {
      result.usage = event.usage;
      // SDK exposes turn totals, not the number of underlying model requests.
      result.call_count = null;
    }
    if (event.type === 'error' || event.type === 'turn.failed') result.error = 'Codex execution failed';
  }
  result.session_id = thread.id;
} catch {
  result.error = 'Codex runtime failed before completion';
  process.exitCode = 1;
}
emit({ type: 'codex_result', result });
