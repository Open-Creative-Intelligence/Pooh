"""Lossless backing reports with bounded, explicitly incomplete model-facing summaries."""
import hashlib,json
from pathlib import Path

def enabled(ws):
    p=ws.path('evidence/token-economy.json')
    return p.is_file() and json.loads(p.read_text()).get('enabled') is True

def text_page(ws,path,offset,max_chars):
    if offset<0 or not 1<=max_chars<=8000:raise ValueError('Invalid text range')
    with ws.path(path).open(encoding='utf-8', newline='') as stream:
        remaining = offset
        while remaining:
            skipped = stream.read(min(remaining, 65536))
            if not skipped:
                raise ValueError('Offset beyond file')
            remaining -= len(skipped)
        text = stream.read(max_chars)
        return {'path':path, 'offset':offset, 'next_offset':offset+len(text), 'eof':not stream.read(1), 'text':text}

def text_chunk(ws,path,offset=0,max_chars=6000):
    if offset<0 or not 1<=max_chars<=8000:raise ValueError('Invalid text range')
    p=ws.path(path);raw=p.read_bytes()
    if len(raw)>2000000:raise ValueError('File too large; use read_task_file with offset and max_chars')
    text=raw.decode('utf-8');end=min(len(text),offset+max_chars)
    if offset>len(text):raise ValueError('Offset beyond file')
    return {'path':path,'sha256':hashlib.sha256(raw).hexdigest(),'offset':offset,'next_offset':end,'eof':end==len(text),'text':text[offset:end]}

def patch_script(ws,path,expected_sha256,old,new):
    p=ws.path(path)
    if not p.is_relative_to(ws.root/'work') or p.suffix!='.py':raise ValueError('Only work Python scripts')
    raw=p.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected_sha256:raise ValueError('Script changed; read current file first')
    text=raw.decode()
    if not old or text.count(old)!=1:raise ValueError('Old text must match exactly once')
    updated=text.replace(old,new,1)
    from spatial_harness.agent.execution_policy import validate_script
    validate_script(updated,path)
    compile(updated,path,'exec')
    tmp=p.with_suffix('.patch.tmp');tmp.write_text(updated);tmp.replace(p)
    return {'path':path,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'changed':updated!=text,'executed':False}

def shorten(value,depth=0):
    if isinstance(value,dict):
        keys=list(value)
        # Retain top-level status and diagnostics before verbose data.
        priority=['ok','status','error','errors','passed','all_pass','verified','geometry_verified','visual_fidelity_verified','unknown','limitations','issues','note','changes']
        keys=sorted(keys,key=lambda k:priority.index(k) if k in priority else len(priority))
        limit=24 if depth==0 else 12
        out={k:shorten(value[k],depth+1) for k in keys[:limit]}
        if len(keys)>limit:out['_omitted_keys']=keys[limit:]
        return out
    if isinstance(value,list):
        limit=6 if depth<3 else 2
        return {'items':[shorten(x,depth+1) for x in value[:limit]],'total_count':len(value),'omitted_count':max(0,len(value)-limit)} if len(value)>limit else [shorten(x,depth+1) for x in value]
    if isinstance(value,str) and len(value)>600:return value[:600]+' … [truncated; read full report]'
    return value

class Responses:
    def __init__(self,ws):self.ws=ws;self.seen=set()
    def process(self,name,value):
        if name in ('write_script','patch_script','read_text_chunk'):return value
        if name == 'read_task_file' and isinstance(value,dict) and 'next_offset' in value:
            return value
        is_text=isinstance(value,str)
        try:data=json.loads(value) if is_text else value
        except (ValueError,TypeError):data=value
        raw=json.dumps(data,ensure_ascii=False,sort_keys=True)
        if len(raw)<=6000:return value
        digest=hashlib.sha256(raw.encode()).hexdigest()
        folder=self.ws.path('work/tool-results');folder.mkdir(exist_ok=True)
        path=f'work/tool-results/{digest}.json';p=self.ws.path(path)
        if not p.exists():p.write_text(raw)
        repeated=(name,digest) in self.seen;self.seen.add((name,digest))
        result={'tool':name,'full_result_path':path,'result_sha256':digest,'unchanged_since_previous_read':repeated,
                'summary_is_incomplete':True,'notice':'No quality pass implied. Read omitted fields with read_text_chunk before decisions that depend on them.'}
        summary=shorten(data)
        result['summary']=summary
        if len(json.dumps(result,ensure_ascii=False))>6500:
            result['summary']={k:v for k,v in summary.items() if k in ('ok','status','error','passed','all_pass','verified','geometry_verified','visual_fidelity_verified','limitations','issues','changes','note')} if isinstance(summary,dict) else str(summary)[:1500]
            result['top_level_keys']=list(data) if isinstance(data,dict) else []
        if repeated:result.pop('summary',None)
        ledger=self.ws.path('logs/token-economy.jsonl')
        with ledger.open('a') as f:f.write(json.dumps({'tool':name,'raw_chars':len(raw),'returned_chars':len(json.dumps(result,ensure_ascii=False)),'duplicate':repeated})+'\n')
        return json.dumps(result,ensure_ascii=False) if is_text else result
