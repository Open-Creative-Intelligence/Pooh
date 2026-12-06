"""Read registered project metric evidence and measure exact same-frame points."""
import asyncio
import json
from starlette.responses import JSONResponse
from starlette.routing import Route
from spatial_harness.scene.metric_evidence import measure_registered


def metric_routes(store,guard,body):
    def evidence(request):
        ws=store.ws(request.path_params['pid']);path=ws.path('evidence/metric/index.json')
        return ws,json.loads(path.read_text()) if path.is_file() else {'schema':'pooh-metric-project-v1','frames':[]}
    async def listing(request):
        await guard(request);_,index=evidence(request)
        return JSONResponse(index)
    async def measurement(request):
        await guard(request);data=await body(request,2048);ws,index=evidence(request)
        frame=next((f for f in index['frames'] if f['id']==data.get('frame_id')),None)
        if not frame:raise ValueError('当前项目没有这帧的测量证据')
        result=await asyncio.to_thread(measure_registered,ws,frame,data.get('pixels'))
        result.update(frame_id=frame['id'],image_sha256=frame['image_sha256'],model=index['model'])
        return JSONResponse(result)
    return [Route('/api/projects/{pid}/metric-evidence',listing,methods=['GET']),
            Route('/api/projects/{pid}/metric-evidence/measure',measurement,methods=['POST'])]
