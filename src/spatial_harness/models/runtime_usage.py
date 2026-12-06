"""OpenCode counts input/cache and output/reasoning as disjoint categories."""

FIELDS = ('normal_input_tokens', 'cached_input_tokens', 'cache_write_input_tokens',
          'text_output_tokens', 'reasoning_tokens')


def normalize(tokens):
    tokens = tokens if isinstance(tokens, dict) else {}
    cache = tokens.get('cache') if isinstance(tokens.get('cache'), dict) else {}
    def count(value):
        return value if type(value) is int and value >= 0 else None
    row = dict(zip(FIELDS, (count(tokens.get('input')), count(cache.get('read')),
                          count(cache.get('write')), count(tokens.get('output')),
                          count(tokens.get('reasoning')))))
    # Older runtime versions omit reasoning for non-reasoning responses.
    row['output_tokens'] = (row['text_output_tokens'] + (row['reasoning_tokens'] or 0)
                            if row['text_output_tokens'] is not None else None)
    inputs = [row[k] for k in FIELDS[:3]]
    row['input_tokens'] = sum(inputs) if all(v is not None for v in inputs) else None
    return row


def aggregate(rows):
    keys = (*FIELDS, 'input_tokens', 'output_tokens')
    return {key: sum(row[key] for row in rows)
            if rows and all(row.get(key) is not None for row in rows) else None
            for key in keys}
