"""Local workbench auth routes; deliberately separate from model execution routes."""
from urllib.parse import urlsplit

from starlette.responses import JSONResponse
from starlette.routing import Route

from spatial_harness.agent.codex_connection import CodexConnectionError


def account_routes(bridge, guard):
    async def handle(request):
        await guard(request)  # Includes status: login/device state must not be public.
        origin = request.headers.get('origin')
        if request.headers.get('sec-fetch-site') == 'cross-site' or (
                origin and urlsplit(origin).netloc != request.headers.get('host')):
            raise PermissionError('请从当前工作台打开账号设置。')
        try:
            if request.url.path.endswith('/models'):
                result = await bridge.models()
            elif request.method == 'GET':
                result = await bridge.status()
            elif request.method == 'DELETE':
                await bridge.logout()
                result = await bridge.status()
            elif request.url.path.endswith('/cancel'):
                await bridge.cancel_login()
                result = await bridge.status()
            else:
                result = {'login': await bridge.start_login(), 'execution_ready': False}
            return JSONResponse(result, headers={'Cache-Control': 'no-store'})
        except CodexConnectionError as exc:
            return JSONResponse({'available': False, 'connected': False, 'status': 'unavailable',
                                 'execution_ready': False, 'error': str(exc)},
                                status_code=503, headers={'Cache-Control': 'no-store'})

    return [Route('/api/codex/models', handle, methods=['GET']),
            Route('/api/codex/connection', handle, methods=['GET', 'DELETE']),
            Route('/api/codex/connection/login', handle, methods=['POST']),
            Route('/api/codex/connection/cancel', handle, methods=['POST'])]
