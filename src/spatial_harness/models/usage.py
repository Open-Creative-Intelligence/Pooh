"""Per-call usage survives failed jobs; dollar figures are estimates, not invoices."""
import json
import time
import uuid
from langchain_core.callbacks import AsyncCallbackHandler

# Standard pricing, verified 2026-11-01; USD per million tokens.
RATES = {'gpt-4.1': (2.0, .5, 8.0), 'gpt-4.1-2025-04-14': (2.0, .5, 8.0)}

class UsageLedger(AsyncCallbackHandler):
    def __init__(self, ws, provider, model):
        self.path = ws.path('logs/usage.json')
        self.provider, self.model = provider, model
        self.calls = []
        self.seen = set()
        self.write()

    async def on_llm_end(self, response, *, run_id, **kwargs):
        if str(run_id) in self.seen:
            return
        self.seen.add(str(run_id))
        message = next((g.message for group in getattr(response, 'generations', []) for g in group
                        if hasattr(g, 'message')), None)
        usage = getattr(message, 'usage_metadata', None)
        meta = getattr(message, 'response_metadata', {}) or {}
        model = meta.get('model_name') or meta.get('model') or self.model
        row = {'time': time.time(), 'model': str(model)[:160], 'usage_reported': bool(usage)}
        if usage:
            row.update(input_tokens=usage.get('input_tokens', 0), output_tokens=usage.get('output_tokens', 0),
                       cached_input_tokens=(usage.get('input_token_details') or {}).get('cache_read', 0))
            rate = RATES.get(model) if self.provider == 'openai' else None
            cached = min(row['input_tokens'], row['cached_input_tokens'])
            row['estimated_cost_usd'] = (((row['input_tokens']-cached)*rate[0]+cached*rate[1]+
                                         row['output_tokens']*rate[2])/1e6) if rate else None
        self.calls.append(row)
        self.write()

    async def on_llm_error(self, error, **kwargs):
        self.calls.append({'time': time.time(), 'model': self.model, 'usage_reported': False,
                           'failed_request': True})
        self.write()

    def summary(self):
        complete = bool(self.calls) and all(c.get('usage_reported') for c in self.calls)
        priced = bool(self.calls) and all(c.get('estimated_cost_usd') is not None for c in self.calls)
        return {'calls': self.calls, 'call_count': len(self.calls), 'usage_complete': complete,
                'input_tokens': sum(c.get('input_tokens',0) for c in self.calls),
                'output_tokens': sum(c.get('output_tokens',0) for c in self.calls),
                'estimated_cost_usd': sum(c['estimated_cost_usd'] for c in self.calls) if priced else None,
                'known_estimated_cost_usd': sum(c.get('estimated_cost_usd') or 0 for c in self.calls),
                'billing_status': 'estimated_not_invoice', 'pricing_checked': '2026-11-01',
                'pricing_source': 'https://developers.openai.com/api/docs/models/gpt-4.1',
                'excludes': ['Blender compute', 'taxes', 'discounts', 'unreported requests']}

    def write(self):
        tmp = self.path.with_name(self.path.name + '.' + uuid.uuid4().hex + '.tmp')
        tmp.write_text(json.dumps(self.summary(), ensure_ascii=False))
        tmp.replace(self.path)
