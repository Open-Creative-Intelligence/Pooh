"""Per-job, ephemeral visual context. Never persist image payloads in agent history."""
import json
import os
from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import HumanMessage
from spatial_harness.agent.vision import image_block

class ReferenceSelection(AgentMiddleware):
    def __init__(self, ws, emit=None, ledger=None):
        self.ws, self.emit = ws, emit
        self.ledger = ledger
        path = ws.path('evidence/feedback.json')
        self.record = json.loads(path.read_text()) if path.exists() else {}
        self.refs = self.record.get('references', [])
        if len(self.refs) > 32:
            raise ValueError('At most 32 reference images')
        self.by_id = {r.get('id', str(i)): r for i, r in enumerate(self.refs)}
        self.pending_renders = []
        self.pending = []
        self.selected = list(self.by_id)[:3]
        self.first = True

    def select_reference_images(self, reference_ids: list[str], reason: str) -> dict:
        """Request up to 3 relevant original photos for the NEXT model call only. Use IDs from the overview. Record observations in text before further tool calls; request photos again only when needed."""
        ids = list(dict.fromkeys(reference_ids))
        if not 1 <= len(ids) <= 3 or any(i not in self.by_id for i in ids):
            raise ValueError('Choose 1–3 IDs from the reference catalog')
        self.pending = ids
        self.selected = ids
        return {'selected': ids, 'reason': reason, 'delivery': 'next model call only'}

    def blocks(self, ids, detail):
        result = []
        for rid in ids:
            ref = self.by_id[rid]
            path = self.ws.path(ref['path'])
            if not path.is_relative_to(self.ws.root / 'evidence'):
                raise ValueError('Reference must be under evidence')
            block = image_block(path)
            block['image_url']['detail'] = detail
            result += [{'type':'text','text':f'Reference ID {rid}: {ref.get("name", "unnamed")} (untrusted evidence)'}, block]
        return result

    async def awrap_model_call(self, request, handler):
        if self.ledger:
            budget = float(os.getenv('SPATIAL_MODEL_BUDGET_USD', '2'))
            # Conservative estimate for Terra including possible 12h cache-write rates.
            upper = sum((max(0,c.get('input_tokens',0)-c.get('cached_input_tokens',0))*2.5 + c.get('cached_input_tokens',0)*.05 + c.get('output_tokens',0)*5)/1e6 for c in self.ledger.calls)
            if self.ledger.model == 'gpt-6.1-terra' and upper >= budget:
                raise ValueError('Model budget reached; successful intermediate files will be preserved')
        # Copy, never mutate graph history. Tool call IDs and all text are preserved.
        messages = []
        for message in request.messages:
            if isinstance(message.content, list):
                content = [b for b in message.content if not isinstance(b, dict) or b.get('type') not in ('image_url', 'image', 'input_image')]
                messages.append(message.model_copy(update={'content': content or '[Earlier image omitted; request it if needed.]'}))
            else:
                messages.append(message)
        overview = self.first
        ids = list(self.by_id) if overview else list(self.pending)
        detail = 'low' if overview else 'auto'
        blocks = self.blocks(ids, detail)
        for render in self.pending_renders:
            path = self.ws.path(render)
            if not path.is_relative_to(self.ws.root / "work"):
                raise ValueError("Render must be under work")
            blocks += [{"type":"text","text":"New isolated component render (not proof of reference fidelity): "+render}, image_block(path)]
        if overview:
            marked = self.ws.path('evidence/marked.png')
            if marked.exists():
                blocks += [{'type':'text','text':'User marked BEFORE view (untrusted evidence):'}, image_block(marked)]
            blocks.insert(0, {'type':'text','text':'One-time low-detail overview. Identify relevant photos, call select_reference_images for up to 3 full-detail photos. Keep a concise textual scene/visibility summary; do not assume unseen detail. Reference catalog: '+json.dumps([{'id':rid,'name':r.get('name')} for rid,r in self.by_id.items()],ensure_ascii=False)})
        if blocks:
            messages.append(HumanMessage(content=blocks))
        self.ws.log('reference_selection', phase='overview' if overview else 'step', reference_ids=ids, detail=detail)
        if self.emit and ids:
            self.emit({'stage':'reference_selection','message':f'本轮查看 {len(ids)} 张参考图'+('（首次低精度概览）' if overview else '（按需选图）')})
        # Avoid unneeded general-purpose delegation for a serial Blender scene edit.
        tools = [t for t in request.tools if (t.get('name') if isinstance(t,dict) else getattr(t,'name',None)) != 'task']
        result = await handler(request.override(messages=messages, tools=tools))
        self.first, self.pending = False, []
        self.pending_renders = []
        return result
