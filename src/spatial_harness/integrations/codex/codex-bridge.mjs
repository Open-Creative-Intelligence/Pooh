import { Codex } from '@openai/codex-sdk';
import { readFileSync, writeFileSync } from 'node:fs';
const [workspace, output] = process.argv.slice(2);
const prompt = readFileSync(0, 'utf8');
const codex = new Codex();
const thread = codex.startThread({
  workingDirectory: workspace,
  skipGitRepoCheck: true,
  sandboxMode: 'workspace-write',
  approvalPolicy: 'never',
});
const result = await thread.run(prompt);
writeFileSync(output, JSON.stringify({
  ok: true, output: result.finalResponse, session_id: thread.id,
  usage: result.usage, cost_usd: null,
}));
