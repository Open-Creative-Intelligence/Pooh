import unittest
from unittest.mock import AsyncMock, patch
import httpx
from spatial_harness.models.connections import inspect_openrouter_limits
from spatial_harness.models.providers import public_error

class DiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    async def test_read_only_counters_do_not_expose_account(self):
        client=AsyncMock(); client.get.return_value=httpx.Response(200,json={'data':{
            'label':'SECRET','free_model_daily_requests':{'used':50,'limit':50,'remaining':0,'key':'SECRET'}}})
        ctx=AsyncMock();ctx.__aenter__.return_value=client
        with patch('spatial_harness.models.connections.httpx.AsyncClient',return_value=ctx):
            result=await inspect_openrouter_limits('SECRET')
        self.assertEqual(result['free_model_daily_requests']['remaining'],0)
        self.assertNotIn('SECRET',str(result))
        client.post.assert_not_called()
        self.assertEqual(client.get.call_args.args[0],'https://openrouter.ai/api/v1/key')

    def test_classification_without_raw_error(self):
        for msg,expected in [('free-models-per-day SECRET','daily_free_limit'),('free-models-per-min','minute_free_limit'),('temporarily rate-limited upstream','upstream_limit'),('SECRET','unknown_rate_limit')]:
            exc=Exception();exc.status_code=429;exc.body={'message':msg}
            result=public_error(exc)
            self.assertEqual(result['reason'],expected)
            self.assertNotIn('SECRET',str(result))
