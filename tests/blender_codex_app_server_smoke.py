"""Real Codex App Server -> MCP -> Blender; no login or model request.

Run with BLENDER_BIN and PYTHONPATH=src. Only a temporary synthetic scene changes.
"""
import asyncio
import json
from pathlib import Path
import tempfile

from spatial_harness.agent.codex_connection import CodexConnection
from spatial_harness.agent.codex_runtime import prepare
from spatial_harness.blender.blender_session import stop
from spatial_harness.core import Workspace


async def main():
    with tempfile.TemporaryDirectory(prefix='pooh-codex-blender-') as directory:
        root=Path(directory);ws=Workspace(root/'candidate')
        ws.path('evidence/brief.json').write_text('{"output_profile":"white_model"}')
        ws.path('evidence/feedback.json').write_text('{}')
        bridge=CodexConnection(directory=root/'empty-auth',timeout=180)
        try:
            await bridge._ensure()
            params,_,_=prepare(ws)
            response=await bridge._rpc('thread/start',params)
            tid=response['thread']['id']
            listing=await bridge._rpc('mcpServerStatus/list',{'threadId':tid})
            server=next(row for row in listing['data'] if row['name']=='spatial')
            assert 'organize_scene_evidence' not in server['tools']
            assert 'review_scene_evidence' not in server['tools']
            async def tool(name,**arguments):
                r=await bridge._rpc('mcpServer/tool/call',{'threadId':tid,'server':'spatial','tool':name,'arguments':arguments})
                assert not r.get('isError'), {k:v for k,v in r.items() if k!='content'}
                content=r.get('structuredContent')
                if content is None:
                    text=next((c['text'] for c in r.get('content',[]) if c.get('type')=='text'), '{}')
                    try: content=json.loads(text)
                    except ValueError: content={'text':text}
                assert not isinstance(content,dict) or content.get('ok') is not False,content
                return r
            await tool('scene_index')
            await tool('write_script',path='work/create.py',code="import bpy\nbpy.ops.mesh.primitive_cube_add(size=1,location=(0,0,.5))\nbpy.context.object.name='Cube'\nbpy.ops.mesh.primitive_cube_add(size=1,location=(0,3,1))\nbpy.context.object.name='Wall'\nbpy.context.object.scale=(4,.2,2)\n")
            await tool('run_blender',script='work/create.py',allowed_objects=['Cube','Wall'])
            baseline=json.loads(ws.path('work/scene-index.json').read_text())
            await tool('write_script',path='work/edit.py',code="import bpy\nbpy.data.objects['Cube'].location.x=1\n")
            await tool('run_blender',script='work/edit.py',allowed_objects=['Cube'])
            after=json.loads(ws.path('work/scene-index.json').read_text())
            wall=lambda data:next(o for o in data['objects'] if o['name']=='Wall')
            cube=lambda data:next(o for o in data['objects'] if o['name']=='Cube')
            assert wall(baseline)==wall(after), 'Unselected Wall changed'
            assert cube(baseline)!=cube(after), 'Selected Cube did not change'
            assert json.loads(ws.path('work/last-execution.json').read_text())['ok']
            for suffix in ('blend','glb','png'):
                assert ws.path('work/scene.'+suffix).stat().st_size>20
            image=await tool('view_scene_image',path='work/scene.png')
            assert any(c.get('type')=='image' for c in image['content'])
            print('PASS: real App Server + MCP + Blender; selected Cube edited, Wall preserved, blend/GLB/PNG exported and render delivered. No model call; fidelity not assessed.',flush=True)
        finally:
            await bridge.close();stop(ws)


if __name__=='__main__': asyncio.run(main())
