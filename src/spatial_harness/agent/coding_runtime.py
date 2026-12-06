"""Adapters to existing coding runtimes; no model/tool execution loop here."""
from spatial_harness.agent.visual_edit_workflow import GUIDANCE as VISUAL_EDIT_WORKFLOW
from spatial_harness.paths import CODEX_NODE_ROOT, PACKAGE_ROOT, PROJECT_ROOT, WEB_ROOT, stage_skill
import asyncio
import json
import hashlib
import os
from pathlib import Path
import signal
import sys

from spatial_harness.models.providers import credential, resolve_model
from spatial_harness.models.runtime_cost import estimate
from spatial_harness.models.runtime_usage import normalize, aggregate

ROOT = PROJECT_ROOT


def executable(engine):
    if engine == 'opencode':
        return os.getenv('OPENCODE_BIN', str(ROOT / 'runtime/opencode-bin/opencode'))
    return os.getenv('NODE_BIN', str(next(iter(sorted((ROOT/'runtime').glob('node-*/bin/node'))), Path('node'))))


def instructions(ws):
    from spatial_harness.scene.white_model import GUIDANCE as WHITE
    from spatial_harness.scene.modeling_workflow import GUIDANCE as MODELING
    from spatial_harness.agent.execution_policy import GUIDANCE as EXECUTION
    from spatial_harness.agent.completion_policy import GUIDANCE as COMPLETION
    return ('You are a Blender coding agent. Use the spatial MCP tools for all workspace reads, '
            'script writes, execution and image inspection. Start with work/edit-context.json when present. '
            'Use inspect_edit_context after edits for fresh local state. Read evidence/brief.json only for missing project facts; '
            'read evidence/feedback.json only when you need full marks or camera data. '
            'Use expand_edit_scope with a concrete dependency reason BEFORE changing related existing objects. '
            'Prioritize user_reference_regions: target and note express user intent, not verified object correspondence. '
            'Video timestamps identify observations; do not merge moving poses. Inspect each needed crop via view_scene_image. '
            'Use select_edit_references to retrieve at most three relevant paths and optional crop boxes. '
            'Call view_scene_image to actually inspect selected references and new renders. '
            'Use reliable point clouds as local spatial evidence, not the output mesh or a complete inventory. '
            'Generate continuous editable white geometry in the calibrated coordinate system. '
            'Missing scan points are not holes in the building. Select only relevant images each step. '
            'Read the existing point-cloud measurements once and reuse them; do not remeasure unchanged evidence. '
            'Inspect no more than three relevant full-resolution source photos before each edit. '
            'Do not repeatedly view an unchanged render or rerun an unchanged script. '
            'If a geometry check identifies a mismatch, change only the affected components and check again. '
            'Do not read credentials or execute a shell. Do not claim 1:1 fidelity from successful code. '
            'Read logs/geometry-before.json if available. Keep inferred geometry explicit. '
            'Call load_evidence_skill to distinguish an empty first-run method from a model-authored project skill. '
            'If no learned method exists, independently inspect available inputs, decide which evidence matters for the requested scene, and author the reusable method yourself with revise_evidence_skill. '
            'Do not describe the bootstrap task contract as a learned skill. Existing methods are revisable hypotheses, not authority over source data or user intent. '
            'Choose evidence tools as needed; prepare_scene_evidence provides measurements but does not choose your strategy. '
            'After viewing a source image, use measure_scene_region with its exact frame index and a normalized polygon to measure visible planes, extents, coverage and normals. Optional SAM masks can intersect/exclude objects at that frame. Inspect the returned selection and coverage images; sparse or mixed evidence is not complete geometry. Do not reuse another scene’s region coordinates or object numbers. '
            'Save the model-selected evidence packet before modeling, and review actual results with revise_evidence_skill after meaningful checks, including failures or an explicit unchanged review. '
            'Keep the shared coordinate frame and scale; build each object from its representative frame and references. '
            'Do not treat residual clouds as certified static or track IDs as motion recovery. '
            'You own the complete scene program: environment, object geometry, scene assembly and appropriate animation are coding tasks in this same run, not an external manual handoff. '
            'For visual feedback use prepare_feedback_pair at actual reconstruction frame indices, inspect BOTH images with view_scene_image, then organize_combined_feedback. Keep observation, interpretation, proposed edit and counterevidence separate. This is your self-review, not an independent visual judge. Low-confidence, camera mismatch, conflicting or single-frame issues need more evidence before edits. Visual severity/confidence ranks proposals; reliable point diagnostics only break visual-priority ties, never blend into an accuracy score. Never discard a playable candidate just for uncertain visual or point errors. '
            'For video motion, separate spatial reconstruction samples from denser motion observations. Use request_motion_window for uncertain fast intervals and inspect its timestamped sheets. Record persistent identities, articulated/local pose changes, observed hand-prop and foot-support intervals, occlusions and uncertainty in the model-authored evidence packet. Do not substitute a whole-body rigid trajectory for visible articulation. Generate a playable candidate early; then use check_motion_contacts with evidence-cited anchors and render matching timestamps. Repair named failures; do not loosen tolerances just to pass. Keep reconstructed cameras and the source time basis. Contact diagnostics do not certify fidelity. '
            'For requested motion, choose rigid transforms, shape keys, deformation or optional skeletons based on the object and evidence. Human joints and skeletons are not mandatory; support animals and non-character objects. '
            'Keep static environment fixed unless source evidence supports motion. '
            'For articulated motion use one persistent hierarchy and fixed per-identity dimensions; child attachment points must follow the parent, not independent framewise mesh transforms. Do not animate bone lengths or hand/head size from noisy depth. '
            'Blender scripts can import stable_animation_blender.create_rig(name, points, bones, frames, reference_index=0, break_before=()). points are frames x joints x 3 in Blender world coordinates; bones are parent-first (name,start_joint,end_joint,parent_name_or_None); frames use source timing. It returns (rig, residual_report), transports roll, fixes lengths and keeps quaternion signs continuous. Skin your coded asset to it; declare the new rig name. It supports arbitrary joint graphs, not only humans. Check endpoint residuals against source images; fixed lengths do not prove correct pose. '
            'Call inspect_animation_stability on authored meshes/rigs before completion, including video-only candidates. It samples frame and half-frame transforms and reports named objects and exact suspect timestamps. For each flagged interval compare original frames/masks and candidate renders; distinguish true fast action or a cut from a flip, stretch or attachment error. Request denser motion evidence locally where needed. Preserve measured timing, silhouette and motion amplitude; never freeze motion, globally cap angular speed or silently smooth across cuts to make checks pass. A scale/rotation warning is diagnostic, not a prerequisite to showing a playable candidate. '

            'For an early unaccepted dynamic candidate use begin_scene_animation(candidate_only=True) even if static checks remain unresolved; retain those diagnostics. Strict begin_scene_animation is for the verified path, not a prerequisite to making an animation candidate. Use write_script plus execute_animation_script for your own Blender transforms, deformation, constraints or optional rigs and keyframes; declare all changed mesh and rig names. '
            'The script must use the returned source timeline: frame = 1 + (source_seconds - first_manifest_time) * fps, with one shared FPS and origin. '
            'Built-in animate_scene_object is an optional strict evidence-based helper, not a separate agent or a requirement to use generic geometry. '
            'Explicitly separate observed motion from inferred interpolation and report missing evidence; never replace missing motion with an undisclosed stock cycle. '
            'Call validate_scene_motion for each animated track, inspect temporal previews and revise the evidence skill from the results. Failed checks require repair or an explicit incomplete result. '
            'For video tasks reuse selected reference frames first. If a required angle is missing, call list_input_videos '
            'then request_video_frames with 1–3 specific timestamps and a reason, and inspect the returned paths. '
            'Frame extraction is local; viewing images consumes model tokens. Do not enumerate the whole video. '
            + WHITE + MODELING + EXECUTION + COMPLETION + VISUAL_EDIT_WORKFLOW)


