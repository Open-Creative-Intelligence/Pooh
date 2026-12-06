import asyncio,json,os
from pathlib import Path
import uvicorn
from spatial_harness.app.workbench import create_app
from spatial_harness.agent import director_runtime
from spatial_harness.reconstruction import video_breakdown
from starlette.responses import JSONResponse
from starlette.routing import Route

video_breakdown.BATCH_SIZE=8
calls={}
class Bridge:
    execution_lock=asyncio.Lock()
    async def close(self): pass
    async def status(self): return {'connected':False,'busy':False}
async def fake(bridge,folder,request,event,**values):
    payload=json.loads(values['text'])
    batch=payload['shots']
    project=folder.parents[2].name
    project_calls=calls.setdefault(project,[])
    project_calls.append(batch[0]['id'])
    async with bridge.execution_lock:
        await asyncio.sleep(8 if batch[0]['id']==1 else 2)
        if batch[0]['id']==9 and project_calls.count(9)==1:
            raise ValueError('Synthetic transport failure')
        return {'model':values['model'],'reply':json.dumps({'shots':[dict(id=s['id'],group=s['group'],jump=s['jump']=='possible',
            description='本地测试替身 · 镜头 '+str(s['id']),name={'l1':'院子','l2':'厨房','l3':'车站'}[s['group']],
            time='daytime',size='wide',movement='unknown',people=[],actions=[]) for s in batch]},ensure_ascii=False)}
director_runtime.run=fake
app=create_app(Path(os.environ['POOH_LOCAL_SPLIT_STORAGE']),codex_connection=Bridge(),allow_execution=True)
async def simulated(request):
    return JSONResponse({'calls':calls.get(request.query_params.get('project'),[]),'simulated':True})
app.routes.insert(0,Route('/test-breakdown-simulated',simulated))
uvicorn.run(app,host='127.0.0.1',port=int(os.environ.get('POOH_LOCAL_SPLIT_PORT','18783')),log_level='warning')
