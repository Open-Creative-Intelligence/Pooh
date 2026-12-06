"""Expose the same 3D tools to CLI coding workers, without an agent SDK."""
import argparse
import asyncio
import inspect
import json
from .core import Workspace
from .tools import local_tools

async def invoke(ws, name, args):
    tool = next((t for t in local_tools(ws) if t.__name__ == name), None)
    if tool is None:raise ValueError('Unknown 3D tool')
    inspect.signature(tool).bind(**args)
    result = tool(**args)
    return await result if inspect.isawaitable(result) else result

def main():
    p=argparse.ArgumentParser();p.add_argument('--workspace',required=True);p.add_argument('--tool');p.add_argument('--args-file');p.add_argument('--list',action='store_true');a=p.parse_args()
    ws=Workspace(a.workspace)
    try:
        if a.list:
            result=[{'name':t.__name__,'signature':str(inspect.signature(t)),'description':inspect.getdoc(t)} for t in local_tools(ws)]
        else:
            args=json.loads(ws.path(a.args_file).read_text()) if a.args_file else {}
            if not isinstance(args,dict):raise ValueError('Arguments must be a JSON object')
            result=asyncio.run(invoke(ws,a.tool,args))
        print(json.dumps(result,ensure_ascii=False))
    except (ValueError,TypeError,OSError) as exc:
        print(json.dumps({'ok':False,'error':str(exc)}));raise SystemExit(1)

if __name__=='__main__':main()
