"""Connection checks for official ACP agents; credentials remain in their apps."""
from urllib.parse import urlsplit

from starlette.responses import JSONResponse
from starlette.routing import Route

from spatial_harness.agent.codex_connection import CodexConnectionError


def agent_account_routes(connections, guard, body):
    async def connection(request):
        await guard(request)
        origin = request.headers.get('origin')
        if request.headers.get('sec-fetch-site') == 'cross-site' or (
                origin and urlsplit(origin).netloc != request.headers.get('host')):
            raise PermissionError('请从当前工作台打开账号设置。')
        bridge = connections.get(request.path_params['provider'])
        if bridge is None:
            raise ValueError('不支持的 Agent 连接。')
        try:
            if request.method == 'GET':
                result = await bridge.status()
            elif request.url.path.endswith('/cancel'):
                result = await bridge.cancel_login()
            else:
                payload = await body(request, 1000)
                if not isinstance(payload, dict) or set(payload) - {'region'}:
                    raise ValueError('登录参数不正确。')
                result = await bridge.start_login(payload.get('region', 'cn'))
        except CodexConnectionError as exc:
            result = {'connected': False, 'execution_ready': False, 'message': str(exc), 'error': str(exc), 'models': []}
            return JSONResponse(result, status_code=409 if request.method == 'POST' else 200,
                                headers={'Cache-Control': 'no-store'})
        return JSONResponse(result, headers={'Cache-Control': 'no-store'})

    return [Route('/api/agents/{provider}/connection', connection, methods=['GET']),
            Route('/api/agents/{provider}/connection/login', connection, methods=['POST']),
            Route('/api/agents/{provider}/connection/cancel', connection, methods=['POST'])]
