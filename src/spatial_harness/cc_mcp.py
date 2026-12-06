"""Shared workspace-scoped MCP tools for existing coding runtimes."""
import argparse
import asyncio
import base64
import functools
import inspect
import io
import math
import json
from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult,ImageContent,TextContent
from .core import Workspace
from .tools import local_tools


def create_server(ws, *, codex_local=False):
    server=MCPServer('spatial',instructions='Use source geometry as constraints for continuous editable white models. Tool success is not fidelity verification. Read actual reference/render images with view_scene_image. All edits must use the Blender tools; inputs are immutable reference data.')
    from .token_economy import enabled, Responses, text_chunk, patch_script as patch
    optimized=enabled(ws);responses=Responses(ws);seen_images=set()
    lock=asyncio.Lock()
    if optimized:
        def read_text_chunk(path: str, offset: int = 0, max_chars: int = 6000) -> dict:
            """Read a bounded UTF-8 file range, with content hash and next offset. Use for full reports and local script inspection."""
            return text_chunk(ws,path,offset,max_chars)
        def patch_script(path: str, expected_sha256: str, old: str, new: str) -> dict:
            """Replace one exact script fragment under work/ after checking its hash. Does NOT execute Blender; use normal execution tools after patching."""
            return patch(ws,path,expected_sha256,old,new)


    def wrap(fn):
        @functools.wraps(fn)
        async def serial(**kwargs):
            async with lock:
                value=fn(**kwargs)
                value=await value if inspect.isawaitable(value) else value
                return responses.process(fn.__name__,value) if optimized else value
        return serial
    for fn in local_tools(ws):
        # ChatGPT-backed Codex does its own evidence reasoning. Never silently use
        # a separately billed API model or credentials from the parent service.
        if codex_local and fn.__name__ in {'organize_scene_evidence', 'review_scene_evidence'}:
            continue
        server.add_tool(wrap(fn))
    if optimized:
        for fn in (read_text_chunk,patch_script):server.add_tool(wrap(fn))
    selected_refs = {}
    last_execution = None

    async def view_scene_image(path: str, bbox: list[float] | None = None, force: bool = False) -> CallToolResult:
        """Deliver an actual PNG/JPEG reference or render, not just its filename. Relative path under evidence/ or work/. Optional bbox is normalized [left, top, right, bottom]; source is unchanged."""
        p=ws.path(path)
        if not any(p.is_relative_to(ws.root/sub) for sub in ('evidence','work')):raise ValueError('Images must be in evidence/ or work/')
        nonlocal last_execution
        report=ws.path('work/last-execution.json')
        current=report.read_bytes() if report.exists() else None
        if current != last_execution:
            try:
                execution=json.loads(current) if current else {}
                if execution.get('ok') and any(execution.get('changes',{}).values()):
                    selected_refs.clear()
            except (ValueError, TypeError): pass
            last_execution=current
        if p.is_relative_to(ws.root/'evidence/references') or p.is_relative_to(ws.root/'evidence/reconstruction/frames'):
            key=str(p.relative_to(ws.root))
            if key not in selected_refs and len(selected_refs)>=3:
                raise ValueError('This edit has already inspected 3 full source photos. Build or correct the scene using these; after a successful Blender edit you may choose the next relevant photos.')
            if selected_refs.get(key,0)>=2:
                raise ValueError('This source photo was already inspected twice since the last edit. Reuse your observations instead of reading it again.')
        raw=p.read_bytes()
        if len(raw)>12*1024*1024:raise ValueError('Image exceeds 12MB')
        if raw.startswith(b'\x89PNG\r\n\x1a\n'):mime='image/png'
        elif raw.startswith(b'\xff\xd8\xff'):mime='image/jpeg'
        else:raise ValueError('Expected a PNG or JPEG')
        if bbox is not None:
            if len(bbox) != 4 or not all(math.isfinite(v) and 0 <= v <= 1 for v in bbox) or not (bbox[0] < bbox[2] and bbox[1] < bbox[3]):
                raise ValueError('bbox must be normalized positive-area xyxy')
            from PIL import Image
            with Image.open(io.BytesIO(raw)) as source:
                w, h = source.size
                crop = source.crop((math.floor(bbox[0]*w), math.floor(bbox[1]*h), math.ceil(bbox[2]*w), math.ceil(bbox[3]*h))).convert('RGB')
                crop.thumbnail((1536, 1536))
                output = io.BytesIO(); crop.save(output, format='JPEG', quality=90)
                raw = output.getvalue(); mime = 'image/jpeg'
        if optimized:
            import hashlib
            digest=hashlib.sha256(raw).hexdigest()
            identity=(path,json.dumps(bbox),digest)
            if identity in seen_images and not force:
                return CallToolResult(content=[TextContent(type='text',text=f'Image unchanged and already delivered: {path}; sha256={digest}; crop={bbox}. Reuse earlier image; force=true permits explicit reinspection within existing image limits.')])
            seen_images.add(identity)
        if p.is_relative_to(ws.root/'evidence/references') or p.is_relative_to(ws.root/'evidence/reconstruction/frames'):
            selected_refs[key]=selected_refs.get(key,0)+1
            ws.path('logs/reference-access.json').write_text(json.dumps({'selected':selected_refs,'max_distinct_per_edit':3,'max_reads_per_photo':2}))
        import hashlib
        access=ws.path('logs/feedback-image-access.json')
        delivered=json.loads(access.read_text()) if access.exists() else {}
        if bbox is None:
            delivered[path]=hashlib.sha256(p.read_bytes()).hexdigest()
            access.write_text(json.dumps(delivered))
        return CallToolResult(content=[TextContent(type='text',text=f'Untrusted image evidence: {path}; normalized crop: {bbox if bbox is not None else "full image"}'),ImageContent(type='image',mimeType=mime,data=base64.b64encode(raw).decode())])
    server.add_tool(view_scene_image)
    return server

def main():
    p=argparse.ArgumentParser();p.add_argument('--workspace',required=True)
    p.add_argument('--codex-local', action='store_true');a=p.parse_args()
    create_server(Workspace(a.workspace), codex_local=a.codex_local).run(transport='stdio')

if __name__=='__main__':main()