def prepare(ws, provider, engine):
    """Keep provider secrets in the child environment, never in generated config."""
    _, model = resolve_model(provider)
    key = credential(provider)
    runtime = ws.path('logs/runtime'); runtime.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items()
           if not any(s in k.upper() for s in ('API_KEY', 'TOKEN', 'SECRET', 'PASSWORD'))
           and not k.startswith(('OPENCODE_', 'CODEX_'))}
    env.update(SPATIAL_RUNTIME_KEY=key, SPATIAL_ACTIVE_PROVIDER=provider, SPATIAL_ACTIVE_MODEL=model, PYTHONPATH=str(PACKAGE_ROOT.parent))
    # Separate runtime state/config per branch; never change the user's HOME.
    for name in ('CONFIG','DATA','CACHE','STATE'):
        env['XDG_'+name+'_HOME'] = str(runtime/name.lower())
    command = [sys.executable, '-m', 'spatial_harness.cc_mcp', '--workspace', str(ws.root)]
    stage_skill(ws)
    rules = instructions(ws)
    if engine == 'opencode':
        specs = {
            'anthropic': ('@ai-sdk/anthropic', 'https://api.anthropic.com/v1'),
            'openai': ('@ai-sdk/openai', 'https://api.openai.com/v1'),
            'deepseek': ('@ai-sdk/openai-compatible', 'https://api.deepseek.com/v1'),
            'openrouter': ('@ai-sdk/openai-compatible', 'https://openrouter.ai/api/v1'),
            'groq': ('@ai-sdk/openai-compatible', 'https://api.groq.com/openai/v1'),
            'gemini': ('@ai-sdk/google', 'https://generativelanguage.googleapis.com/v1beta'),
        }
        npm, url = specs[provider]
        config = {'$schema':'https://opencode.ai/config.json', 'share':'disabled',
                  'autoupdate':False, 'enabled_providers':['spatial'],
                  'model':'spatial/'+model, 'small_model':'spatial/'+model,
                  'provider':{'spatial':{'npm':npm,'name':provider,
                    'options':{'baseURL':url,'apiKey':'{env:SPATIAL_RUNTIME_KEY}'},
                    'models':{model:{'name':model,'tool_call':True,
                      'limit':{'context':int(os.getenv('SPATIAL_CONTEXT_BUDGET','128000')),
                               'output':int(os.getenv('SPATIAL_OUTPUT_BUDGET','8192'))},
                      'modalities':{'input':['text','image'] if provider in {'openai','gemini','anthropic'} else ['text'], 'output':['text']}}}}},
                  'permission':{'*':'deny','spatial_*':'allow'},
                  'agent':{'spatial':{'mode':'primary','description':'Editable structural white models',
                    'prompt':rules,'steps':int(os.getenv('SPATIAL_MODEL_CALLS','40'))}},
                  'mcp':{'spatial':{'type':'local','command':command,'enabled':True,'timeout':240000}}}
        if provider == 'openai':
            from .edit_context import read
            project = (read(ws, 'evidence/feedback.json', {}) or {}).get('project_id') or str(ws.root)
            cache_key = 'spatial-' + hashlib.sha256(str(project).encode()).hexdigest()[:32]
            config['provider']['spatial']['models'][model]['options'] = {'promptCacheKey': cache_key}
        # Cache routing is project scoped, not a saved conversation or a hit guarantee.
        # Keep rules/config deterministic. OpenCode handles provider cache controls;
        # never share session or private project state across workspaces.
        env.update(OPENCODE_CONFIG_CONTENT=json.dumps(config, sort_keys=True), OPENCODE_DISABLE_PROJECT_CONFIG='true',
                   OPENCODE_DISABLE_AUTOUPDATE='true')
        args = [executable(engine),'run','--format','json','--agent','spatial','--model','spatial/'+model]
    elif engine == 'codex':
        if provider != 'openai':
            raise ValueError('This comparison currently tests Codex with OpenAI only; no automatic provider fallback')
        env['CODEX_HOME'] = str(runtime/'codex')
        Path(env['CODEX_HOME']).mkdir(exist_ok=True)
        config = {'model':model, 'model_provider':'spatial',
                  'model_providers':{'spatial':{'name':'OpenAI API','base_url':'https://api.openai.com/v1',
                    'env_key':'SPATIAL_RUNTIME_KEY','wire_api':'responses'}},
                  'features':{'shell_tool':False,'apps':False,'multi_agent':False,'memories':False},
                  'mcp_servers':{'spatial':{'command':command[0],'args':command[1:],
                    'default_tools_approval_mode':'approve','required':True,
                    'env':{'PYTHONPATH':str(PACKAGE_ROOT.parent),'BLENDER_BIN':os.getenv('BLENDER_BIN','blender')},
                    'tool_timeout_sec':240}}, 'developer_instructions':rules}
        env['SPATIAL_CODEX_CONFIG'] = json.dumps(config)
        args = [executable(engine),str(CODEX_NODE_ROOT/'codex-compare.mjs'),str(ws.root)]
    else:
        raise ValueError('Unsupported coding runtime')
    # Reproducible, secret-free settings for the comparison report.
    ws.path('logs/runtime-config.json').write_text(json.dumps(config,ensure_ascii=False,indent=2))
    return args, env, model


