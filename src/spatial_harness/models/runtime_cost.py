"""Conservative, explicitly non-invoice pricing for coding-runtime usage totals."""

# OpenAI standard short-context prices per million tokens, checked 2026-11-03.
# The higher bound also allows 12-hour cache writes and long-context rates.
RATES = {
    'gpt-6-astra': (10.0, 1.0, 12.5, 50.0),
    'gpt-6.1-terra': (1.0, .05, 1.25, 5.0),
}
SOURCE = 'https://developers.openai.com/api/docs/pricing'


def estimate(model, usage):
    rate = RATES.get(model)
    if not rate:
        return {'estimated_cost_usd': None, 'estimated_cost_upper_usd': None,
                'billing_status': 'model_price_unknown'}
    required = ('input_tokens', 'cached_input_tokens', 'cache_write_input_tokens', 'output_tokens')
    if any(type(usage.get(k)) is not int or usage[k] < 0 for k in required):
        return {'estimated_cost_usd': None, 'estimated_cost_upper_usd': None,
                'billing_status': 'usage_incomplete'}
    total = max(0, int(usage.get('input_tokens') or 0))
    cached = min(total, max(0, int(usage.get('cached_input_tokens') or 0)))
    writes = min(total - cached, max(0, int(usage.get('cache_write_input_tokens') or 0)))
    normal = total - cached - writes
    output = max(0, int(usage.get('output_tokens') or 0))
    inp, read, write, out = rate
    low = (normal*inp + cached*read + writes*write + output*out)/1e6
    high = (normal*inp*2 + cached*read*2 + writes*write*4 + output*out*1.5)/1e6
    return {'estimated_cost_usd': round(low, 6),
            'estimated_cost_upper_usd': round(high, 6),
            'billing_status': 'estimated_not_invoice',
            'pricing_source': SOURCE,
            'pricing_assumptions': 'Lower: standard short context, 30m cache writes. Upper: long context, 12h cache writes. Per-request context tier and cache duration are not reported.'}
