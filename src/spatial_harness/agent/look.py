"""One entry for a quick look-and-answer by whichever agent the user is signed in to.

Callers give a few pictures, instructions and a text; the first agent in `agents` that is connected and idle answers.
Today only Codex is registered (through director_runtime, read-only, no tools); another agent joins by adding a branch
here that returns the same shape. Nothing here runs without a signed-in agent.
"""
from __future__ import annotations

import asyncio

TURN_SECONDS = 600   # per turn (describe the pictures, then choose the words)


async def ask(agents, folder, images, instructions, text, *, timeout=180, model=None, effort=None):
    """agents: [(name, connection)] in order of preference. Returns {'agent', 'model', 'reply'} or None when none can answer."""
    for name, conn in agents:
        if conn is None:
            continue
        try:
            # The page establishes the account. A completed turn can close its transport between requests.
            if getattr(conn, 'process', None) is None and not getattr(conn, 'was_connected', False):
                continue
            if conn.execution_lock.locked() or not (await asyncio.wait_for(conn.status(), 5)).get('connected'):
                continue
        except Exception:
            continue
        if name == 'codex':
            from .director_runtime import run
            out = await run(conn, folder, {}, lambda *a: None, sources=list(images), instructions=instructions, text=text, timeout=timeout, model=model, effort=effort)
            return {'agent': name, 'model': out.get('model'), 'reply': out.get('reply') or ''}
    return None


async def choose_segmentation(agents, folder, images, kind, *, model=None, effort=None):
    from spatial_harness.reconstruction import segment_targets as st

    count = len(images)
    async def turn(instructions, text):
        # Each turn looks at up to eight pictures; at high reasoning effort that can take several minutes.
        async with asyncio.timeout(TURN_SECONDS + 10):
            answer = await ask(agents, folder, images, instructions, text, timeout=TURN_SECONDS, model=model, effort=effort)
        if not answer:
            raise ValueError('no signed-in idle agent')
        return answer

    caption = None
    record = {'pictures': [], 'summary': '', 'reasoning': '', 'targets': [], 'left_out': [], 'visible_layout': []}
    try:
        answer = await turn(st.CAPTION_INSTRUCTIONS, st.request_text(count, kind))
        caption = st.parse_caption(answer['reply'], count)
        described = {n for group in caption['pictures'] for n in group['numbers']}
        missing = sorted(set(range(1, count + 1)) - described)
        record.update(caption, caption_status='partial' if missing else 'ok')
        if missing:
            record['missing_picture_numbers'] = missing
    except Exception as exc:
        record.update(caption_status='failed', caption_error=str(exc) or type(exc).__name__)

    try:
        answer = await turn(st.INSTRUCTIONS, st.request_text(count, kind, description=caption))
        plan = st.parse(answer['reply'], details=True, count=count)
        record.update(plan, planning_status='ok', agent=answer['agent'], model=answer.get('model'))
    except Exception as exc:
        record.update(planning_status='failed', planning_error=str(exc) or type(exc).__name__)
    return record