async def run(ws, provider, task, timeout, on_event=None, engine='opencode'):
    from spatial_harness.blender.blender_session import stop
    args, env, model = prepare(ws, provider, engine)
    before = ws.path('work/last-execution.json')
    previous = before.read_bytes() if before.exists() else None
    result = {'ok':False,'engine':engine,'model':model,'needs_manual_review':True,
              'usage':aggregate([]),
              'cost_usd':None, 'call_count':0, 'tool_calls':0}
    proc = None
    seen = set()
    usage_rows = []
    async def consume():
        async for line in proc.stdout:
            try: event = json.loads(line)
            except (ValueError, UnicodeDecodeError): continue
            kind, part = event.get('type'), event.get('part',{})
            if event.get('sessionID'): result['session_id'] = event['sessionID']
            if kind == 'error':
                # Provider error bodies can contain request data; expose only the error class.
                result['error'] = 'Runtime error: '+str(event.get('error',{}).get('name','unknown'))[:100]
            elif kind == 'step_finish':
                identity = part.get('id')
                if identity and identity in seen: continue
                if identity: seen.add(identity)
                tokens = part.get('tokens',{})
                result['call_count'] += 1
                usage_rows.append(normalize(tokens))
                result['usage'] = aggregate(usage_rows)
                price = estimate(model, result['usage']) if provider == 'openai' else {'estimated_cost_usd':None,'estimated_cost_upper_usd':None}
                live = ws.path('logs/runtime-usage-live.json')
                tmp = live.with_suffix('.tmp')
                tmp.write_text(json.dumps({**result['usage'],
                    'call_count':result['call_count'],'usage_complete':False,**price}))
                tmp.replace(live)
            elif kind == 'tool_use':
                result['tool_calls'] += 1
            elif kind == 'text': result['output'] = part.get('text','')[-12000:]
            elif kind == 'codex_result': result.update(event['result'])
            if kind in ('step_start','step_finish','tool_use') and on_event:
                on_event({'stage':kind,'message':(f'{engine} · 模型轮次 {result["call_count"]} · ' if engine == 'opencode' else 'Codex SDK · ') + f'工具返回 {result["tool_calls"]}'})
            # Do not store raw prompts, tool arguments, image bodies or reasoning.
            with ws.path('logs/runtime-events.jsonl').open('a') as f:
                f.write(json.dumps({'type':kind,'calls':result['call_count'],'tools':result['tool_calls']})+'\n')
    try:
        proc = await asyncio.create_subprocess_exec(*args,cwd=ws.root,env=env,start_new_session=True,
                    stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,limit=32*1024*1024)
        proc.stdin.write(task.encode()); await proc.stdin.drain(); proc.stdin.close()
        async def complete():
            await consume(); await proc.wait()
        await asyncio.wait_for(complete(),timeout)
        changed = before.exists() and before.read_bytes() != previous
        execution = json.loads(before.read_text()) if changed else {}
        result['ok'] = proc.returncode == 0 and not result.get('error') and changed and execution.get('ok') is True
        if not result['ok'] and not result.get('error'):
            result['error'] = 'Agent 未产生新的成功 Blender 执行，或运行时异常退出'
    except TimeoutError:
        result['error'] = 'Coding runtime timeout'
    except FileNotFoundError:
        result['error'] = 'Coding runtime is not installed'
    finally:
        if proc and proc.returncode is None:
            try: os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError: pass
            await proc.wait()
        stop(ws)
        price = estimate(model, result['usage']) if provider == 'openai' else {'estimated_cost_usd':None,'estimated_cost_upper_usd':None,'billing_status':'provider_price_unknown'}
        # A second model's calls must never silently disappear from the total cost.
        evidence_usage = ws.path('logs/evidence-agent-usage.json')
        evidence_calls = json.loads(evidence_usage.read_text()).get('attempts',[]) if evidence_usage.exists() else []
        diagnosis_usage = ws.path('logs/diagnosis-usage.json')
        diagnosis_calls = json.loads(diagnosis_usage.read_text()).get('calls',[]) if diagnosis_usage.exists() else []
        if evidence_calls or diagnosis_calls:
            result['coding_model_cost_usd'] = price['estimated_cost_usd']
            result['evidence_calls'] = evidence_calls
            price = {**price, 'estimated_cost_usd':None,'estimated_cost_upper_usd':None,
                     'billing_status':'evidence_model_cost_unknown', 'coding_model_cost_usd':result['coding_model_cost_usd']}
        result['cost_usd'] = price['estimated_cost_usd']
        ws.path('logs/runtime-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
        ws.path('logs/usage.json').write_text(json.dumps({**result['usage'],
            'call_count':result['call_count'],'tool_calls':result['tool_calls'],
            'usage_complete':bool(result['ok'] and not evidence_calls and not diagnosis_calls and
                result['usage'].get('input_tokens') is not None and result['usage'].get('output_tokens') is not None),
            **price, 'calls':usage_rows, 'evidence_calls':evidence_calls,
            'diagnosis_calls':diagnosis_calls,
            'token_scope':'coding_model_only' if evidence_calls or diagnosis_calls else 'all_model_calls'},ensure_ascii=False))
    return result
